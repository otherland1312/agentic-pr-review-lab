"""score.py: newset2 attribution numbers (PLAN.md section 4 + amendment A1, points 2-4 and 7). $0.
Written 2026-10-25 before the label-check outputs were read.
Inputs: label-check/LABEL-{C2,D2}-b*.md, label-check/LABEL-ADJ.md (optional), label-check/decoys.json, attribution.jsonl,
SET.json, fixbodies.json (fix PR bodies, gh read-only), attr-judge cascade_v3.final.
    python3 score.py adj-items   -> items for the adjudicator (C2 != D2, or both WRONG)
    python3 score.py report      -> label-check/SCORE.json and ../newset2-run/REMOVED.json"""
import glob, json, math, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
LC = HERE + 'label-check/'
sys.path.insert(0, HERE + '../attr-judge/')


def wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def fisher_two_sided(a, b, c, d):
    from math import comb
    n1, n2, k = a + b, c + d, a + c
    pr = lambda x: comb(n1, x) * comb(n2, k - x) / comb(n1 + n2, k)
    p0 = pr(a)
    return round(sum(pr(x) for x in range(max(0, k - n2), min(k, n1) + 1) if pr(x) <= p0 + 1e-12), 4)


def verdicts(pat):
    out = {}
    for f in sorted(glob.glob(LC + pat)):
        t = open(f).read()
        m = re.findall(r'```(?:json)?\s*(\[.*?\])\s*```', t, re.S)
        for x in json.loads(m[-1]):
            out[(str(x['bug_pr']), str(x['fix_pr']))] = x['verdict'].strip().upper()
    return out


C2, D2 = verdicts('LABEL-C2-b*.md'), verdicts('LABEL-D2-b*.md')
ADJ = verdicts('LABEL-ADJ.md') if os.path.exists(LC + 'LABEL-ADJ.md') else {}
DEC = json.load(open(LC + 'decoys.json'))
ITEMS = [(d['bug_pr'], d['fix_pr']) for d in DEC['pairs'] + DEC['decoys']]


def final(k):
    vs = [v for v in (C2.get(k), D2.get(k), ADJ.get(k)) if v]
    if sum(v == 'WRONG' for v in vs) * 2 > len(vs):
        return 'WRONG'
    if sum(v == 'OK' for v in vs) * 2 > len(vs):
        return 'OK'
    return 'UNSURE'


def adj_items():
    a = [k for k in ITEMS if C2.get(k) != D2.get(k) or (C2.get(k) == 'WRONG' and D2.get(k) == 'WRONG')]
    missing = [k for k in ITEMS if k not in C2 or k not in D2]
    print(json.dumps({'adj': [f'{b}/{f}' for b, f in sorted(a)], 'missing': missing}))


NAMED = re.compile(r'(regression\s+(from|in|of|caused by|introduced\s+(in|by))|introduced\s+(in|by)|caused\s+by|broken?\s+(in|by))'
                   r'\s+(https://github\.com/n8n-io/n8n/pull/|#)(\d+)', re.I)


def report():
    import cascade_v3 as C
    att = {str(r['fix_pr']): r for r in map(json.loads, open(HERE + 'attribution.jsonl'))}
    S = json.load(open(HERE + 'SET.json'))
    inset = {(b['bug_pr'], f) for b in S['bugs'] for f in b['fix_prs']}
    V = {k: final(k) for k in ITEMS}
    out = {'date': '2026-10-25', 'labels_checked': len(DEC['pairs']), 'adjudicated': len(ADJ)}
    # decoys
    dv = [V[(d['bug_pr'], d['fix_pr'])] for d in DEC['decoys']]
    out['decoys'] = {'n': len(dv), 'OK': dv.count('OK'), 'WRONG': dv.count('WRONG'), 'UNSURE': dv.count('UNSURE'),
                     'lenient_flag': dv.count('OK') >= 4}
    # variants
    for var in ('no_rule', 'full'):
        F = {f: (str(o) if o else None, st) for f, (o, st) in C.final('newset2', var).items()}
        ans = {f: v for f, v in F.items() if v[0]}
        chk = {f: v for f, v in ans.items() if (v[0], f) in inset}
        row = {'answered': len(ans), 'coverage': f'{len(ans)}/{len(F)}', 'not_checked_outside_set': len(ans) - len(chk)}
        by = {}
        for f, (o, st) in chk.items():
            v = V[(o, f)]
            for key in ('all', 'judge_path' if st in ('judge', 'hunt') else st):
                b = by.setdefault(key, {'OK': 0, 'WRONG': 0, 'UNSURE': 0})
                b[v] += 1
        for key, b in by.items():
            n = sum(b.values())
            b['precision'] = round(b['OK'] / (b['OK'] + b['WRONG']), 3) if b['OK'] + b['WRONG'] else None
            b['ci95_wilson'] = wilson(b['OK'], b['OK'] + b['WRONG'])
            b['lower_bound_unsure_wrong'] = round(b['OK'] / n, 3) if n else None
        row['by_stage'] = by
        out[var] = row
    # pooled judge path with newset (36 of 40)
    jp = out['no_rule']['by_stage'].get('judge_path', {'OK': 0, 'WRONG': 0})
    a, b = jp['OK'], jp['WRONG']
    out['judge_path_pooled'] = {'newset': '36/40', 'newset2': f'{a}/{a + b}', 'pooled': f'{36 + a}/{40 + a + b}',
                                'ci95_wilson': wilson(36 + a, 40 + a + b), 'fisher_p': fisher_two_sided(36, 4, a, b),
                                'report_separately': fisher_two_sided(36, 4, a, b) < 0.05}
    # model-free check: fix body names a culprit
    bodies = json.load(open(HERE + 'fixbodies.json'))
    F = {f: (str(o) if o else None) for f, (o, st) in C.final('newset2', 'no_rule').items()}
    named = {}
    for f in F:
        t = ((bodies.get(f) or {}).get('body') or '') + ' ' + ((bodies.get(f) or {}).get('title') or '')
        ns = {m[-1] for m in NAMED.findall(t)}
        if ns:
            named[f] = sorted(ns)
    ansd = [f for f in named if F[f]]
    out['model_free'] = {'fixes_body_names_culprit': len(named), 'answered': len(ansd),
                         'agrees': sum(1 for f in ansd if F[f] in named[f]),
                         'items': {f: {'named': named[f], 'answer': F[f]} for f in sorted(named)}}
    shared = {}
    for b, f in inset:
        shared.setdefault(b, 0); shared[b] += 1
    out['labels_sharing_a_bug_pr'] = sum(v for v in shared.values() if v > 1)
    json.dump(out, open(LC + 'SCORE.json', 'w'), indent=1)
    # removal list for l3 (same rule as newset: strict majority WRONG); a bug PR stays if one of its fixes is kept
    rm_pairs = sorted(f'{b}/{f}' for (b, f) in inset if V[(b, f)] == 'WRONG')
    keep_bugs = {b for (b, f) in inset if V[(b, f)] != 'WRONG'}
    rm_bugs = sorted({b for (b, f) in inset} - keep_bugs)
    os.makedirs(HERE + '../mas-exec/newset2-run/', exist_ok=True)
    json.dump({'rule': 'strict majority WRONG of code-based verdicts (C2, D2, ADJ where present); bug PR removed when all its labels are removed',
               'status': 'final, owner OK pending', 'removed_pairs': rm_pairs, 'removed': rm_bugs},
              open(HERE + '../mas-exec/newset2-run/REMOVED.json', 'w'), indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != 'model_free'} | {'model_free': {k: v for k, v in out['model_free'].items() if k != 'items'}}, indent=1))
    print('removed bug PRs:', rm_bugs)


if __name__ == '__main__':
    {'adj-items': adj_items, 'report': report}.get(sys.argv[1] if len(sys.argv) > 1 else '', lambda: print(__doc__))()
