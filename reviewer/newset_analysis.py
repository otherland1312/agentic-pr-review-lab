"""Analysis of the new test set run (review/NEWSET-ANALYSIS-PLAN.md "Decision" 1, 3-7). New file 2026-10-21. $0, no model.
Inputs are files only (no judge call): l3 outputs (summary.json, alerts.json, p5.json), the frozen judge result file
(judge_step5.run_level output: per PR grade 2 = yes, 1 = partial, finding_index), optional null and diag judge files.
Numbers:
  - hits / denominator, exact Clopper-Pearson 95 % interval. Denominator = complete PRs + infra-final PRs (a PR that still
    fails after the re-runs counts as a miss). PRs not run (quota stop) are listed apart, not in the denominator.
  - partial apart; second fixed result: partial counted as hit (same interval method).
  - hit kinds: kind of the alert the judge names (finding_index): tier1-test / tier2-test / trace, + coverage-gap (GAP role),
    + build-env (impact). 'unknown' when the judge gives no index.
  - shown alerts per bug PR (complete PRs): mean, median, max.
  - loss stage per miss (only with diag data: the frozen judge on all ideas, as l3_diag_ideas.py): the furthest stage of
    any hit idea (shown > merge > intent > impact > gate > trace-not-shown > proof > budget), else 'no idea'.
  - null control: PRs with null "yes"; flag at >= 2.
  - cost: l3 usd per PR (summary.json) and the % of the weekly limit at $15-17 per 1 %.
    python3 newset_analysis.py --stored    -> check on the stored tune / hold data (must give 8/12 and 7/11)
    python3 newset_analysis.py --newset    -> newset-run/analysis.json (counts and PR numbers only on stdout)"""
import json, math, os, re, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
NR = HERE + 'newset-run/'
USD_PER_PCT = (15.0, 17.0)
NULL_FLAG = 2
STAGE_RANK = ['budget', 'proof', 'trace-not-shown', 'gate', 'impact', 'intent', 'merge', 'shown']


def jload(p, default=None):
    try:
        return json.load(open(p)) if p and os.path.exists(p) else default
    except json.JSONDecodeError:
        return default


# ---------------- exact binomial interval ----------------
def binom_cdf(k, n, p):
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))


def _solve(f, lo=0.0, hi=1.0):
    """Root of a monotone f on [lo, hi] by bisection (f(lo), f(hi) have opposite signs)."""
    flo = f(lo)
    for _ in range(200):
        mid = (lo + hi) / 2
        fm = f(mid)
        if (fm > 0) == (flo > 0):
            lo, flo = mid, fm
        else:
            hi = mid
    return (lo + hi) / 2


def clopper_pearson(k, n, alpha=0.05):
    """Exact two-sided (1 - alpha) interval: lower = p with P(X >= k) = alpha/2, upper = p with P(X <= k) = alpha/2."""
    if n == 0:
        return (0.0, 1.0)
    lo = 0.0 if k == 0 else _solve(lambda p: (1 - binom_cdf(k - 1, n, p)) - alpha / 2)
    hi = 1.0 if k == n else _solve(lambda p: binom_cdf(k, n, p) - alpha / 2)
    return (round(lo, 4), round(hi, 4))


def rate(k, n):
    lo, hi = clopper_pearson(k, n)
    return {'k': k, 'n': n, 'rate': round(k / n, 4) if n else None, 'cp95': [lo, hi]}


# ---------------- kinds and stages ----------------
def hit_kind(a):
    ev = str(a.get('evidence') or '')
    tier = ('trace' if ev.startswith('trace:') else 'tier2-test' if ev.startswith('test (not fully proven)')
            else 'tier1-test' if ev.startswith('test:') else 'other')
    if any(str(r).startswith('GAP') for r in a.get('roles') or []):
        tier += '+coverage-gap'
    if str(a.get('impact') or '').startswith('build-env'):
        tier += '+build-env'
    return tier


def stage_of(state):
    if state is None:
        return 'not in p5'
    s = state.split(' / ')[-1]
    if s.startswith('SHOWN'):
        return 'shown'
    for pre, st in (('MERGED-SHOWN', 'merge'), ('GATE', 'gate'), ('IMPACT-HIDDEN', 'impact'), ('INTENT', 'intent'),
                    ('OPEN-BUDGET', 'budget'), ('TRACED-NOT-SHOWN', 'trace-not-shown')):
        if s.startswith(pre):
            return st
    if re.match(r'(PRE-HARNESS|TESTED-PASS|NOT-REPRODUCED|SETUP|TRACE|NOT-TRACED|INFRA)', s):
        return 'proof'
    return 'other'


def yes_index(rec):
    """finding_index of the first fix the judge rates yes (grade 2), else of the first partial."""
    for g in (2, 1):
        for fx in sorted((rec or {}).get('fixes') or {}):
            v = rec['fixes'][fx]
            if v.get('grade') == g:
                return v.get('finding_index')
    return None


def hit_indices(rec):
    return [v.get('finding_index') for v in ((rec or {}).get('fixes') or {}).values() if v.get('grade') == 2]


# ---------------- analysis ----------------
def complete(out, pr):
    d = out + pr
    return os.path.exists(f'{d}/summary.json') and os.path.exists(f'{d}/alerts.json') and not os.path.exists(f'{d}/FAILED')


def analyze(prs, out, judge_f, status=None, null_f=None, diag_f=None, diag_out=None, found_check=None):
    """prs: bug PRs of the set (after removal). status: {pr: 'infra-final'} for PRs that failed all attempts."""
    status = status or {}
    per = (jload(judge_f) or {}).get('per') or {}
    done = [p for p in prs if complete(out, p)]
    infra = [p for p in prs if p not in done and status.get(p) == 'infra-final']
    not_run = [p for p in prs if p not in done and p not in infra]
    unjudged = [p for p in done if p not in per]
    den = len(done) + len(infra)
    hits = [p for p in done if (per.get(p) or {}).get('grade') == 2]
    partial = [p for p in done if (per.get(p) or {}).get('grade') == 1]
    kinds, n_shown, usd = {}, {}, {}
    for p in done:
        al = jload(f'{out}{p}/alerts.json', []) or []
        n_shown[p] = len(al)
        usd[p] = (jload(f'{out}{p}/summary.json') or {}).get('usd') or 0
        if p in hits:
            ix = yes_index(per[p])
            kinds[p] = hit_kind(al[ix]) if isinstance(ix, int) and 0 <= ix < len(al) else 'unknown'
    kind_counts = {}
    for k in kinds.values():
        kind_counts[k] = kind_counts.get(k, 0) + 1
    res = {'n_set': len(prs), 'complete': len(done), 'infra_final': infra, 'not_run': not_run, 'unjudged': unjudged,
           'denominator': den, 'hits': rate(len(hits), den), 'partial': len(partial),
           'hits_partial_as_hit': rate(len(hits) + len(partial), den), 'hit_prs': sorted(hits, key=int),
           'partial_prs': sorted(partial, key=int), 'hit_kinds': kind_counts, 'hit_kind_per_pr': kinds,
           'shown_alerts_per_bug_pr': {'mean': round(statistics.mean(n_shown.values()), 2) if n_shown else None,
                                       'median': statistics.median(n_shown.values()) if n_shown else None,
                                       'max': max(n_shown.values()) if n_shown else None,
                                       'zero': sum(v == 0 for v in n_shown.values())},
           'usd_per_pr': {'mean': round(statistics.mean(usd.values()), 2) if usd else None,
                          'median': round(statistics.median(usd.values()), 2) if usd else None,
                          'max': round(max(usd.values()), 2) if usd else None, 'total': round(sum(usd.values()), 2)},
           'pct_weekly_limit': [round(sum(usd.values()) / USD_PER_PCT[1], 1), round(sum(usd.values()) / USD_PER_PCT[0], 1)]}
    if found_check is not None:
        res['matches_stored_report'] = sorted(found_check, key=int) == res['hit_prs']
    if null_f:
        nper = (jload(null_f) or {}).get('per')
        if nper is not None:
            ny = sorted((p for p, v in nper.items() if v.get('grade') == 2), key=int)
            res['null'] = {'judged_prs': len(nper), 'yes': len(ny), 'yes_prs': ny, 'flag': len(ny) >= NULL_FLAG,
                           'partial': sum(v.get('grade') == 1 for v in nper.values())}
        else:
            res['null'] = 'no null data'
    if diag_f:
        dper = (jload(diag_f) or {}).get('per')
        loss = {}
        for p in done:
            if p in hits:
                continue
            if dper is None or p not in dper:
                loss[p] = 'no diag data'
                continue
            dal = jload(f'{diag_out}{p}/alerts.json', []) or []
            states = (jload(f'{out}{p}/p5.json') or {}).get('states') or {}
            stages = []
            for ix in hit_indices(dper[p]):
                if isinstance(ix, int) and 0 <= ix < len(dal):
                    stages.append(stage_of(states.get(dal[ix].get('iid'))))
            known = [s for s in stages if s in STAGE_RANK]
            loss[p] = max(known, key=STAGE_RANK.index) if known else (stages[0] if stages else 'no idea')
        tab = {}
        for v in loss.values():
            tab[v] = tab.get(v, 0) + 1
        res['loss_stage'] = {'table': tab, 'per_pr': loss}
    return res


def stored():
    """$0 check on the stored tune / hold data: the frozen report says 8/12 (tune) and 7/11 (hold)."""
    draw = jload(HERE + 'l3-draw.json')
    out = {}
    for t, want in (('tune', (8, 12)), ('hold', (7, 11))):
        rep = jload(HERE + f'l3-judge/{t}/report.json') or {}
        r = analyze(draw[t]['bugs'], HERE + f'out-l3-{t}/', HERE + f'step5-judge/l3-l3{t}.json',
                    null_f=HERE + f'step5-judge/l3-l3{t}-null.json', diag_f=HERE + f'step5-judge/l3-l3{t}diag.json',
                    diag_out=HERE + f'out-l3-{t}diag/', found_check=(rep.get('l3') or {}).get('found_prs'))
        got = (r['hits']['k'], r['hits']['n'])
        r['check'] = {'want': list(want), 'got': list(got), 'ok': got == want and r.get('matches_stored_report') is True}
        out[t] = r
        print(t, json.dumps({k: r[k] for k in ('check', 'hits', 'partial', 'hits_partial_as_hit', 'hit_kinds',
                                                'shown_alerts_per_bug_pr', 'usd_per_pr', 'null')}))
        print(' loss stage', json.dumps((r.get('loss_stage') or {}).get('table')))
    return out


def newset():
    sys.path.insert(0, HERE)
    import newset_run as N
    s = N.load_set()
    st = N.classify_attempts(N.attempts())
    r = analyze(s['order'], NR + 'out-l3-newset/', NR + 'step5-judge/l3-l3newset.json', status=st,
                null_f=NR + 'step5-judge/l3-l3newset-null.json', diag_f=NR + 'step5-judge/l3-l3newsetdiag.json',
                diag_out=NR + 'out-l3-newsetdiag/', found_check=(jload(NR + 'l3-judge/newset/report.json') or {}).get('l3', {}).get('found_prs'))
    r['removed'] = s['removed']
    r['note'] = 'one run per PR; run-to-run spread unknown. In-sample history (design data): B5 5/11, rounds 3-5, 15/23.'
    with open(NR + 'analysis.json', 'w') as fh:
        json.dump(r, fh, indent=1)
    print(json.dumps({k: r[k] for k in ('n_set', 'complete', 'denominator', 'hits', 'partial', 'hits_partial_as_hit',
                                        'hit_kinds', 'shown_alerts_per_bug_pr', 'usd_per_pr', 'pct_weekly_limit')}, indent=1))
    return r


def main(a):
    if '--stored' in a:
        res = stored()
        ok = all(v['check']['ok'] for v in res.values())
        print('STORED CHECK', 'OK' if ok else 'FAILED')
        return 0 if ok else 1
    if '--newset' in a:
        newset()
        return 0
    print(__doc__)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
