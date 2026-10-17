"""Judge v3 = judge v2 + the round adopted in failures/ADJUDICATION-FAILURES.md (§3). Frozen v2 files stay untouched.
Changes vs v2:
  bug fixes   - robust JSON extraction (last complete object containing "writer"); raw output, quotes and a reason code
                for every rejected claim are logged
              - validator: a writer quote may be a REMOVED line when the fix re-adds that text; quotes under 12 characters
                are accepted when they equal a whole line the fix changes
              - test filter also covers cypress/, *.cy.ts, e2e/playwright paths; a fix that only touches tests keeps its files
              - early stop: run 3 only when runs 1 and 2 do not settle the outcome (same as the rule's result; lossless)
  evidence    - candidate hunks that overlap the fix's files and identifiers are shown first (then the rest, 5,000 chars)
  prompt      - "exposure trigger" defined, with synthetic examples only; "none_of_these" is asked and logged, used in no rule
    python3 judge_v3.py <set> <run_no>      run 3 automatically skips settled fixes
Writes results-v3-<set>-run<k>.jsonl."""
import json, os, random, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import git, fix_commit, load_truth, load_meta, strip_text, ancestry_map
import pool as POOL

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
HOLDOUT = ('2026-01-01', '2026-05-11')
TEST = re.compile(r'(\.test\.|\.spec\.|__tests__/|\.cy\.ts$|(^|/)cypress/|(^|/)e2e/|(^|/)playwright/)')
SKIP_V3 = re.compile(POOL.SKIP.pattern[:-1] + r'|\.cy\.ts$|(^|/)cypress/|(^|/)e2e/|(^|/)playwright/)')
IDENT = re.compile(r'[A-Za-z_][A-Za-z0-9_]{7,}')


def changed_files_v3(sha):
    files = git('show', '--name-only', '--format=', sha).split()
    kept = [f for f in files if not SKIP_V3.search(f)]
    return kept or files            # a fix that only touches tests keeps its (test) files


POOL.changed_files = changed_files_v3   # v3 processes only; pool.py on disk is unchanged


SYSTEM = """You attribute a bug fix in the n8n monorepo (TypeScript/Vue workflow-automation platform) to the earlier change(s)
that caused the defect. You get the fix (description with references removed, its diff and test diff) and candidate PRs
labelled with letters, each with its description and its diff (the parts closest to the fix first). The real cause may or
may not be among them.
Two different roles can exist:
- WRITER: the candidate that wrote the faulty code itself (or created the code already wrong).
- TRIGGER: the candidate after which the bug appeared because it changed something other code relied on, so older code
  started to fail. This includes EXPOSURE triggers: changes that made a dormant flaw reachable. Generic examples (not from
  this repository): a feature flag switched on by default; an input that newly accepts expressions or new value types; routes
  or callers moved onto a shared helper; a stricter validation added; a producer that starts emitting a new field or shape;
  a wrapper component, layout or event handling change; an SDK, compiler or module-system migration.
They can be the same candidate. Pure renames/moves/reformatting are not behaviour changes. "New requirement" (code was
correct when written) needs evidence that the old behaviour was intended.
Procedure (write each step briefly):
1. DEFECT: what exactly was wrong, in one sentence.
2. FAULTY CODE: which lines of the fix's old code carried it.
3. Ask explicitly: what changed shortly before the fix that made this code fail? Check the candidates for a trigger,
   not only for the writer of the faulty lines.
4. For each candidate that could matter: writer / trigger / only-touched / unrelated, with ONE line quoted exactly
   from that candidate's diff as evidence.
5. DECIDE. If no candidate is supported by a quoted line, say none.
Final line ONLY JSON:
{"writer": "<letter|none>", "writer_quote": "<exact line from its diff>", "trigger": "<letter|none>",
 "trigger_quote": "<exact line from its diff>", "confidence": "high|medium|low",
 "none_of_these": true|false}"""


def norm(s):
    return re.sub(r'\s+', ' ', (s or '').strip().lstrip('+-').strip())


def hunks(diff_text):
    """split a git diff into (path, hunk_text) pieces"""
    out, path, cur = [], None, []
    for line in diff_text.split('\n'):
        if line.startswith('diff --git '):
            if cur:
                out.append((path, '\n'.join(cur)))
            cur, path = [line], line.split(' b/')[-1]
        elif line.startswith('@@') and cur and any(l.startswith('@@') for l in cur):
            out.append((path, '\n'.join(cur)))
            cur = [f'diff --git a/{path} b/{path}', line]
        else:
            cur.append(line)
    if cur:
        out.append((path, '\n'.join(cur)))
    return out


def cand_block(pr, fix_files, fix_idents, amap):
    sha = amap.get(pr)
    meta = load_meta().get(pr, {})
    subj = strip_text(git('log', '-1', '--format=%s', sha).strip()) if sha else strip_text(meta.get('title', ''))
    date = git('log', '-1', '--format=%cs', sha).strip() if sha else ''
    body = strip_text((meta.get('body') or '')[:500])
    full = git('show', '--format=', '-U2', '-w', sha) if sha else ''
    H = hunks(full)
    def score(h):
        p, t = h
        return (p in fix_files, len(set(IDENT.findall(t)) & fix_idents))
    H.sort(key=score, reverse=True)               # hunks overlapping the fix first
    shown, n = [], 0
    for p, t in H:
        if n + len(t) > 5000:
            if not shown:
                shown.append(t[:5000]); n = 5000
            break
        shown.append(t); n += len(t)
    shared = any(p in fix_files for p, _ in H)
    stat = '' if shared else f"(no shared files with the fix; files: {', '.join(sorted({p for p, _ in H})[:12])})\n"
    return subj, date, body, stat + '\n'.join(shown), full


def extract(text, key):
    """last complete JSON object in text that contains "key" (quotes may contain braces/tabs)"""
    dec = json.JSONDecoder(strict=False)
    best = None
    for m in re.finditer(r'\{', text):
        try:
            obj, end = dec.raw_decode(text[m.start():])
        except Exception:
            continue
        if isinstance(obj, dict) and key in obj:
            best = obj
    return best


def call(prompt):
    spent, raw = 0.0, ''
    for _ in range(3):
        p = subprocess.run(['claude', '-p', '--model', 'claude-sonnet-5-5', '--effort', 'medium', '--tools', '',
                            '--strict-mcp-config', '--setting-sources', '', '--no-session-persistence',
                            '--system-prompt', SYSTEM, '--output-format', 'json'],
                           input=prompt, capture_output=True, text=True, cwd='/tmp/llm-worker-empty', timeout=900)
        try:
            r = json.loads(p.stdout)
        except Exception:
            continue
        spent += r.get('total_cost_usd', 0) or 0
        raw = r.get('result', '') or ''
        obj = extract(raw, 'writer')
        if obj is not None:
            m = next(iter((r.get('modelUsage') or {}).values()), {})
            obj['_tokens'] = {'in': m.get('inputTokens', 0), 'cache_read': m.get('cacheReadInputTokens', 0),
                              'cache_write': m.get('cacheCreationInputTokens', 0), 'out': m.get('outputTokens', 0)}
            return obj, spent, raw
    return None, spent, raw


def judge(fix, quotes, run_no):
    sha, parent = fix_commit(fix)
    P = POOL.pool(POOL.sources(fix) or {})
    if not P:
        return {'fix': fix, 'origin': None, 'note': 'empty pool', 'usd': 0}
    amap = ancestry_map(parent)
    fix_files = changed_files_v3(sha)
    meta = load_meta().get(fix, {})
    fix_text = strip_text(f"{git('log', '-1', '--format=%s', sha).strip()}\n{(meta.get('body') or '')[:1500]}", quotes)
    code = [f for f in fix_files if not TEST.search(f)] or fix_files
    tests = [f for f in fix_files if TEST.search(f) and f not in code]
    fix_diff = git('diff', '-U3', '-w', parent, sha, '--', *code)[:12000]
    test_diff = git('diff', '-U2', parent, sha, '--', *tests)[:4000] if tests else ''
    fix_idents = set(IDENT.findall(fix_diff))
    fix_added = [norm(l) for l in fix_diff.split('\n') if l.startswith('+') and not l.startswith('+++')]
    fix_changed = set(norm(l) for l in fix_diff.split('\n') if l[:1] in '+-' and not l.startswith(('+++', '---')))
    order = P[:]
    random.Random(f'{fix}-{run_no}').shuffle(order)
    letters = dict(zip('ABCDEFGHIJ', order))
    blocks, raw = [], {}
    for L, pr in letters.items():
        subj, date, body, shown, full = cand_block(pr, set(fix_files), fix_idents, amap)
        raw[L] = full
        blocks.append(f"### Candidate {L}: {subj} ({date})\n{body}\n```diff\n{shown}\n```")
    prompt = (f"# Fix\n{fix_text}\n\n## Fix diff\n```diff\n{fix_diff}\n```\n" + (f"\n## Fix test diff\n```diff\n{test_diff}\n```\n" if test_diff else '')
              + '\n\n# Candidates\n' + '\n\n'.join(blocks))
    out, usd, text = call(prompt)
    if not out:
        return {'fix': fix, 'origin': None, 'note': 'unparsed', 'usd': usd, 'pool': P, 'raw': text[-3000:]}
    chain = git('rev-list', '--first-parent', parent).split()
    chainset = set(chain)
    reasons = {}
    def valid(role):
        L = out.get(role)
        if L not in letters:
            return None
        pr = letters[L]
        sha_c = amap.get(pr)
        if not sha_c or sha_c not in chainset:
            reasons[role] = 'not_ancestor'; return None
        q = norm(out.get(f'{role}_quote'))
        if len(q) < 12 and q not in fix_changed:            # short quotes only if they equal a whole line the fix changes
            reasons[role] = 'short_quote'; return None
        lines = raw[L].split('\n')
        added = [l for l in lines if l.startswith('+') and not l.startswith('+++')]
        removed = [l for l in lines if l.startswith('-') and not l.startswith('---')]
        if role == 'writer':
            ok = any(q in norm(l) for l in added) or \
                 (any(q in norm(l) for l in removed) and any(q in a for a in fix_added))   # deletion the fix re-adds
        else:
            ok = any(q in norm(l) for l in added + removed)
        if not ok:
            reasons[role] = 'quote_not_found'; return None
        if role == 'writer':
            files_c = set(git('show', '--name-only', '--format=', sha_c).split())
            if not (files_c & set(fix_files)) and not (set(IDENT.findall(raw[L])) & fix_idents):
                reasons[role] = 'writer_not_linked'; return None
        return pr
    w, t = valid('writer'), valid('trigger')
    if w and t and t != w and chain.index(amap[t]) > chain.index(amap[w]):
        reasons['trigger'] = 'trigger_older_than_writer'; t = None
    origin = t or w
    return {'fix': fix, 'origin': origin, 'writer': w, 'trigger': t, 'confidence': out.get('confidence'),
            'none_of_these': out.get('none_of_these'),
            'writer_claimed': letters.get(out.get('writer')), 'trigger_claimed': letters.get(out.get('trigger')),
            'writer_quote': out.get('writer_quote'), 'trigger_quote': out.get('trigger_quote'), 'reject_reasons': reasons,
            'pool': P, 'usd': usd, 'run': run_no, 'tokens': out.get('_tokens'), 'raw': text[-3000:]}


def settled(r1, r2):
    """runs 1 and 2 already fix the majority_one_high outcome (lossless early stop)"""
    o1, o2 = r1.get('origin'), r2.get('origin')
    if not o1 and not o2:
        return True                     # a third run cannot form a majority
    return bool(o1) and o1 == o2 and 'high' in (r1.get('confidence'), r2.get('confidence'))


def dev_sets(name):
    import judge_v2
    return judge_v2.dev_sets(name)


if __name__ == '__main__':
    os.makedirs('/tmp/llm-worker-empty', exist_ok=True)
    name, run_no = sys.argv[1], int(sys.argv[2])
    if name == 'holdout' and '--final-holdout' not in sys.argv:
        sys.exit('holdout runs only with --final-holdout after the freeze')
    T = dev_sets(name)
    fixes = sorted(T)
    out = HERE + f'results-v3-{name}-run{run_no}.jsonl'
    if run_no == 3:
        R1 = {json.loads(l)['fix']: json.loads(l) for l in open(HERE + f'results-v3-{name}-run1.jsonl')}
        R2 = {json.loads(l)['fix']: json.loads(l) for l in open(HERE + f'results-v3-{name}-run2.jsonl')}
        fixes = [f for f in fixes if not settled(R1[f], R2[f])]
        print('run 3 needed for', len(fixes), 'of', len(T), flush=True)
    done = {json.loads(l)['fix'] for l in open(out)} if os.path.exists(out) else set()
    def work(f):
        try:
            r = judge(f, tuple(T[f]['quotes']), run_no)
        except Exception as e:
            r = {'fix': f, 'origin': None, 'note': f'error {e}', 'usd': 0}
        r['truth'] = sorted(T[f]['truth'])
        with open(out, 'a') as fh:
            fh.write(json.dumps(r) + '\n')
        print(f, 'origin', r.get('origin'), 'truth', r['truth'], f"${r.get('usd', 0):.3f}", flush=True)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(work, [f for f in fixes if f not in done]))
