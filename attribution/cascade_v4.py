"""Cascade v4 (DESIGN-V4.md). v3 files stay unchanged. v4 WRITES only results-v4-* files. With reuse=True it also
READS (read-only) the v3 result files of the same set name, to reuse judge, agent and hunt rows that v4 would compute
the same way; a v4 row for a fix wins over a v3 row.
  judge   write results-v4-judge-<set>-run{1,2,3}.jsonl   reuse results-v3-<set>-run{1,2,3}.jsonl
  agent   write results-v4-agent-<set>.jsonl               reuse results-p3-<set>-judge-none-run1.jsonl
  hunt    write results-v4-hunt-<set>.jsonl                reuse results-p3-<set>-hunt-run1.jsonl
  gate    write results-v4-gate-<set>.jsonl
  verify  write results-v4-verify{1,2}-{judge,agent}-<set>.jsonl
Order per fix:
  0. gate: a clear non-fix leaves the denominator                           -> ('not_a_fix', 'gate')
  1. judge: majority with >= 1 'high' run (v3 rule), then the v3 trigger hunt -> ('judge' | 'hunt')
  2. proposals: the judge's majority pick (no 'high'), and the agent's pick when it differs
  3. verify: a proposal is accepted when verifier run 1 accepts and (mode '2run') run 2 also accepts.
     Run 2 is NOT independent of run 1 (same facts, same question); it is a second check with another model and order.
     Exactly one accepted proposal -> ('verified'); two different accepted picks -> abstain 'conflict'.
  4. else abstain with a reason.
Each result is (origin | None | 'not_a_fix', stage, reason).
    python3 cascade_v4.py <set>      routing counts on stored rows ($0)"""
import collections, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules
import verify_v4 as V
import gate_v4 as G

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
SRCS = ('judge', 'agent')


def write_name(kind, name, k=None, src=None):
    if kind == 'judge':
        return f'results-v4-judge-{name}-run{k}.jsonl'
    if kind == 'verify':
        return f'results-v4-verify{k}-{src}-{name}.jsonl'
    return f'results-v4-{kind}-{name}.jsonl'


def reuse_name(kind, name, k=None):
    return {'judge': f'results-v3-{name}-run{k}.jsonl', 'agent': f'results-p3-{name}-judge-none-run1.jsonl',
            'hunt': f'results-p3-{name}-hunt-run1.jsonl'}.get(kind)


def _load(fn):
    p = HERE + fn
    if not fn or not os.path.exists(p):
        return {}
    out = {}
    for l in open(p):
        try:
            r = json.loads(l)
        except Exception:
            continue
        out[r['fix']] = r          # a later row (a retry) wins
    return out


def load(kind, name, reuse=False, k=None, src=None):
    rows = dict(_load(reuse_name(kind, name, k))) if reuse and kind in ('judge', 'agent', 'hunt') else {}
    rows.update(_load(write_name(kind, name, k, src)))
    return rows


def majority_any(runs):
    return rules._agree(runs)[0]


def writer_only(runs, o):
    agreeing = [r for r in runs if o and r.get('origin') == o]
    return bool(o) and not any(r.get('trigger') == o for r in agreeing)


def proposals(runs, agent):
    """[(pick, source)]: the judge's majority pick without 'high' first, then the agent's pick if it differs"""
    out = []
    jp = majority_any(runs)
    if jp:
        out.append((jp, 'judge'))
    ap = (agent or {}).get('origin')
    if ap and ap != jp:
        out.append((ap, 'agent'))
    return out


def status(v1, v2, mode='2run'):
    """one proposal's state from its verifier rows"""
    if v1 is None:
        return 'pending'
    if v1.get('note') == 'not_ancestor':
        return 'not_ancestor'
    if v1.get('note'):
        return 'error'
    if not V.accepted(v1):
        return 'rejected'
    if mode == 'run1':
        return 'ok'
    if v2 is None:
        return 'pending'
    if v2.get('note'):
        return 'error'
    return 'ok' if V.accepted(v2) else 'rejected'


def decide(runs, agent, hunt, gate, ver, mode='2run', skip=None):
    """pure function on one fix's rows (unit-tested in test_v4.py).
    ver: {(src, run): row}; skip: {pick: reason} for picks that get no verifier call ('older_origin', 'not_ancestor')."""
    if G.not_a_fix(gate):
        return 'not_a_fix', 'gate', (gate or {}).get('kind')
    o = rules.RULES['majority_one_high'](runs)
    if o:
        if hunt and hunt.get('trigger') and hunt['trigger'] != o:
            return hunt['trigger'], 'hunt', None
        return o, 'judge', None
    P = proposals(runs, agent)
    if not P:
        return None, 'abstain', 'no_proposal' if runs else 'no_judge_rows'
    st = {}
    for pick, src in P:
        if skip and pick in skip:
            st[(pick, src)] = skip[pick]
        else:
            r1, r2 = ver.get((src, 1)), ver.get((src, 2))
            r1 = r1 if r1 and r1.get('pick') == pick else None
            r2 = r2 if r2 and r2.get('pick') == pick else None
            st[(pick, src)] = status(r1, r2, mode)
    ok = sorted({p for (p, _), s in st.items() if s == 'ok'})
    if len(ok) == 1:
        return ok[0], 'verified', '+'.join(s for (p, s) in st if p == ok[0])
    if len(ok) > 1:
        return None, 'abstain', 'conflict'
    if any(s == 'pending' for s in st.values()):
        return None, 'pending', None
    vals = set(st.values())
    for reason in ('error', 'rejected', 'older_origin', 'not_ancestor'):
        if reason in vals:
            return None, ('older_origin' if vals == {'older_origin'} else 'abstain'), reason
    return None, 'abstain', 'rejected'


def rows_for(name, reuse):
    R = {k: load('judge', name, reuse, k) for k in (1, 2, 3)}
    AG, HU, GA = load('agent', name, reuse), load('hunt', name, reuse), load('gate', name)
    VE = {(s, k): load('verify', name, k=k, src=s) for s in SRCS for k in (1, 2)}
    return R, AG, HU, GA, VE


def final(name, fixes, reuse=False, mode='2run', skip_fn=None):
    """-> {fix: (origin, stage, reason)}. skip_fn(fix, pick) -> reason or None (window / ancestry check by the driver)."""
    R, AG, HU, GA, VE = rows_for(name, reuse)
    out = {}
    for f in fixes:
        runs = [R[k][f] for k in (1, 2, 3) if f in R[k]]
        P = proposals(runs, AG.get(f))
        skip = {p: skip_fn(f, p) for p, _ in P if skip_fn and skip_fn(f, p)} if skip_fn else None
        ver = {key: rows[f] for key, rows in VE.items() if f in rows}
        out[f] = decide(runs, AG.get(f), HU.get(f), GA.get(f), ver, mode, skip)
    return out


def verify_targets(name, fixes, reuse=False, skip_fn=None):
    """[(fix, pick, src)] that need verifier run 1 (gate kept, judge without 'high' majority, pick not skipped)"""
    R, AG, HU, GA, VE = rows_for(name, reuse)
    T = []
    for f in fixes:
        runs = [R[k][f] for k in (1, 2, 3) if f in R[k]]
        if not runs or G.not_a_fix(GA.get(f)) or rules.RULES['majority_one_high'](runs):
            continue
        for pick, src in proposals(runs, AG.get(f)):
            if not (skip_fn and skip_fn(f, pick)):
                T.append((f, pick, src))
    return T


if __name__ == '__main__':
    name = sys.argv[1]
    R = load('judge', name, True, 1)
    res = final(name, sorted(R), reuse=True)
    print(name, dict(collections.Counter(s for _, s, _ in res.values())))
