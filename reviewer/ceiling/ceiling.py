"""Ceiling analysis (see PLAN.md). Read-only on git repo and GitHub; claude CLI, subscription only."""
import concurrent.futures as cf, hashlib, json, os, subprocess, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
MX = os.path.dirname(HERE.rstrip('/')) + '/'
sys.path.insert(0, MX)
import quota as Q
GIT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/bench-work/n8n-history'
CAP_USD, W_STOP, MAXL = 35.0, 0.78, 1500
TDIR = HERE + 'transcripts/'
WORK = os.environ.get('CEILING_WORK', '/tmp/ceiling-cwd')
CATS = ('DIFF', 'REPO', 'LATER', 'LABEL_WRONG')
LOCK = threading.Lock()
STATE = {'usd': 0.0, 'stop': None}

assert hashlib.sha256(open(HERE + 'PLAN.md', 'rb').read()).hexdigest() == open(HERE + 'PLAN.sha256').read().split()[0], 'PLAN.md changed'
bad = [k for k in os.environ if k.startswith('ANTHROPIC_')]
if bad:
    raise SystemExit(f'subscription only: unset {bad}')


def git(*a):
    return subprocess.run(['git', '-C', GIT, *a], capture_output=True, text=True, check=True).stdout


def cut(s):
    l = s.splitlines()
    return s if len(l) <= MAXL else '\n'.join(l[:MAXL]) + f'\n[... cut: {len(l) - MAXL} more lines ...]'


def commit_diff(sha, first=()):
    """Header + stat + per-file diffs; files in `first` (touched by the fix) come first, then the rest; cut at MAXL lines."""
    head = git('show', '--first-parent', '--format=commit %H%nDate: %ad%n%n%B', '--stat', sha)
    files = git('diff-tree', '--no-commit-id', '--name-only', '-r', sha + '^1', sha).split()
    order = [f for f in files if f in first] + [f for f in files if f not in first]
    parts = [git('diff', sha + '^1', sha, '--', f) for f in order]
    return cut(head + '\n' + ''.join(parts))


def touched(sha):
    return set(git('diff-tree', '--no-commit-id', '--name-only', '-r', sha + '^1', sha).split())


def gather():
    S = json.load(open(MX + 'newset2-run-v1/newset-set.json'))
    order = json.load(open(MX + 'ideacheck-v2/sample.json'))['idea_miss_order']
    items = {}
    for pr in order:
        b = S['bugs'][pr]
        meta = json.loads(subprocess.run(['gh', 'pr', 'view', pr, '--repo', 'n8n-io/n8n', '--json', 'title,body'],
                                         capture_output=True, text=True, check=True).stdout)
        fixes = [{'pr': f, 'sha': S['fix_sha'][f], 'text': commit_diff(S['fix_sha'][f])} for f in b['fixes']]
        first = set().union(*[touched(S['fix_sha'][f]) for f in b['fixes']])
        items[pr] = {'pr': pr, 'sha': b['sha'], 'title': meta['title'], 'body': (meta.get('body') or '')[:6000],
                     'diff': commit_diff(b['sha'], first), 'fixes': fixes}
    return items


DEFS = """Categories:
- DIFF: the bug is visible in the bug PR diff alone (a careful reviewer who reads only the diff and the PR text could see it).
- REPO: to see the bug, the reviewer needs code that exists in the repository at the bug PR commit but is outside the diff (callers, other modules, contracts, config).
- LATER: to see the bug, the reviewer needs knowledge that did not exist at PR time (a later code change, an external API change, runtime data or load, a later product decision).
- LABEL_WRONG: the fix does not repair a defect that this bug PR wrote (the defect existed before, came from another change, or the fix is a feature or refactor, not a repair)."""

ANSWER = """Answer with ONE JSON object only, no other text:
{"category": "DIFF|REPO|LATER|LABEL_WRONG", "confidence": 0.0-1.0, "reason": "one sentence in general words, no code quotes, no identifiers"}"""

ROLE = {
    'A': "You classify why a code reviewer could or could not find a bug at pull request time. A later fix PR is labelled as repairing a defect that the bug PR introduced. Read both and decide what a reviewer would have needed to see the defect when the bug PR was open.",
    'B': "You classify why a code reviewer could or could not find a bug at pull request time. A later fix PR is labelled as repairing a defect that the bug PR introduced. Be skeptical: assume the label may be wrong. First check whether the fix really repairs a defect that the bug PR wrote. Only if it does, decide what a reviewer would have needed to see the defect when the bug PR was open.",
    'ADJ': "You are the adjudicator. Two graders classified why a code reviewer could or could not find a bug at pull request time, and they disagree. Read the evidence and both answers, then give the final category.",
}


def body(it):
    fx = '\n\n'.join(f"=== FIX PR #{f['pr']} (commit with message and diff) ===\n{f['text']}" for f in it['fixes'])
    return (f"=== BUG PR #{it['pr']} ===\nTitle: {it['title']}\nBody:\n{it['body']}\n\n=== BUG PR DIFF (vs first parent) ===\n{it['diff']}\n\n{fx}")


def prompt(role, it, a=None, b=None):
    p = ROLE[role] + '\n\n' + DEFS + '\n\n' + body(it) + '\n\n'
    if role == 'ADJ':
        p += f"=== GRADER A (neutral) ===\n{json.dumps(a)}\n\n=== GRADER B (skeptical) ===\n{json.dumps(b)}\n\n"
    return p + ANSWER


def parse(txt):
    s, e = txt.find('{'), txt.rfind('}')
    try:
        o = json.loads(txt[s:e + 1])
    except Exception:
        return None
    return o if o.get('category') in CATS else None


def call(pr, role, p):
    with LOCK:
        if STATE['stop']:
            return None
        if STATE['usd'] >= CAP_USD:
            STATE['stop'] = f'cost cap {STATE["usd"]:.2f}'
            return None
        n = Q.newest(TDIR) or Q.newest()
        if n and (n.get('W') or 0) >= W_STOP:
            STATE['stop'] = f'W {n["W"]:.2f}'
            return None
    out = HERE + f'out/{pr}-{role}.json'
    if os.path.exists(out):
        return json.load(open(out))
    r = subprocess.run(['claude', '-p', '--model', 'opus', '--effort', 'high', '--tools', '', '--strict-mcp-config',
                        '--setting-sources', '', '--no-session-persistence', '--max-turns', '2', '--output-format', 'stream-json', '--verbose'],
                       input=p, capture_output=True, text=True, timeout=1800, cwd=WORK)
    os.makedirs(TDIR, exist_ok=True)
    open(TDIR + f'{pr}-{role}-{int(time.time())}.jsonl', 'w').write(r.stdout)
    ev = [json.loads(l) for l in r.stdout.splitlines() if l.startswith('{')]
    fin = next((e for e in reversed(ev) if e.get('type') == 'result'), {})
    usd = fin.get('total_cost_usd') or 0.0
    ans = parse(fin.get('result', '') or '')
    res = {'answer': ans, 'usd': usd, 'raw': (fin.get('result') or '')[:2000], 'model': next((e.get('model') for e in ev if e.get('type') == 'system'), None)}
    with LOCK:
        STATE['usd'] += usd
    if ans:
        json.dump(res, open(out, 'w'), indent=1)
    print(pr, role, ans and ans['category'], f'{usd:.2f}', f'total {STATE["usd"]:.2f}', flush=True)
    return res


def run_item(it):
    pr = it['pr']
    with cf.ThreadPoolExecutor(2) as ex:
        fa, fb = ex.submit(call, pr, 'A', prompt('A', it)), ex.submit(call, pr, 'B', prompt('B', it))
        a, b = fa.result(), fb.result()
    if not (a and a['answer'] and b and b['answer']):
        return {'pr': pr, 'final': None, 'A': a, 'B': b}
    ca, cb = a['answer']['category'], b['answer']['category']
    row = {'pr': pr, 'title': it['title'], 'A': a['answer'], 'B': b['answer'], 'agree': ca == cb,
           'usd': a['usd'] + b['usd']}
    if ca == cb:
        row['final'] = ca
    else:
        j = call(pr, 'ADJ', prompt('ADJ', it, a['answer'], b['answer']))
        row['ADJ'] = j and j['answer']
        row['final'] = j and j['answer'] and j['answer']['category']
        row['usd'] += (j or {}).get('usd', 0)
    return row


def main():
    os.makedirs(HERE + 'out', exist_ok=True)
    cache = HERE + 'items.json'
    items = json.load(open(cache)) if os.path.exists(cache) else gather()
    json.dump(items, open(cache, 'w'), indent=1)
    with cf.ThreadPoolExecutor(3) as ex:
        rows = list(ex.map(run_item, items.values()))
    done = [r for r in rows if r.get('final')]
    counts = {c: sum(r['final'] == c for r in done) for c in CATS}
    ag = [r for r in rows if 'agree' in r]
    res = {'plan_sha256': open(HERE + 'PLAN.sha256').read().split()[0], 'n': len(rows), 'n_final': len(done),
           'counts': counts, 'agreement': f"{sum(r['agree'] for r in ag)}/{len(ag)}",
           'usd_total': round(sum(r.get('usd', 0) for r in rows), 2), 'stop': STATE['stop'],
           'W_end': (Q.newest(TDIR) or {}).get('W'), 'items': rows}
    json.dump(res, open(HERE + 'RESULT.json', 'w'), indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != 'items'}, indent=1))


if __name__ == '__main__':
    main()
