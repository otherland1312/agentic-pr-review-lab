"""Cascade v3 (failures/ADJUDICATION-FAILURES.md §3).
1. Judge v3 (runs 1-2, run 3 only if unsettled), rule majority_one_high.
2. Trigger hunt: if the judge's pick is writer-only (no agreeing run names it as trigger) and it merged > 90 days before
   the fix, the agent (hunt mode, grep_recent) looks for a later exposure trigger. Its VALIDATED trigger replaces the pick;
   otherwise the judge's pick stands (no abstention is added).
3. If the judge abstains: the agent's answer is accepted at confidence high, or at medium when its trigger is validated.
Variants for the pre-set fallback order: 'full', 'no_rule' (agent high only), 'no_hunt', 'bugfix_only'.
    python3 cascade_v3.py <set>      scores all variants + the v2 baseline on window86 / older-dev"""
import datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules
from harness import git, fix_commit, ancestry_map, load_truth

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'


def _load(fn):
    p = HERE + fn
    return {json.loads(l)['fix']: json.loads(l) for l in open(p)} if os.path.exists(p) else {}


def judge_answers(name):
    R = {k: _load(f'results-v3-{name}-run{k}.jsonl') for k in (1, 2, 3)}
    out = {}
    for f in set(R[1]) | set(R[2]):
        runs = [R[k][f] for k in (1, 2, 3) if f in R[k]]
        o = rules.RULES['majority_one_high'](runs)
        agreeing = [r for r in runs if o and r.get('origin') == o]
        out[f] = {'origin': o, 'writer_only': bool(o) and not any(r.get('trigger') == o for r in agreeing), 'runs': runs}
    return out


def age_days(f, pr):
    sha, parent = fix_commit(f)
    amap = ancestry_map(parent)
    if pr not in amap:
        return None
    a = dt.datetime.fromisoformat(git('log', '-1', '--format=%cI', amap[pr]).strip())
    b = dt.datetime.fromisoformat(git('log', '-1', '--format=%cI', parent).strip())
    return (b - a).days


def needs_hunt(f, ans):
    if not ans['origin'] or not ans['writer_only']:
        return False
    d = age_days(f, ans['origin'])
    return d is not None and d > 90


def final(name, variant='full'):
    J = judge_answers(name)
    NONE = _load(f'results-p3-{name}-judge-none-run1.jsonl')
    HUNT = _load(f'results-p3-{name}-hunt-run1.jsonl')
    res = {}
    for f, ans in J.items():
        o, stage = ans['origin'], 'judge'
        if o and variant in ('full', 'no_rule') and f in HUNT and HUNT[f].get('trigger') and HUNT[f]['trigger'] != o:
            o, stage = HUNT[f]['trigger'], 'hunt'
        if not o:
            a = NONE.get(f, {})
            if a.get('origin'):
                if a.get('confidence') == 'high':
                    o, stage = a['origin'], 'agent'
                elif variant in ('full', 'no_hunt') and a.get('confidence') == 'medium' and a.get('trigger') and a['origin'] == a['trigger']:
                    o, stage = a['origin'], 'agent_medium_trigger'
        res[f] = (o, stage)
    return res


if __name__ == '__main__':
    import judge_v2
    name = sys.argv[1] if len(sys.argv) > 1 else 'dev'
    T = judge_v2.dev_sets(name)
    if '--corrected' in sys.argv:   # second report: blind-panel corrections, applied to baseline and v3 alike
        corr = json.load(open(HERE + 'panel/LABEL-CORRECTIONS.json'))
        T = {f: (dict(v, truth={corr['replace'][f]['to']}) if f in corr['replace'] else v) for f, v in T.items() if f not in corr['drop']}
        print('labels: panel-corrected (replaced', len(corr['replace']), ', dropped', len(corr['drop']), ')')
    else:
        print('labels: strict developer-named (primary)')
    W = set(load_truth('window86'))
    import p3_cascade as base   # v2 cascade baseline (judge v2 -> agent high)
    def score(get, fixes):
        r = w = 0
        for f in fixes:
            o = get(f)
            if o:
                r += o in T[f]['truth']; w += o not in T[f]['truth']
        return r, w, len(fixes) - r - w, r - 2 * w
    sets = {'window86': sorted(W & set(T)), 'older-dev': sorted(set(T) - W)}
    rows = {'v2 baseline (judge v2 -> agent high)': None}
    for v in ('full', 'no_rule', 'no_hunt', 'bugfix_only'):
        rows[f'v3 {v}'] = final(name, v)
    import rules as R2
    for label, res in rows.items():
        if res is None:
            get = lambda f: (lambda o: o if o else (base.A[f]['origin'] if f in base.A and base.A[f].get('origin') and base.A[f].get('confidence') == 'high' else None))(
                R2.RULES['majority_one_high']([base.RJ[k][f] for k in (1, 2, 3) if f in base.RJ[k]]))
        else:
            get = lambda f, res=res: res.get(f, (None, None))[0]
        print(f"{label:40s} " + ' | '.join(f"{s}: R {x[0]:3d} W {x[1]:3d} none {x[2]:3d} R-2W {x[3]:+4d}" for s, fs in sets.items() for x in [score(get, fs)]))
