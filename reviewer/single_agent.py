"""Single tool-using agent arm for the ITER validation round (USER-DECISIONS 2026-10-11 option B; FARULE-DECISION §3 step 3;
ITER-PREREG). VALIDATION-BUILD 2026-10-11. Descriptive third arm, never a FINAL candidate.
Base: reviewer-eval/reviewers/repo_agent.py (the only existing tool-using single agent). repo_agent runs through
evaluate.run_agentic: bridge network, read-only /repo, no /base, no tests, max 2 alerts, its own sibling-contract checklist.
This adapter keeps the idea (one agent, repository access) and moves it into the mas-exec sandbox, so that the only design
difference to the MAS is the number of agents:
- sandbox.run_agent: own writable reflink copies of the prepared /repo (merge) and /base (parent) trees, deps installed,
  internal network, Anthropic-only proxy, audit, transcript; model pin claude-opus-5-5; effort high (as MAS agents).
- /pr = the same files the MAS refuter gets: pr.md, files.txt, diff.patch, hunks/, s0.md (shared S0 from out-s0/<pr>, made by
  run.s0 if missing). No map.md, no known.md, no v1b findings, no other agent output.
- Checklist: the v1b checklist items 1-7 and the v1b severity / fix_likelihood definitions, verbatim from
  reviewers/impact_v1b.IMPACT_V1B; test rules verbatim from prompts_l1.TEST_RULES. One agent, no refuter, no dedup.
- Budget: SA_USD (default 15.0 = l1 mean $/PR on SMOKE, DECISION-L1.json), SA_TURNS (default 150), wall 2.5 h.
- Output: up to 5 findings; reviewers/single_agent.py turns them into at most 3 alerts {file, line, problem, severity,
  confidence} (major + high/medium, ranked by fix_likelihood; +15 if the harness re-run of the agent's own test passes,
  the same bump and re-run rule as MAS S5 via run.rerun).
    python3 single_agent.py render <pr>              -> prints system prompt + prompt (no model, no docker)
    python3 single_agent.py run <pr> [<pr> ...] --go [--parallel N]   -> PAID: one agent per PR, then harness re-run
    python3 single_agent.py rerun <pr> [<pr> ...]    -> harness re-run of stored tests only ($0, docker test containers)
Results: out-single[-<SA_OUT_TAG>]/<pr>/{agent.json, findings.json, verdicts.json, summary.json}."""
import hashlib, json, os, re, shutil, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
_CWD = os.getcwd()
# run.py import only (helpers s0, rerun, parse_out, git); this arm uses no MAS prompt. VALIDATION-CODECHECK P2: never inherit c1
if os.environ.get('MX_VARIANT', 'l1') != 'l1':
    raise SystemExit(f"single_agent.py: MX_VARIANT={os.environ['MX_VARIANT']} from the shell; unset it or set MX_VARIANT=l1")
os.environ['MX_VARIANT'] = 'l1'
import run as R
os.chdir(_CWD)
import prompts_l1 as PL
from reviewers import impact_v1b as V1B

SB = R.SB
TAG = os.environ.get('SA_OUT_TAG', '')
assert re.fullmatch(r'[a-z0-9]*', TAG)
OUT = HERE + 'out-single' + (f'-{TAG}' if TAG else '') + '/'
SA_USD = float(os.environ.get('SA_USD', '15.0'))
SA_TURNS = int(os.environ.get('SA_TURNS', '150'))
SA_WALL = 9000
QUOTA_STOP = threading.Event()   # VALREC-DECISION F4: set by the first quota stop
PILOT = {'30680'}   # POOL clean PR, already used by the FA dry run, not in SMOKE/ITER/ITER2/GATE or the calibration pools
ITER = set(R.SPL['ITER']['bugs'] + R.SPL['ITER']['clean'])
GATE = set(R.SPL['GATE']['bugs'] + R.SPL['GATE']['clean'])

_v = V1B.IMPACT_V1B
CHECKLIST = _v[_v.index('Check the PR\'s ASSUMPTIONS'):_v.index('Return ONLY JSON:')].rstrip()
SEVERITY = _v[_v.index('"major" = a maintainer'):].rstrip()
ENV = PL.ENV.replace('You have at most ~60 turns.', f'You have at most ~{SA_TURNS} turns.') \
            .replace('Around turn 45 stop exploring', f'Around turn {SA_TURNS - 20} stop exploring') \
            .replace(', and for some roles map.md (facts\n  collected by a mapper agent; hints, may be incomplete)', '')
assert ENV != PL.ENV and 'map.md' not in ENV and f'~{SA_TURNS} turns' in ENV

SYSTEM = ENV + '\n' + PL.TEST_RULES + """
ROLE: REVIEWER. You are the only reviewer of this PR. Nobody checks your findings after you. Review the PR before it is merged.
""" + CHECKLIST + """
How to work: read /pr/pr.md, /pr/files.txt, /pr/s0.md and the hunks; open the changed files, their callers and sibling code in
/repo, and the old code in /base. When a concrete wrong outcome can be shown by a test, write a minimal new test file and run it
on /repo and on /base with the commands in /pr/s0.md. A test that fails on /repo and passes on /base (regression), or fails on
/repo with an assertion that matches your claim (new feature), is the strongest evidence. A finding without a test is allowed if
the code evidence is clear.
Report at most 5 findings, most important first. An empty list is a fine answer.
Your final message must be ONLY this JSON:
{"findings": [{"file": "path", "line": <int>, "assumption": "the assumption that is wrong", "trigger": "realistic situation",
  "wrong_outcome": "what breaks for whom", "severity": "major|minor", "confidence": "high|medium|low", "fix_likelihood": <0-100>,
  "evidence": [{"file": "/repo/... or /base/...", "line": <int>, "quote": "one line copied verbatim"}],
  "exec": null or {"kind": "regression|new_feature", "test_file": "/repo/packages/...", "cmd": "the command you ran (cd ... && ...)",
                   "repo_result": "short", "base_result": "short"}}]}
""" + SEVERITY
PROMPT = 'Review the PR in /pr. Start with /pr/pr.md, /pr/files.txt, /pr/s0.md and /pr/hunks/index.tsv.'
PROMPT_SHA = hashlib.sha256((SYSTEM + '\n' + PROMPT).encode()).hexdigest()[:12]
RUN_SHA = hashlib.sha256(open(os.path.abspath(__file__), 'rb').read()).hexdigest()[:12]


def allowed(pr):
    return pr in R.DEV and pr not in GATE and (pr in ITER or pr in PILOT)


def pub_for(pr, d):
    """The refuter's /pr content from the shared S0 (run.s0), copied into <d>/pub."""
    s0d = f'{R.S0D}{pr}'
    os.makedirs(s0d, exist_ok=True)
    s0r = R.s0(pr, s0d)
    pub = f'{d}/pub'
    if s0r.get('skipped'):
        return None, s0r
    if not os.path.exists(f'{pub}/.ok'):
        shutil.rmtree(pub, ignore_errors=True)
        os.makedirs(pub)
        for fn in ('pr.md', 'files.txt', 'diff.patch', 's0.md'):
            shutil.copy(f'{s0d}/pub/{fn}', pub)
        shutil.copytree(f'{s0d}/pub/hunks', f'{pub}/hunks')
        open(f'{pub}/.ok', 'w').write('ok')
    return pub, s0r


def harness(pr, d, fs):
    """MAS S5 rule: a finding with an exec block gets run.rerun() (2 runs on /repo and /base, outside the agent)."""
    vs = []
    for i, f in enumerate(fs):
        ex = f.get('exec') if isinstance(f.get('exec'), dict) else None
        v = {'cand': f'single-{i}', 'role': 'single', 'exec': ex, 'intent': {}}
        if ex and ex.get('test_file'):
            try:
                v['rerun'] = R.rerun(pr, d, v)
            except Exception as e:
                v['rerun'] = {'ok': False, 'why': f'harness error: {str(e)[:200]}'}
        vs.append({'cand': v['cand'], 'rerun': v.get('rerun')})
    return vs


def review(pr, go=False):
    assert allowed(pr), f'{pr}: single agent runs only on ITER PRs and the pilot PR {sorted(PILOT)} (never GATE or sealed)'
    d = f'{OUT}{pr}'
    os.makedirs(d, exist_ok=True)
    if os.path.exists(f'{d}/summary.json'):
        return json.load(open(f'{d}/summary.json'))
    t0 = time.time()
    pub, s0r = pub_for(pr, d)
    if pub is None:
        summ = {'pr': pr, 'skipped': s0r['skipped'], 'usd': 0, 'audit': [], 'variant': 'single', 'prompt_sha': PROMPT_SHA}
        R.jdump([], f'{d}/findings.json'); R.jdump(summ, f'{d}/summary.json')
        return summ
    ish = hashlib.sha256((SYSTEM + '\n' + PROMPT + f'\n{SB.MODEL_PIN}\nhigh\n{SA_USD}\n{SA_TURNS}').encode()).hexdigest()[:16]
    af = f'{d}/agent.json'
    if os.path.exists(af):
        r = R.jload(af)
        assert r.get('in_sha') == ish, f'{pr}: cached agent.json was made with another prompt or limits; move {d} away'
    else:
        if not go:
            raise SystemExit(f'{pr}: no cached agent output; a model call needs --go (paid, needs approval)')
        if QUOTA_STOP.is_set():
            raise SystemExit(f'{pr}: QUOTA_STOP set; no agent start')
        for attempt in range(3):
            r = SB.run_agent(pr, 'single', SYSTEM, PROMPT, model=SB.MODEL_PIN, effort='high', max_turns=SA_TURNS, timeout=SA_WALL,
                             tag='sa-', prdir=pub, budget=SA_USD, keep_dir=f'{d}/keep/single')
            if r['is_error'] and not r['output'] and not (r['usage'] or {}).get('usd'):
                r['infra_fail'] = True
            if not r['infra_fail']:
                break
            R.jdump(r, f'{af}.failed{attempt}')
            if r.get('quota'):   # VALREC F4: no retry; re-run after the window resets
                QUOTA_STOP.set()
                break
            time.sleep(30 * (attempt + 1))
        r['role'], r['in_sha'] = 'single', ish
        if r['infra_fail']:
            raise SystemExit(f'{pr}: INFRA FAIL{" (QUOTA)" if r.get("quota") else ""} {r["stderr"][-200:]}')
        R.jdump(r, af)
    js = R.parse_out(d, r, 'findings')
    fs = [f for f in (js or {}).get('findings') or [] if isinstance(f, dict)][:5]
    R.jdump(fs, f'{d}/findings.json')
    vs = harness(pr, d, fs)
    R.jdump(vs, f'{d}/verdicts.json')
    u = r.get('usage') or {}
    summ = {'pr': pr, 'variant': 'single', 'out_tag': TAG, 'prompt_sha': PROMPT_SHA, 'run_sha': RUN_SHA, 'model': SB.MODEL_PIN,
            'usd': round(u.get('usd') or 0, 2), 'turns': u.get('turns'), 'secs': round(time.time() - t0), 'agent_secs': u.get('secs'),
            'audit': r.get('audit') or [], 'models': r.get('models'), 'is_error': r.get('is_error'), 'subtype': r.get('subtype'),
            'timed_out': r.get('timed_out'), 'parse_ok': js is not None, 'salvaged': bool((js or {}).get('_salvaged')),
            'n_findings': len(fs), 'n_exec': sum(1 for f in fs if isinstance(f.get('exec'), dict)),
            'n_rerun_ok': sum(1 for v in vs if (v.get('rerun') or {}).get('ok')), 'limits': {'usd': SA_USD, 'turns': SA_TURNS, 'wall_s': SA_WALL}}
    R.jdump(summ, f'{d}/summary.json')
    print(f"DONE {pr}: ${summ['usd']} {summ['turns']} turns findings {summ['n_findings']} rerun_ok {summ['n_rerun_ok']} audit {summ['audit'][:2]}", flush=True)
    return summ


def safe(pr, go):
    if QUOTA_STOP.is_set():   # VALREC F4
        print(f'QUOTA STOP {pr}', flush=True)
        return None
    try:
        return review(pr, go)
    except SystemExit as e:
        print(f'STOP {pr}: {e}', flush=True)
    except Exception as e:
        os.makedirs(f'{OUT}{pr}', exist_ok=True)
        open(f'{OUT}{pr}/FAILED', 'w').write(repr(e))
        print(f'FAILED {pr}: {e!r}', flush=True)


if __name__ == '__main__':
    a = sys.argv[1:]
    cmd = a.pop(0)
    par = 1
    if '--parallel' in a:
        i = a.index('--parallel'); par = int(a[i + 1]); del a[i:i + 2]
    go = '--go' in a
    prs = [x for x in a if x != '--go']
    if cmd == 'render':
        pr = prs[0]
        assert allowed(pr), pr
        print(f'=== prompt_sha {PROMPT_SHA}  system chars {len(SYSTEM)}  limits ${SA_USD} {SA_TURNS} turns\n=== SYSTEM\n{SYSTEM}\n=== PROMPT\n{PROMPT}')
        print(f'=== /pr content: pr.md, files.txt, diff.patch, s0.md, hunks/ from {R.S0D}{pr}/pub '
              f'({"present" if os.path.exists(f"{R.S0D}{pr}/pub/s0.md") else "missing: run.s0 makes it at run time"})')
    elif cmd == 'run':
        with ThreadPoolExecutor(par) as ex:
            list(ex.map(lambda p: safe(p, go), prs))
        if QUOTA_STOP.is_set():
            print('QUOTA STOP', flush=True)
            sys.exit(3)
    elif cmd == 'rerun':
        for pr in prs:
            d = f'{OUT}{pr}'
            fs = R.jload(f'{d}/findings.json') or []
            R.jdump(harness(pr, d, fs), f'{d}/verdicts.json')
            print(pr, 'rerun done')
    else:
        raise SystemExit(__doc__)
