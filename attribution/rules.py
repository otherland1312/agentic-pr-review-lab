"""Operating rules for turning 3 judge runs into one answer (ADJUDICATION-DESIGN fix 2: write the rule down exactly,
log every variant). Each rule maps the three run rows of a fix to an origin PR or None.
    python3 rules.py <set> [prefix]     scores all variants on window86 / older-dev (strict R-2W)"""
import collections, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def _agree(rows):
    c = collections.Counter(r.get('origin') for r in rows if r.get('origin'))
    if not c:
        return None, []
    o, m = c.most_common(1)[0]
    if m < 2 or list(c.values()).count(m) > 1:       # need a strict majority (>= 2 of 3); a 1-1-1 split has none
        return None, []
    return o, [r for r in rows if r.get('origin') == o]

RULES = {
    # the frozen operating rule: >= 2 of 3 runs name the same origin AND every one of those runs says "high"
    'high_majority': lambda rows: (lambda o, a: o if o and all(r.get('confidence') == 'high' for r in a) else None)(*_agree(rows)),
    # >= 2 runs that said "high" name the same origin (a third, non-high run may disagree or agree) — review-2 / ADJUDICATION-DESIGN reading
    'two_high_votes': lambda rows: (lambda c: (c.most_common(1)[0][0] if c and c.most_common(1)[0][1] >= 2 else None))(
        collections.Counter(r.get('origin') for r in rows if r.get('origin') and r.get('confidence') == 'high')),
    'majority_one_high': lambda rows: (lambda o, a: o if o and any(r.get('confidence') == 'high' for r in a) else None)(*_agree(rows)),
    'unanimous_high': lambda rows: (lambda o, a: o if o and len(a) == 3 and all(r.get('confidence') == 'high' for r in a) else None)(*_agree(rows)),
    'majority_any': lambda rows: _agree(rows)[0],
}

if __name__ == '__main__':
    import judge_v2 as J
    from harness import load_truth
    prefix = sys.argv[2] if len(sys.argv) > 2 else 'results-v2-dev'
    R = {k: {json.loads(l)['fix']: json.loads(l) for l in open(f'{prefix}-run{k}.jsonl')} for k in (1, 2, 3)}
    W = set(load_truth('window86'))
    T = J.dev_sets('dev')
    for grp, fixes in (('window86', sorted(W)), ('older-dev', sorted(set(T) - W))):
        for name, rule in RULES.items():
            r = w = 0
            for f in fixes:
                o = rule([R[k][f] for k in (1, 2, 3) if f in R[k]])
                if o:
                    r += o in T[f]['truth']; w += o not in T[f]['truth']
            print(f"{grp:10s} {name:18s} right {r:3d} wrong {w:3d} none {len(fixes)-r-w:3d} | R-2W {r-2*w:+4d} | precision {r/max(1,r+w):.2f}")
