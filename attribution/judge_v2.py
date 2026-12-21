"""Single judge v2 (arm B; arm C = 3 runs + majority vote). PLAN-attr-v2 step 4 / MAS-DESIGN arms B, C.
Input per fix: stripped fix text (PR refs + causal sentences removed), fix diff incl. test diff, candidate pool v2
(pool.py, <= 10) shown as letters in a per-run shuffled order, each with stripped subject/body and its diff on the
fix's files (else its first hunks). Output: writer and trigger (or none), each with a quoted line from that candidate's
diff; quotes are checked by code. Answer = trigger if valid, else writer. Retry on unparsable output (2x).
    python3 judge_v2.py <set> <run_no> [--limit N]     set: dev | holdout | window61 | older-dev
Writes results-v2-<set>-run<k>.jsonl ({fix, origin, writer, trigger, confidence, usd, ...})."""
import json, os, random, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import git, fix_commit, load_truth, load_meta, strip_text, ancestry_map
from pool import sources, pool, changed_files

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
HOLDOUT = ('2026-01-01', '2026-05-11')  # older pairs with fix in this range: one-time check after freezing
TEST = re.compile(r'(\.test\.|\.spec\.|__tests__/)')

SYSTEM = """You attribute a bug fix in the n8n monorepo (TypeScript/Vue workflow-automation platform) to the earlier change(s)
that caused the defect. You get the fix (description with references removed, its diff and test diff) and candidate PRs
labelled with letters, each with its description and its diff. The real cause may or may not be among them.
Two different roles can exist:
- WRITER: the candidate that wrote the faulty code itself (or created the code already wrong).
- TRIGGER: the candidate after which the bug appeared because it changed something other code relied on (an API, a store,
  a default, a dependency/SDK/compiler version, a layout, a schema), so older code started to fail.
They can be the same candidate. Migrations of dependencies, SDKs, compilers or module systems ARE behaviour changes.
Pure renames/moves/reformatting are not. "New requirement" (code was correct when written) needs evidence that the old
behaviour was intended.
Procedure (write each step briefly):
1. DEFECT: what exactly was wrong, in one sentence.
2. FAULTY CODE: which lines of the fix's old code carried it.
3. For each candidate that could matter: writer / trigger / only-touched / unrelated, with ONE line quoted exactly
   from that candidate's diff as evidence.
4. DECIDE. If no candidate is supported by a quoted line, say none.
Final line ONLY JSON:
{"writer": "<letter|none>", "writer_quote": "<exact line from its diff>", "trigger": "<letter|none>",
 "trigger_quote": "<exact line from its diff>", "confidence": "high|medium|low"}"""


def cand_block(pr, fix_files, amap):
    sha = amap.get(pr)
    meta = load_meta().get(pr, {})
    subj = strip_text(git('log', '-1', '--format=%s', sha).strip()) if sha else strip_text(meta.get('title', ''))
    date = git('log', '-1', '--format=%cs', sha).strip() if sha else ''
    body = strip_text((meta.get('body') or '')[:500])
    files = git('show', '--name-only', '--format=', sha).split() if sha else []
    shared = [f for f in files if f in fix_files]
    diff = git('show', '--format=', '-U2', '-w', sha, '--', *(shared or files[:4])) if sha else ''
    stat = '' if shared else f"(no shared files with the fix; files: {', '.join(files[:12])})\n"
    return subj, date, body, stat + diff[:5000], diff


def norm(s):
    return re.sub(r'\s+', ' ', (s or '').strip().lstrip('+-').strip())


def call(prompt):
    spent = 0.0
    for _ in range(3):
        p = subprocess.run(['claude', '-p', '--model', 'claude-sonnet-5-5', '--effort', 'medium', '--tools', '',
                            '--strict-mcp-config', '--setting-sources', '', '--no-session-persistence',
                            '--system-prompt', SYSTEM, '--output-format', 'json'],
                           input=prompt, capture_output=True, text=True, cwd='/tmp/llm-worker-empty', timeout=900)
        try:
            r = json.loads(p.stdout)
            spent += r.get('total_cost_usd', 0) or 0
            text = r.get('result', '') or ''
            i = text.rfind('{"writer"')  # quotes may contain braces, so decode properly instead of regex
            obj, _ = json.JSONDecoder(strict=False).raw_decode(text[i:])  # quotes may contain raw tabs
            m = next(iter((r.get('modelUsage') or {}).values()), {})
            obj['_tokens'] = {'in': m.get('inputTokens', 0), 'cache_read': m.get('cacheReadInputTokens', 0),
                              'cache_write': m.get('cacheCreationInputTokens', 0), 'out': m.get('outputTokens', 0)}
            return obj, spent, text
        except Exception:
            continue
    return None, spent, ''


def judge(fix, quotes, run_no):
    sha, parent = fix_commit(fix)
    src = sources(fix) or {}
    P = pool(src)
    if not P:
        return {'fix': fix, 'origin': None, 'note': 'empty pool', 'usd': 0}
    amap = ancestry_map(parent)
    fix_files = changed_files(sha)
    meta = load_meta().get(fix, {})
    fix_text = strip_text(f"{git('log', '-1', '--format=%s', sha).strip()}\n{(meta.get('body') or '')[:1500]}", quotes)
    code = [f for f in fix_files if not TEST.search(f)]
    tests = [f for f in fix_files if TEST.search(f)]
    fix_diff = git('diff', '-U3', '-w', parent, sha, '--', *code)[:12000] if code else ''
    test_diff = git('diff', '-U2', parent, sha, '--', *tests)[:4000] if tests else ''
    order = P[:]
    random.Random(f'{fix}-{run_no}').shuffle(order)
    letters = dict(zip('ABCDEFGHIJ', order))
    blocks, raw = [], {}
    for L, pr in letters.items():
        subj, date, body, shown, full = cand_block(pr, set(fix_files), amap)
        raw[L] = full
        blocks.append(f"### Candidate {L}: {subj} ({date})\n{body}\n```diff\n{shown}\n```")
    prompt = (f"# Fix\n{fix_text}\n\n## Fix diff\n```diff\n{fix_diff}\n```\n" + (f"\n## Fix test diff\n```diff\n{test_diff}\n```\n" if test_diff else '')
              + '\n\n# Candidates\n' + '\n\n'.join(blocks))
    out, usd, text = call(prompt)
    if not out:
        return {'fix': fix, 'origin': None, 'note': 'unparsed', 'usd': usd, 'pool': P}
    fix_idents = set(re.findall(r'[A-Za-z_][A-Za-z0-9_]{7,}', fix_diff))
    chain = set(git('rev-list', '--first-parent', parent).split())
    def valid(role):
        """hard checks for every arm (ADJUDICATION-MAS §3)"""
        L = out.get(role)
        if L not in letters:
            return None
        pr = letters[L]
        sha_c = amap.get(pr)
        if not sha_c or sha_c not in chain:                       # pick must be an ancestor of the fix's parent
            return None
        q = norm(out.get(f'{role}_quote'))
        if len(q) < 12:                                            # exact quote, one direction, >= 12 chars
            return None
        lines = raw[L].split('\n')
        if role == 'writer':                                       # writer: an added line
            allowed = [l for l in lines if l.startswith('+') and not l.startswith('+++')]
        else:                                                      # trigger: an added or removed line (fix 3), never context
            allowed = [l for l in lines if l[:1] in '+-' and not l.startswith(('+++', '---'))]
        if not any(q in norm(l) for l in allowed):                 # writer's quote must be an added line
            return None
        if role == 'writer':
            files_c = set(git('show', '--name-only', '--format=', sha_c).split())
            if not (files_c & set(fix_files)) and not (set(re.findall(r'[A-Za-z_][A-Za-z0-9_]{7,}', raw[L])) & fix_idents):
                return None                                        # writer must touch a fix file or share a rare identifier
        return pr
    w, t = valid('writer'), valid('trigger')
    if w and t and t != w:                                         # trigger must have merged after the writer
        order = git('rev-list', '--first-parent', parent).split()
        if order.index(amap[t]) > order.index(amap[w]):            # rev-list is newest first: larger index = older
            t = None
    origin = t or w
    return {'fix': fix, 'origin': origin, 'writer': w, 'trigger': t, 'confidence': out.get('confidence'),
            'writer_claimed': letters.get(out.get('writer')), 'trigger_claimed': letters.get(out.get('trigger')),
            'quote_rejected': [r for r in ('writer', 'trigger') if out.get(r) in letters and not valid(r)],
            'pool': P, 'usd': usd, 'run': run_no, 'tokens': out.get('_tokens')}


def dev_sets(name):
    """dev = window61 + older minus the holdout slice; holdout = older pairs with fix merged 2026-01-01..05-11"""
    if name in ('window61', 'window86'):
        return load_truth(name)
    older = load_truth('older')
    def fdate(f):
        s, _ = fix_commit(f)
        return git('log', '-1', '--format=%cs', s).strip() if s else ''
    O = {f: v for f, v in older.items() if not (HOLDOUT[0] <= fdate(f) <= HOLDOUT[1])}
    H = {f: v for f, v in older.items() if HOLDOUT[0] <= fdate(f) <= HOLDOUT[1]}
    if name == 'older-dev':
        return O
    if name == 'holdout':
        return H
    if name == 'dev':
        return {**load_truth('window86'), **O}   # ADJUDICATION-DESIGN fix 1 (was window61)


if __name__ == '__main__':
    os.makedirs('/tmp/llm-worker-empty', exist_ok=True)
    name, run_no = sys.argv[1], int(sys.argv[2])
    if name == 'holdout':
        sys.exit('holdout is a one-time check after freezing; refusing to run it during development')
    T = dev_sets(name)
    lim = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else None
    fixes = sorted(T)
    if lim:
        fixes = random.Random(17).sample(fixes, lim)
    out = HERE + f'results-v2-{name}-run{run_no}.jsonl'
    done = {json.loads(l)['fix'] for l in open(out)} if os.path.exists(out) else set()
    def work(f):
        r = judge(f, tuple(T[f]['quotes']), run_no)
        r['truth'] = sorted(T[f]['truth'])
        with open(out, 'a') as fh:
            fh.write(json.dumps(r) + '\n')
        print(f, 'origin', r['origin'], 'truth', r['truth'], f"${r['usd']:.3f}", flush=True)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(work, [f for f in fixes if f not in done]))
