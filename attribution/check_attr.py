"""Attribution check of the reviewer check-set bug labels (owner 2026-10-12, step 1 of APPLICATION-MESSAGE.md).
Frozen attribution v3 (judge_v3 + agent_p3 + cascade_v3 logic, unchanged; same driver pattern as silver_run.py) over every fix
of the 45 bug PRs of reviewer-dev/sets.json 'check' (Jul-Aug analysis half; not sealed). Blind: v3 gets only the fix, never
the labelled PR. Own result files (results-*-checkattr-*). The agent runs on ALL judge abstentions (no sample).
Afterwards each label is compared with v3's answer:
  confirmed     v3 names the labelled PR for at least one fix of that PR
  other-origin  v3 names another PR for every fix it answers (label contradicted)
  unresolved    v3 gives no answer for any fix (abstention is not a verdict on the label)
    python3 check_attr.py [--stage judge|agent|hunt|labels|all]     (resumable; PAID: about $0.1/fix judge, $0.45/fix agent)
Writes checkattr-labels.jsonl (per fix) and checkattr-report.json (per PR + counts)."""
import json, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import silver_run as S   # reuse load() and stage() (retry logic) unchanged
import judge_v3 as J
import agent_p3 as A
import cascade_v3 as C

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
BY_PR = json.load(open(HERE + 'check-fixes-by-pr.json'))   # {labelled bug PR: [fix PRs]} from sets.json check + fixes_of
FIXES = sorted({f for v in BY_PR.values() for f in v})
NAME = 'checkattr'

if __name__ == '__main__':
    os.makedirs('/tmp/llm-worker-empty', exist_ok=True)
    only = sys.argv[sys.argv.index('--stage') + 1] if '--stage' in sys.argv else 'all'
    run_ = lambda st: only in (st, 'all')
    for k in (1, 2) if run_('judge') else ():
        S.stage(f'results-v3-{NAME}-run{k}.jsonl', FIXES, lambda f, k=k: J.judge(f, (), k))
    R1, R2 = S.load(f'results-v3-{NAME}-run1.jsonl'), S.load(f'results-v3-{NAME}-run2.jsonl')
    if run_('judge'):
        S.stage(f'results-v3-{NAME}-run3.jsonl', [f for f in FIXES if not J.settled(R1[f], R2[f])], lambda f: J.judge(f, (), 3))
    JA = C.judge_answers(NAME)
    abst = sorted(f for f in FIXES if not JA[f]['origin'])
    print(f'judge abstentions: {len(abst)} of {len(FIXES)}', flush=True)
    if run_('agent'):
        S.stage(f'results-p3-{NAME}-judge-none-run1.jsonl', abst, lambda f: A.run(f, (), 1))
    hunt = {f: JA[f]['origin'] for f in FIXES if JA[f]['origin'] and C.needs_hunt(f, JA[f])}
    if run_('hunt'):
        S.stage(f'results-p3-{NAME}-hunt-run1.jsonl', sorted(hunt), lambda f: A.run(f, (), 1, hunt_pick=hunt[f]))
    if not run_('labels'):
        sys.exit(0)
    final = C.final(NAME, 'full')
    with open(HERE + 'checkattr-labels.jsonl', 'w') as fh:
        for f in FIXES:
            o, st = final.get(f, (None, None))
            fh.write(json.dumps({'fix': f, 'origin': o, 'stage': st, 'judge_abstained': f in abst}) + '\n')
    per = {}
    for pr, fx in BY_PR.items():
        ans = [final.get(f, (None, None))[0] for f in fx]
        st = 'confirmed' if pr in ans else ('other-origin' if any(ans) else 'unresolved')
        per[pr] = {'status': st, 'fixes': {f: final.get(f, (None, None))[0] for f in fx}}
    cnt = {s: sum(v['status'] == s for v in per.values()) for s in ('confirmed', 'other-origin', 'unresolved')}
    json.dump({'counts': cnt, 'n_prs': len(per), 'n_fixes': len(FIXES), 'per_pr': per}, open(HERE + 'checkattr-report.json', 'w'), indent=1)
    print('CHECKATTR DONE', json.dumps(cnt), flush=True)
