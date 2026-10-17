"""Silver run: frozen attribution v3 (judge_v3 + agent_p3 + cascade_v3 logic, unchanged) over the 1,118 window fixes
merged 2026-05-12..08-19 that have no developer-named origin (silver-fixes.json). Own result files (results-*-silver-*).
Stages: judge runs 1-2 -> run 3 where unsettled -> agent on abstentions + trigger hunt -> silver labels.
Calls that fail (e.g. a subscription usage limit) are retried after a pause.
    python3 silver_run.py [--agent-sample N] [--stage judge|agent|hunt|labels|all]   (resumable; default N=300, all)
The agent only runs on a random sample of the judge's abstentions: a fixed-seed shuffle, so raising N later extends the
same sample. Labels carry `agent_sampled`; unsampled abstentions are "not tried", not "no origin" (weight results by
abstentions / N). The trigger hunt (small) runs on all its fixes."""
import json, os, random, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import judge_v3 as J
import agent_p3 as A
import cascade_v3 as C

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
FIXES = json.load(open(HERE + 'silver-fixes.json'))
WORKERS = 3


def load(fn):
    p = HERE + fn
    return {json.loads(l)['fix']: json.loads(l) for l in open(p)} if os.path.exists(p) else {}


def stage(fn, fixes, fn_call):
    for attempt in range(4):
        done = load(fn)
        # retry only transient failures (unparsed output, e.g. a usage limit); a deterministic code error is logged once and kept
        todo = [f for f in fixes if f not in done or done[f].get('note') in ('unparsed', 'no final answer')]
        if not todo:
            return
        if attempt:
            print(f'{fn}: retrying {len(todo)} after a pause', flush=True)
            time.sleep(600)
        def work(f):
            try:
                r = fn_call(f)
            except Exception as e:
                r = {'fix': f, 'origin': None, 'note': f'error {e}', 'usd': 0}
            with open(HERE + fn, 'a') as fh:
                fh.write(json.dumps(r) + '\n')
        with ThreadPoolExecutor(WORKERS) as ex:
            list(ex.map(work, todo))
        print(f'{fn}: {len(load(fn))}/{len(fixes)}', flush=True)


if __name__ == '__main__':
    os.makedirs('/tmp/llm-worker-empty', exist_ok=True)
    only = sys.argv[sys.argv.index('--stage') + 1] if '--stage' in sys.argv else 'all'
    run_ = lambda st: only in (st, 'all')
    for k in (1, 2) if run_('judge') else ():
        stage(f'results-v3-silver-run{k}.jsonl', FIXES, lambda f, k=k: J.judge(f, (), k))
    R1, R2 = load('results-v3-silver-run1.jsonl'), load('results-v3-silver-run2.jsonl')
    if run_('judge'):
        stage('results-v3-silver-run3.jsonl', [f for f in FIXES if not J.settled(R1[f], R2[f])], lambda f: J.judge(f, (), 3))
    JA = C.judge_answers('silver')
    n = int(sys.argv[sys.argv.index('--agent-sample') + 1]) if '--agent-sample' in sys.argv else 300
    abst = sorted(f for f in FIXES if not JA[f]['origin'])
    random.Random(20261008).shuffle(abst)
    sample = set(abst[:n])
    print(f'agent sample: {len(sample)} of {len(abst)} abstentions', flush=True)
    if run_('agent'):
        stage('results-p3-silver-judge-none-run1.jsonl', sorted(sample), lambda f: A.run(f, (), 1))
    hunt = {f: JA[f]['origin'] for f in FIXES if JA[f]['origin'] and C.needs_hunt(f, JA[f])} if run_('hunt') or run_('labels') else {}
    if run_('hunt'):
        stage('results-p3-silver-hunt-run1.jsonl', sorted(hunt), lambda f: A.run(f, (), 1, hunt_pick=hunt[f]))
    if not run_('labels'):
        sys.exit(0)
    final = C.final('silver', 'full')
    with open(HERE + 'silver-labels.jsonl', 'w') as fh:
        for f in FIXES:
            o, st = final.get(f, (None, None))
            fh.write(json.dumps({'fix': f, 'origin': o, 'stage': st, 'judge_abstained': f in abst, 'agent_sampled': f in sample}) + '\n')
    n = sum(1 for f in FIXES if final.get(f, (None,))[0])
    print(f'SILVER DONE: {n} of {len(FIXES)} fixes attributed (agent sample {len(sample)} of {len(abst)} abstentions)', flush=True)
