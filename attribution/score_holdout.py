"""Score the one-time holdout (33 developer-named pairs, fixes 2026-01-01..05-11) against the pre-registered gate
(FREEZE-attr / ROUND-v3): precision >= 0.85, coverage >= 0.40, R-2W better than strict SZZ and the v1 judge on the same fixes.
    python3 score_holdout.py"""
import json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import judge_v2, cascade_v3
from harness import SZZ

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
T = judge_v2.dev_sets('holdout')


def wilson(k, n, z=1.96):
    if n == 0:
        return (0, 0)
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def report(label, preds):
    r = w = 0
    for f in T:
        o = preds.get(f)
        if o:
            r += o in T[f]['truth']; w += o not in T[f]['truth']
    n = len(T); ans = r + w
    prec = r / ans if ans else 0; cov = ans / n
    lo, hi = wilson(r, ans)
    print(f"{label:34s} right {r:2d} wrong {w:2d} none {n - ans:2d} | precision {prec:.2f} (95% CI {lo:.2f}-{hi:.2f}) | coverage {cov:.2f} | R-2W {r - 2 * w:+d}")
    return r - 2 * w, prec, cov


v3 = {f: o for f, (o, _) in cascade_v3.final('holdout', 'full').items()}
szz = {f: (SZZ[f]['strict'][0] if f in SZZ and len(SZZ[f]['strict']) == 1 else None) for f in T}
v1 = {json.loads(l)['fix']: json.loads(l)['origin'] for l in open(HERE + 'results-v1-holdout.jsonl')} if os.path.exists(HERE + 'results-v1-holdout.jsonl') else {}
print(f'holdout: {len(T)} fixes')
s3, p3, c3 = report('attribution v3 (frozen)', v3)
ss, _, _ = report('strict SZZ', szz)
s1, _, _ = report('v1 judge', v1)
stages = {}
for f, (o, st) in cascade_v3.final('holdout', 'full').items():
    if o:
        stages.setdefault(st, [0, 0])[0 if o in T[f]['truth'] else 1] += 1
print('v3 answers by stage (right, wrong):', stages)
gate = {'precision >= 0.85': p3 >= 0.85, 'coverage >= 0.40': c3 >= 0.40, 'R-2W > strict SZZ': s3 > ss, 'R-2W > v1 judge': s3 > s1}
print('GATE:', gate, '->', 'PASS' if all(gate.values()) else 'FAIL')
