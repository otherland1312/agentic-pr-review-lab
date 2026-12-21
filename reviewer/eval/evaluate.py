"""Reviewer evaluation harness: run any reviewer on n8n's attributed bug history and score it the same way.
    python3 evaluate.py <reviewer> --set screen|dev|sealed [--runs 2] [--plan]
A reviewer is a module reviewers/<name>.py with
    STAGES = [{'name': 'review', 'model': 'claude-opus-5-5', 'effort': 'low', 'build': fn(pr, ctx, prev) -> [{'id','system','prompt'}]}]
    def alerts(pr, outs) -> [finding]   # what the reviewer would post as blocking; finding = {file, line, problem, ...}
  outs/prev = {stage_name: {item_id: output_text}} for this PR. Optional per stage: 'reuse': fn(run, set) -> {pr: {item_id: text}}.
Pipeline per run: stage jobs (subscription worker, items of one PR share the prompt cache) -> JUDGE (frozen, the top 3
alerts of each bug PR vs each later fix) -> score. Hit = a bug PR with an alert the judge rates "yes"; false alarm = a clean
PR with any alert. Everything is resumable: jobs live in process-model-data/jobs/ev-*, identical judge prompts are reused.
Sets: screen (subset of dev, see screen_set), dev (122 bugs + 122 clean), sealed (46 + 74; only a reviewer frozen in
FROZEN.json, and only with --final)."""
import argparse, hashlib, importlib, json, math, os, re, subprocess, sys, time
sys.path.insert(0, os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-defect-backtest')
sys.path.insert(0, os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/checks')
sys.path.insert(0, os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/v3/impact-pilot')
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
_argv, sys.argv = sys.argv, ['x', 'none']   # prep.py reads argv at import
os.chdir(os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-defect-backtest')
from bughunt_prep import context
from bughunt_stage2 import JOBS, JUDGE
from prep import fixes_of, fix_text
sys.argv = _argv

SETS = json.load(open(HERE + '../reviewer-dev/sets.json'))
WORKER = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/process-model/llm-worker.mjs'
JUDGE_MODEL, JUDGE_EFFORT = 'claude-opus-5-5', 'low'


def load(job):
    """{id: result} of a job."""
    p = f'{JOBS}{job}/results.jsonl'
    out = {}
    if os.path.exists(p):
        for l in open(p):
            r = json.loads(l)
            if r.get('output'):
                out[r['id']] = r
    return out


def write_job(job, items):
    os.makedirs(JOBS + job, exist_ok=True)
    json.dump(items, open(f'{JOBS}{job}/items.json', 'w'))


def run_job(job, items, model, effort, concurrency=3):
    """Write the job, run the worker until every item has an answer (or the worker gives up), return {id: output}."""
    have = load(job)
    if items and len(set(i['id'] for i in items) - set(have)):
        write_job(job, items)
        print(f'--- {job}: {len(items)} items, {len(have)} done', flush=True)
        subprocess.run(['node', WORKER, job, '--concurrency', str(concurrency), '--model', model, '--effort', effort, '--group', '|'], check=False)
        have = load(job)
    return {k: v['output'] for k, v in have.items()}


TREES = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/ci-work/trees/'
GIT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/bench-work/n8n-history'
IMAGE = 'agentic-pr-pilot-claude-bridge'


def tree_of(pr):
    """Read-only export of the repository at the PR's merge commit (git archive: no .git, no history, no later fixes)."""
    import analysis as A
    t = TREES + pr
    if not os.path.isdir(t):
        os.makedirs(t)
        subprocess.run(f'git -C {GIT} archive {A.F[pr]["sha"]} | tar -x -C {t}', shell=True, check=True)
    return t


def run_agentic(job, items, model, effort, concurrency=3, max_turns=40):
    """Agentic items: Claude Code in the claude-bridge container, repo at merge mounted read-only at /repo, only
    Read/Grep/Glob, no network tools. Every tool call is logged and audited. Same results.jsonl shape as the worker."""
    from concurrent.futures import ThreadPoolExecutor
    import tempfile, threading
    have = load(job)
    todo = [i for i in items if i['id'] not in have]
    if not todo:
        return {k: v['output'] for k, v in have.items()}
    write_job(job, items)
    print(f'--- {job}: {len(items)} agentic items, {len(have)} done', flush=True)
    line = [l for l in open(os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/n8n/.env') if l.startswith('CLAUDE_CODE_OAUTH_TOKEN=')][0]
    fd, envfile = tempfile.mkstemp(prefix='ev-token-', dir=HERE)
    os.write(fd, line.encode()); os.close(fd); os.chmod(envfile, 0o600)
    lock = threading.Lock()

    def one(it):
        tree = tree_of(it['pr'])
        for attempt in range(3):
            p = subprocess.run(['docker', 'run', '--rm', '-i', '--network', 'bridge', '--env-file', envfile, '-v', f'{tree}:/repo:ro', '-w', '/repo',
                                '--memory', '4g', IMAGE, 'claude', '-p', '--model', model, '--effort', effort,
                                '--tools', 'Read,Grep,Glob', '--disallowedTools', 'Bash,WebFetch,WebSearch,Write,Edit',
                                '--strict-mcp-config', '--setting-sources', '', '--no-session-persistence', '--max-turns', str(max_turns),
                                '--system-prompt', it['system'], '--output-format', 'stream-json', '--verbose'],
                               input=it['prompt'], capture_output=True, text=True, timeout=2400)
            ev = [json.loads(l) for l in p.stdout.splitlines() if l.startswith('{')]
            calls = [c for e in ev if e.get('type') == 'assistant' for c in e['message'].get('content', []) if c.get('type') == 'tool_use']
            final = next((e for e in reversed(ev) if e.get('type') == 'result'), {})
            if final and not final.get('is_error') and final.get('result'):
                break
            time.sleep(60 * (attempt + 1))
        paths = json.dumps([c.get('input') for c in calls])
        m = next(iter((final.get('modelUsage') or {}).values()), {})
        row = {'id': it['id'], 'output': final.get('result', ''), 'model': model, 'via': 'subscription-agentic',
               'tool_calls': [{'name': c['name'], 'input': c.get('input')} for c in calls],
               'audit': {'outside_repo': any(not (os.path.normpath(str(v)) + '/').startswith('/repo/') for c in calls for k, v in (c.get('input') or {}).items()
                                             if k in ('file_path', 'path') and v),
                         'web': any(c['name'] not in ('Read', 'Grep', 'Glob') for c in calls)},
               'usage': {'in': m.get('inputTokens', 0), 'cacheRead': m.get('cacheReadInputTokens', 0), 'cacheWrite': m.get('cacheCreationInputTokens', 0),
                         'out': m.get('outputTokens', 0), 'listUsd': final.get('total_cost_usd', 0)}, 'stderr': p.stderr[-300:]}
        with lock:
            with open(f'{JOBS}{job}/results.jsonl', 'a') as f:
                f.write(json.dumps(row) + '\n')
            print(f"ok {it['id']} tools {len(calls)} audit {row['audit']} ${row['usage']['listUsd']:.2f}", flush=True)

    try:
        with ThreadPoolExecutor(concurrency) as ex:
            list(ex.map(one, todo))
    finally:
        os.remove(envfile)
    return {k: v['output'] for k, v in load(job).items()}


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def judge_cache():
    """Earlier JUDGE answers by prompt hash, from every judge job on disk (identical prompt -> identical decision input)."""
    cache = {}
    for job in os.listdir(JOBS):
        if not (job.startswith('ev-') and job.endswith('-judge') or job.startswith('rd-judge')):
            continue
        try:
            items = {i['id']: i for i in json.load(open(f'{JOBS}{job}/items.json'))}
        except Exception:
            continue
        for k, r in load(job).items():
            if k in items and items[k].get('system') == JUDGE:
                cache[sha(items[k]['prompt'])] = r['output']
    return cache


# ---------------- sets ----------------

def screen_set():
    """Quick screen, a fixed subset of dev ranked by difficulty for the frozen impact reviewer (2 dev runs):
    30 hard bugs (missed in both runs), 12 medium (hit or partial in one run), 8 easy (hit in both: regression guard),
    20 hard clean PRs (false alarm in at least one run) + 10 other clean PRs. Hard bugs measure headroom; the rest stop
    a reviewer from winning by alerting on everything."""
    import random
    p = HERE + 'screen.json'
    if os.path.exists(p):
        return json.load(open(p))
    d = json.load(open(HERE + 'difficulty-dev.json'))
    rnd = random.Random(20261009)
    pick = lambda lst, n: sorted(rnd.sample(sorted(lst), min(n, len(lst))))
    b, c = d['bugs'], d['clean']
    s = {'bugs': pick([k for k, v in b.items() if v == 'hard'], 30) + pick([k for k, v in b.items() if v == 'medium'], 12)
                 + pick([k for k, v in b.items() if v == 'easy'], 8),
         'clean': pick([k for k, v in c.items() if v == 'flagged'], 20) + pick([k for k, v in c.items() if v == 'quiet'], 10)}
    json.dump(s, open(p, 'w'), indent=1)
    return s


def screen2_set():
    """ITER-1-DECISION F3: plain random draw from dev, 60 bugs + 50 clean, no difficulty strata (seed 20261010)."""
    import random
    p = HERE + 'screen2.json'
    if not os.path.exists(p):
        rnd = random.Random(20261010)
        json.dump({'bugs': sorted(rnd.sample(sorted(b['pr'] for b in SETS['dev']['bugs']), 60)),
                   'clean': sorted(rnd.sample(sorted(SETS['dev']['clean']), 50))}, open(p, 'w'), indent=1)
    return json.load(open(p))


def get_set(name):
    if name.startswith('probe-'):
        s = json.load(open(f'{HERE}{name}.json'))
        dev = {b['pr'] for b in SETS['dev']['bugs']} | set(SETS['dev']['clean'])
        assert set(s['bugs']) | set(s['clean']) <= dev, 'probe sets may only use dev PRs'
    elif name == 'screen2':
        s = screen2_set()
    elif name == 'screen':
        s = screen_set()
    elif name == 'dev':
        s = {'bugs': [b['pr'] for b in SETS['dev']['bugs']], 'clean': SETS['dev']['clean']}
    elif name == 'sealed':
        s = {'bugs': [b['pr'] if isinstance(b, dict) else b for b in SETS['test_primary']['bugs']], 'clean': SETS['test_primary']['clean']}
    else:
        raise SystemExit(f'unknown set {name}')
    allb = {b['pr']: b for k in ('dev', 'test_secondary') for b in SETS[k]['bugs']}   # gold Jul-Aug bugs are IDs; fixes from fixes_of
    s['fixes'] = {pr: sorted(set(allb.get(pr, {}).get('fixes', [])) | fixes_of.get(pr, set())) for pr in s['bugs']}
    return s


# ---------------- one run ----------------

def review(rev, name, setname, S, run):
    prs = S['bugs'] + S['clean']
    outs = {pr: {} for pr in prs}
    ctx = {}
    getctx = lambda pr: ctx.setdefault(pr, context(pr))
    for st in rev.STAGES:
        done = st['reuse'](run, setname) if 'reuse' in st else {}
        items = []
        for pr in prs:
            if pr in done:
                outs[pr][st['name']] = done[pr]
                continue
            for it in st['build'](pr, getctx, outs[pr]):
                items.append({'id': f"{pr}|{it['id']}", 'system': it['system'], 'prompt': it['prompt'], 'pr': pr})
        tag = 'all' if st.get('shared') else f'r{run}'
        runner = run_agentic if st.get('agentic') else run_job
        got = runner(f"ev-{getattr(rev, 'JOB', name)}-{setname}-{tag}-{st['name']}", items, st.get('model', 'claude-opus-5-5'), st.get('effort', 'low'),
                     st.get('concurrency', 3)) if items else {}
        if hasattr(rev, 'ok') and items:   # C8: re-queue unparsable answers once
            bad = [k for k, v in got.items() if k in {i['id'] for i in items} and not rev.ok(v)]
            if bad:
                job = f"ev-{getattr(rev, 'JOB', name)}-{setname}-{tag}-{st['name']}"
                rows = [l for l in open(f'{JOBS}{job}/results.jsonl') if json.loads(l)['id'] not in bad]
                open(f'{JOBS}{job}/results.jsonl', 'w').writelines(rows)
                print(f'  re-queue {len(bad)} unparsable: {bad[:10]}', flush=True)
                got = runner(job, items, st.get('model', 'claude-opus-5-5'), st.get('effort', 'low'), st.get('concurrency', 3))
        missing = sorted({i['id'] for i in items} - set(got))
        if missing:   # failed or missing items: never score them as "no alert"; rerunning the command retries only these
            raise SystemExit(f"{st['name']}: {len(missing)} items without an answer, not scoring: {missing[:10]}")
        for k, v in got.items():
            pr, iid = k.split('|', 1)
            if pr in outs:
                outs[pr].setdefault(st['name'], {})[iid] = v
    rev.RUN = run
    n = getattr(rev, 'MAX_ALERTS', 3)   # the same top-n list counts for hits and for false alarms
    rev._last_outs = outs
    return {pr: rev.alerts(pr, o)[:n] for pr, o in outs.items()}


def show(f):
    return {k: f.get(k) for k in ('file', 'line', 'problem', 'severity', 'confidence') if f.get(k) is not None}


def judge(name, setname, S, run, A):
    cache = judge_cache()
    items, dec = [], {}
    for pr in S['bugs']:
        shown = [show(f) for f in A.get(pr, [])]
        if not shown:
            continue
        for fx in S['fixes'][pr]:
            prompt = f"## Findings on PR #{pr}\n{json.dumps(shown, indent=1)}\n\n" + fix_text(fx)
            k = f'{pr}<-{fx}'
            if sha(prompt) in cache:
                dec[k] = cache[sha(prompt)]
            items.append({'id': k, 'system': JUDGE, 'prompt': prompt})
    todo = [i for i in items if i['id'] not in dec]
    # only uncached prompts go to the model; a cached decision is never overwritten (judge noise stays out of paired comparisons)
    got = run_job(f'ev-{name}-{setname}-r{run}-judge', todo, JUDGE_MODEL, JUDGE_EFFORT) if todo else {}
    dec.update({k: v for k, v in got.items() if k not in dec})
    res = {}
    for k, out in dec.items():
        m = re.search(r'"match"\s*:\s*"(\w+)"', out or '')
        if m:
            pr = k.split('<-')[0]
            best = {'yes': 2, 'partial': 1}.get(m.group(1), 0)
            res[pr] = max(res.get(pr, 0), best)
    return res


def cost(names, setname, run):
    """Review jobs are named after rev.JOB (shared by variants), the judge job after the module."""
    usd = 0.0
    for job in os.listdir(JOBS):
        if any(job.startswith(f'ev-{n}-{setname}-r{run}-') or run == 1 and job.startswith(f'ev-{n}-{setname}-all-') for n in names) and (job.endswith('-judge') == job.startswith(f'ev-{names[0]}-')):
            usd += sum((r.get('usage') or {}).get('listUsd', 0) for r in load(job).values())
    return usd


# ---------------- score ----------------

def wilson(k, n, z=1.96):
    if not n:
        return (0, 0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0, c - h), min(1, c + h))


def score(name, setname, S, runs):
    rep = {'reviewer': name, 'set': setname, 'n_bugs': len(S['bugs']), 'n_clean': len(S['clean']), 'runs': []}
    per = []
    for run in range(1, runs + 1):
        f = f'{HERE}state/{name}-{setname}-r{run}.json'
        if not os.path.exists(f):
            continue
        st = json.load(open(f))
        hits = sorted(pr for pr in S['bugs'] if st['judge'].get(pr) == 2)
        part = sorted(pr for pr in S['bugs'] if st['judge'].get(pr) == 1)
        fa = sorted(pr for pr in S['clean'] if st['alerts'].get(pr))
        per.append((set(hits), set(fa)))
        rep['runs'].append({'run': run, 'hits': len(hits), 'partial': len(part), 'false_alarms': len(fa),
                            'alerts_per_pr': round(sum(len(v) for v in st['alerts'].values()) / max(1, len(st['alerts'])), 2),
                            'cost_usd': round(st['cost'], 2), 'hit_prs': hits, 'fa_prs': fa})
    if len(per) >= 2:
        h1, f1 = per[0]
        h2, f2 = per[1]
        rep['both_runs'] = {'hits': len(h1 & h2), 'false_alarms': len(f1 & f2)}
        rep['noise'] = {'bug_flips': len(h1 ^ h2), 'clean_flips': len(f1 ^ f2)}
    if per:
        mh = sum(len(h) for h, _ in per) / len(per)
        mf = sum(len(f) for _, f in per) / len(per)
        nb, nc = len(S['bugs']), len(S['clean'])
        rep['mean'] = {'hit_rate': round(mh / nb, 3), 'hit_ci': [round(x, 3) for x in wilson(round(mh), nb)],
                       'fa_rate': round(mf / nc, 3), 'fa_ci': [round(x, 3) for x in wilson(round(mf), nc)]}
    os.makedirs(HERE + 'reports', exist_ok=True)
    json.dump(rep, open(f'{HERE}reports/{name}-{setname}.json', 'w'), indent=1)
    for r in rep['runs']:
        print(f"{name} {setname} run {r['run']}: alerted on {r['hits']}/{rep['n_bugs']} bugs (+{r['partial']} partial), "
              f"false alarms {r['false_alarms']}/{rep['n_clean']} clean, {r['alerts_per_pr']} alerts/PR, ${r['cost_usd']}")
    if 'both_runs' in rep:
        print(f"  both runs: hits {rep['both_runs']['hits']}, false alarms {rep['both_runs']['false_alarms']};"
              f" noise: {rep['noise']['bug_flips']} bug / {rep['noise']['clean_flips']} clean PRs flip")
    return rep


def paired(name, base, setname, S, runs):
    """Per run: dH = bugs this reviewer hits that the base misses (and the reverse), dF = clean PRs it alarms on and the base not."""
    for run in range(1, runs + 1):
        f, g = (f'{HERE}state/{n}-{setname}-r{run}.json' for n in (name, base))
        if not (os.path.exists(f) and os.path.exists(g)):
            continue
        A, B = json.load(open(f)), json.load(open(g))
        hit = lambda st: {pr for pr in S['bugs'] if st['judge'].get(pr) == 2}
        fa = lambda st: {pr for pr in S['clean'] if st['alerts'].get(pr)}
        print(f"  vs {base} run {run}: hits +{len(hit(A) - hit(B))} / -{len(hit(B) - hit(A))}, "
              f"false alarms +{len(fa(A) - fa(B))} / -{len(fa(B) - fa(A))}  (new hits: {sorted(hit(A) - hit(B))})")


def package_of(pr):
    """Main package a PR touches (most changed non-test files), for the same-package chance control."""
    import analysis as A, collections
    names = subprocess.run(['git', '-C', GIT, 'show', '--name-only', '--format=', A.F[pr]['sha']], capture_output=True, text=True).stdout.split()
    c = collections.Counter('/'.join(n.split('/')[:3 if n.startswith('packages/@') else 2]) for n in names if not re.search(r'test|spec', n))
    return c.most_common(1)[0][0] if c else ''


def null_judge(name, setname, S, run, A):
    """Hard null: each bug PR's alerts vs the fix of a DIFFERENT bug PR, same package when possible (seeded).
    The yes-rate is the share of hits a reviewer gets by luck."""
    import random
    rnd = random.Random(f'{setname}-{run}-null')
    flagged = [pr for pr in S['bugs'] if A.get(pr)]
    pk = {pr: package_of(pr) for pr in S['bugs']}
    items = []
    for pr in flagged:
        others = [o for o in S['bugs'] if o != pr and pk[o] == pk[pr] and not set(S['fixes'][o]) & set(S['fixes'][pr])] or \
                 [o for o in S['bugs'] if o != pr and not set(S['fixes'][o]) & set(S['fixes'][pr])]
        o = rnd.choice(sorted(others))
        fx = rnd.choice(S['fixes'][o])
        items.append({'id': f'{pr}<-{fx}', 'system': JUDGE,
                      'prompt': f"## Findings on PR #{pr}\n{json.dumps([show(f) for f in A[pr]], indent=1)}\n\n" + fix_text(fx)})
    got = run_job(f'ev-{name}-{setname}-r{run}-null', items, JUDGE_MODEL, JUDGE_EFFORT) if items else {}
    yes = sum(1 for v in got.values() if re.search(r'"match"\s*:\s*"yes"', v or ''))
    return {'flagged': len(flagged), 'null_yes': yes}


def outcomes(name, setname, S, runs):
    """Per-PR mean over available runs: hit (bugs) and alerted (clean)."""
    st = [json.load(open(f)) for r in range(1, runs + 1) if os.path.exists(f := f'{HERE}state/{name}-{setname}-r{r}.json')]
    if not st:
        return None
    h = {pr: sum(s['judge'].get(pr) == 2 for s in st) / len(st) for pr in S['bugs']}
    fa = {pr: sum(bool(s['alerts'].get(pr)) for s in st) / len(st) for pr in S['clean']}
    return h, fa


def bootstrap(name, base, setname, S, runs, n=10000, prev=0.05, c=0.1):
    """ADJUDICATION (design-review) decision statistic: paired per-PR bootstrap, bugs and clean resampled separately.
    dnet per 100 PRs = 100*prev*dHit - c*100*(1-prev)*dFA (= 5*dHit - 0.1*95*dFA). Picks between arms; not a significance test."""
    import random
    A, B = outcomes(name, setname, S, runs), outcomes(base, setname, S, 2)   # C4: baseline = mean of r1/r2
    if not A or not B:
        return None
    bugs, clean = S['bugs'], S['clean']
    dh = [A[0][p] - B[0][p] for p in bugs]
    df = [A[1][p] - B[1][p] for p in clean]
    net = lambda h, f: 100 * prev * (sum(h) / len(h)) - c * 100 * (1 - prev) * (sum(f) / len(f))
    rnd = random.Random(1)
    sims = sorted(net([dh[rnd.randrange(len(dh))] for _ in dh], [df[rnd.randrange(len(df))] for _ in df]) for _ in range(n))
    res = {'dnet': round(net(dh, df), 3), 'ci90': [round(sims[int(.05 * n)], 3), round(sims[int(.95 * n)], 3)],
           'p_gain': round(sum(x > 0 for x in sims) / n, 3), 'dhit_pp': round(100 * sum(dh) / len(dh), 1), 'dfa_pp': round(100 * sum(df) / len(df), 1)}
    print(f"  bootstrap {name} vs {base}: dnet/100 PRs {res['dnet']:+.2f} (90% {res['ci90']}), P(gain>0) {res['p_gain']}, "
          f"dHit {res['dhit_pp']:+} pp, dFA {res['dfa_pp']:+} pp")
    return res


def frozen_ok(name, path):
    """FROZEN.json = {'reviewers': {name: sha256}, 'files': {abs path: sha256}, 'utc': ...}: the reviewer module and every
    frozen file (judge, context builders, sets, analysis, PREREG) must be unchanged."""
    fz = json.load(open(HERE + 'FROZEN.json')) if os.path.exists(HERE + 'FROZEN.json') else {}
    h = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
    bad = [f for f, x in fz.get('files', {}).items() if not os.path.exists(f) or h(f) != x]
    if bad:
        print('frozen files changed:', bad)
    return fz.get('reviewers', {}).get(name) == h(path) and not bad


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('reviewer')
    ap.add_argument('--set', default='screen2', help='screen | screen2 | dev | sealed | probe-<name> (a json {bugs, clean} of dev PRs)')
    ap.add_argument('--runs', type=int, default=1)
    ap.add_argument('--final', action='store_true', help='required for the sealed set')
    ap.add_argument('--score-only', action='store_true')
    ap.add_argument('--vs', help='paired per-PR comparison with another reviewer on the same set and run')
    ap.add_argument('--null', action='store_true', help='also run the same-package chance-match control')
    a = ap.parse_args()
    path = f'{HERE}reviewers/{a.reviewer}.py'
    if a.set == 'sealed' and not (a.final and frozen_ok(a.reviewer, path)):
        raise SystemExit('sealed set: reviewer must be frozen in FROZEN.json (sha256 of its module) and run with --final')
    rev = importlib.import_module(f'reviewers.{a.reviewer}')
    S = get_set(a.set)
    os.makedirs(HERE + 'state', exist_ok=True)
    print(f'=== {a.reviewer} on {a.set}: {len(S["bugs"])} bugs + {len(S["clean"])} clean, {a.runs} run(s) {time.strftime("%F %T")}', flush=True)
    for run in range(1, a.runs + 1):
        if a.score_only:
            break
        A = review(rev, a.reviewer, a.set, S, run)
        J = judge(a.reviewer, a.set, S, run, A)
        N = null_judge(a.reviewer, a.set, S, run, A) if a.null else None
        SC = {pr: rev.scores(pr, o) for pr, o in rev._last_outs.items()} if hasattr(rev, 'scores') else None   # never shown to the judge
        json.dump({'alerts': {pr: [show(f) for f in v] for pr, v in A.items()}, 'judge': J, 'null': N, 'scores': SC, 'cost': cost([a.reviewer, getattr(rev, 'JOB', a.reviewer)], a.set, run)},
                  open(f'{HERE}state/{a.reviewer}-{a.set}-r{run}.json', 'w'))
    score(a.reviewer, a.set, S, a.runs)
    if a.vs:
        paired(a.reviewer, a.vs, a.set, S, a.runs)
        bootstrap(a.reviewer, a.vs, a.set, S, a.runs)
    print(f'=== EVAL DONE {time.strftime("%F %T")}')
