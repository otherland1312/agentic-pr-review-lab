"""Pre-check of the v4 verifier (DESIGN-V4.md section 8a) on dev + holdout, BEFORE any fresh-set run.
Items: judge majorities with no 'high' run in the stored v3 dev/holdout rows (read-only), with developer-named labels.
Writes only results-v4-verify{1,2}-precheck-<set>.jsonl. Guards as newset_v4_attr.py (cap, quota, chunks).
    python3 precheck_v4.py --dry          $0: item counts, label split, cost estimate
    python3 precheck_v4.py --run          PAID (subscription CLI only)
    python3 precheck_v4.py --score        $0: run-1-alone and 2-run results against the labels"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H
import rules
import cascade_v4 as C4
import verify_v4 as V

SETS = ('dev', 'holdout')
USD = {1: 0.06, 2: 0.30}        # per call, estimate (sonnet run 1, opus run 2)


def items(name):
    R = {k: C4._load(f'results-v3-{name}-run{k}.jsonl') for k in (1, 2, 3)}
    out = []
    for f in sorted(R[1]):
        runs = [R[k][f] for k in (1, 2, 3) if f in R[k]]
        if rules.RULES['majority_one_high'](runs):
            continue
        o = C4.majority_any(runs)
        if o:
            out.append((f, o, o in set(R[1][f].get('truth') or [])))
    return out


def fn(name, k):
    return f'results-v4-verify{k}-precheck-{name}.jsonl'


def run():
    import newset_v4_attr as N
    if any(k.startswith('ANTHROPIC') for k in os.environ):
        sys.exit('ANTHROPIC_* env var set: subscription only, stop')
    N.NAME = 'precheck'                        # spend() sums results-v4-*precheck* files
    for name in SETS:
        it = [(f, p) for f, p, _ in items(name)]
        call = lambda x, k: V.verify(x[0], *H.fix_commit(x[0]), x[1], 'judge', run=k)
        N.chunked(fn(name, 1), it, lambda x: call(x, 1), key=lambda x: x[0])
        V1 = C4._load(fn(name, 1))
        again = [(f, p) for f, p in it if V.accepted(V1.get(f))]
        N.chunked(fn(name, 2), again, lambda x: call(x, 2), key=lambda x: x[0])


def score():
    for name in SETS:
        V1, V2 = C4._load(fn(name, 1)), C4._load(fn(name, 2))
        c = {'run1': [0, 0], '2run': [0, 0], 'n_right': 0, 'n_wrong': 0}
        for f, p, ok in items(name):
            c['n_right' if ok else 'n_wrong'] += 1
            a1 = V.accepted(V1.get(f))
            a2 = a1 and V.accepted(V2.get(f))
            c['run1'][0 if ok else 1] += a1
            c['2run'][0 if ok else 1] += a2
        for m in ('run1', '2run'):
            r, w = c[m]
            print(f"{name} {m}: accepts {r} of {c['n_right']} right, {w} of {c['n_wrong']} wrong; precision {r / max(1, r + w):.2f}")


if __name__ == '__main__':
    if '--dry' in sys.argv:
        tot = 0
        for name in SETS:
            it = items(name)
            r = sum(ok for *_, ok in it)
            cost = len(it) * USD[1] + 0.5 * len(it) * USD[2]
            tot += cost
            print(f'{name}: {len(it)} items ({r} right, {len(it) - r} wrong by developer labels); est. ${cost:.1f}')
        print(f'total est. ${tot:.1f} (run 2 on an assumed 50% of items)')
    elif '--run' in sys.argv:
        run()
    elif '--score' in sys.argv:
        score()
    else:
        print(__doc__)
