"""Step-5 scorer and readout (IMPROVE-DECISION section 4, O1, O6, O9, P9; PLAN-DELTA-DECISION section 7). New file 2026-10-15.
$0, no model call. Reads only: step5-set.json, out-step5-<arm>/<pr>/{summary,unique,verdicts,candidates,findings}.json and
agents/*.json (cost, turns, subtype), FAILED/INFRA markers, step5-judge/*.json (judge_step5.py), step5-fa/{map.json,
out/<pr>/verify-<id>.json}, attr-judge/checkattr-report.json (label counts) and, ONLY with --after-f3 and F3 frozen,
attr-judge/step1/final.jsonl (step-1 categories; the step-5 author never reads it before F3). preexisting.json is never opened.
    python3 score_step5.py readout [--after-f3]   -> review/step5-readout.json + readout lines (without --after-f3: (a) and (b) only)
    python3 score_step5.py selftest               -> rule checks on synthetic data ($0)
Rules (pre-registered in review/STEP5-PREREG.md; constants in THRESHOLDS):
- Hit = frozen judge "yes" on >= 1 counted fix of the PR, top 3 alerts, alert level. "partial" in a second line; if the keep
  outcome changes when "partial" counts, the first line says DEFINITION-SENSITIVE (owner decides).
- Denominators in every report: (a) hits / 37 non-slice labels (PRs not in step 5 or not run = miss; lower bound);
  (b) hits / 23 PRs that v3 traced to a fix (automatic); (c) hits / step-1 "exists" (a hit counts for (c) only on a fix whose step-1 item category is in
  EXISTS); code class and stated-goal the same way. Never (c) alone. Counts of the unresolved and other-origin labels.
- Wilson 95 % per arm and denominator. Paired difference: Newcombe (1998) method 10 interval on PRs done in both arms.
- Keep rule l2a over l1 (paired, same PRs): d_exists >= +2 AND d_code >= 0 AND unreproduced flagged clean PRs l2a <= l1 + 1
  (of 10) AND cost (mapper subtracted in both arms) <= 1.15 x l1 AND health <= l1 + 1. Exists n < 12 -> descriptive only.
  Gain only outside the code class -> "M1 effect only". Paired interval includes 0 -> application text "no measured improvement".
- Unreproduced flagged clean PR (DD G-FA-d rule): l1: >= 1 top-3 alert; l2a: >= 1 top-3 alert that is shared with l1, not
  verified (cap) or not reproduced by the frozen FA verifier. Strict counts (>= 1 alert) for all three arms.
- Baseline: descriptive (l1 vs baseline, l2a vs baseline on (b)); it never enters the keep rule."""
import hashlib, json, math, os, re, statistics, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_sets as ES   # noqa: E402
MAS = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/v3/mas-exec/'
ROOT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/v3/'
REV = ROOT + 'reviewer-eval/'
if REV not in sys.path:
    sys.path.insert(0, REV)
ARMS = ('l1', 'l2a', 'baseline')
N_A = 37
EXISTS, CODE_CLASS, STATED = ('changed-code', 'seam', 'stated-goal'), ('changed-code', 'seam'), ('stated-goal',)   # = step1_prompts
THRESHOLDS = {'top': 3, 'hit': 'judge yes (partial: second line + definition-sensitive flag)', 'd_exists_min': 2, 'd_code_min': 0,
              'fa_pr_margin': 1, 'n_clean': 10, 'cost_x': 1.15, 'cost_basis': 'mean usd per paired PR, mapper subtracted in both arms',
              'health_margin': 1, 'health_basis': 'PRs done in l1 and l2a; quota-caused failed attempts not counted', 'exists_n_min': 12, 'line_near': 10, 'fa_cap_usd': 40.0, 'n_a': N_A, 'n_b': 23,
              'ci': 'Wilson 95 % per arm; Newcombe 1998 method 10 for the paired difference', 'audit_items': 4,
              'audit_shared_pool': 'step-5 keep-rule items max 4, then the items of the external comparison (not included; total 6)',
              'audit_order': 'discordant hits l1-only / l2a-only (sha256 of pr), then l2a-only unreproduced clean alerts (sha256 of item id)'}
LINE_NEAR = THRESHOLDS['line_near']


# ---------------- io ----------------
def jl(p, default=None):
    assert 'preexisting' not in os.path.basename(p), f'never read the pre-existing channel: {p}'
    try:
        return json.load(open(p)) if os.path.exists(p) else default
    except json.JSONDecodeError:
        return default


def jdump(o, p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(o, open(p + '.tmp', 'w'), indent=1)
    os.replace(p + '.tmp', p)


out_of = lambda root, arm: f'{root}out-step5-{arm}/'
h256 = lambda s: hashlib.sha256(str(s).encode()).hexdigest()


def marker_newer(d, name):
    """F1: a FAILED / INFRA marker counts only if it is newer than summary.json (an old marker of a resumed PR does not)."""
    m, s = f'{d}/{name}', f'{d}/summary.json'
    return os.path.exists(m) and (not os.path.exists(s) or os.path.getmtime(m) > os.path.getmtime(s))


def is_done(d):
    return os.path.exists(f'{d}/summary.json') and not marker_newer(d, 'FAILED') and not marker_newer(d, 'INFRA')


# ---------------- statistics ----------------
def wilson(k, n, z=1.96):
    if not n:
        return (0.0, 0.0)
    p = k / n
    dd = 1 + z * z / n
    c = (p + z * z / (2 * n)) / dd
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / dd
    return (round(max(0, c - h), 3), round(min(1, c + h), 3))


def newcombe_paired(a, b, c, d, z=1.96):
    """95 % interval of p_x - p_y for paired binary data (Newcombe 1998, method 10). a = both hit, b = x only, c = y only,
    d = neither. Returns (diff, lo, hi) as proportions of n."""
    n = a + b + c + d
    if not n:
        return (0.0, 0.0, 0.0)
    p1, p2 = (a + b) / n, (a + c) / n
    l1, u1 = wilson(a + b, n, z)
    l2, u2 = wilson(a + c, n, z)
    den = (a + b) * (c + d) * (a + c) * (b + d)
    if den == 0:
        phi = 0.0
    else:
        num = a * d - b * c
        num = max(num - n / 2, 0) if num > 0 else num
        phi = num / math.sqrt(den)
    th = p1 - p2
    dl = math.sqrt(max(0.0, (p1 - l1) ** 2 - 2 * phi * (p1 - l1) * (u2 - p2) + (u2 - p2) ** 2))
    eu = math.sqrt(max(0.0, (u1 - p1) ** 2 - 2 * phi * (u1 - p1) * (p2 - l2) + (p2 - l2) ** 2))
    return (round(th, 3), round(max(-1, th - dl), 3), round(min(1, th + eu), 3))


# ---------------- per-PR data ----------------
def agent_rows(d):
    a = f'{d}/agents'
    for f in sorted(os.listdir(a)) if os.path.isdir(a) else []:
        if '.json' not in f or f.endswith(('.input.json', '.tmp')):
            continue
        yield f.split('.json')[0], '.failed' in f, jl(f'{a}/{f}') or {}


def usd_of(r):
    return ((r.get('usage') or {}).get('usd') or 0) or 0


def cost(root, arm, pr):
    d = out_of(root, arm) + pr
    if arm == 'baseline':
        fs = [f for f in os.listdir(d) if f.startswith('agent.json')] if os.path.isdir(d) else []
        u = sum(usd_of(jl(f'{d}/{f}') or {}) for f in fs)
        return {'usd': round(u, 4), 'mapper': 0.0, 'skel': round(u, 4)}
    tot = mp = 0.0
    for role, _, r in agent_rows(d):
        tot += usd_of(r)
        mp += usd_of(r) if role == 'mapper' else 0
    return {'usd': round(tot, 4), 'mapper': round(mp, 4), 'skel': round(tot - mp, 4)}


def health(root, arm, pr):
    d = out_of(root, arm) + pr
    s = jl(f'{d}/summary.json') or {}
    if arm == 'baseline':
        fs = os.listdir(d) if os.path.isdir(d) else []
        h = {'parse_fail': int(s.get('parse_ok') is False), 'agent_errors': int(bool(s.get('is_error'))),
             'infra': sum(1 for f in fs if '.failed' in f and not (jl(f'{d}/{f}') or {}).get('quota')) + marker_newer(d, 'FAILED'),
             'audit': int(bool(s.get('audit'))),
             'error_max_turns': int(s.get('subtype') == 'error_max_turns')}
    else:
        rows = list(agent_rows(d))
        h = {'parse_fail': len(s.get('parse_fail') or []), 'agent_errors': len(s.get('agent_errors') or []),
             'infra': sum(1 for _, f, r in rows if f and not r.get('quota')) + marker_newer(d, 'FAILED') + marker_newer(d, 'INFRA'),
             'audit': int(bool(s.get('audit'))),
             'error_max_turns': sum(1 for _, f, r in rows if not f and r.get('subtype') == 'error_max_turns')}
    h['total'] = h['parse_fail'] + h['agent_errors'] + h['infra'] + h['audit']
    return h


def alerts(root, arm, pr):
    out = out_of(root, arm)
    if arm == 'baseline':
        from reviewers import single_agent as SAR
        al = SAR.ranked(out, pr)
    else:
        from reviewers import mas_exec as MS
        al = MS.ranked(out, pr)
    return None if al is None else al[:THRESHOLDS['top']]


def norm_file(f):
    return re.sub(r'^/?(repo|base)/', '', str(f or '').strip())


def near(a, b):
    if norm_file(a.get('file')) != norm_file(b.get('file')):
        return False
    try:
        return abs(int(a.get('line')) - int(b.get('line'))) <= LINE_NEAR
    except (TypeError, ValueError):
        return True


def step1_items(root_attr=ROOT + 'attr-judge/'):
    """{(pr, fix): category} from step1/final.jsonl (read only at scoring time, after F3)."""
    p = root_attr + 'step1/final.jsonl'
    if not os.path.exists(p):
        return None
    return {(r['pr'], r['fix']): r['category'] for r in map(json.loads, open(p)) if 'fix' in r and 'pr' in r}


# ---------------- tables ----------------
def bug_rows(root, s, J, cats):
    """One row per bug PR: done per arm, grade per arm (max over fixes), grade per arm on EXISTS / CODE / STATED fixes."""
    rows = []
    for pr in sorted(s['bugs'], key=int):
        fx = s['bugs'][pr]['fixes']
        r = {'pr': pr, 'n_fixes': len(fx)}
        cat = {f: (cats or {}).get((pr, f)) for f in fx} if cats is not None else None
        r['cats'] = cat
        for c, cl in (('exists', EXISTS), ('code', CODE_CLASS), ('stated', STATED)):
            r['in_' + c] = None if cat is None else any(v in cl for v in cat.values())
        for a in ARMS:
            dn = is_done(out_of(root, a) + pr)
            per = ((J.get(a) or {}).get(pr) or {}).get('fixes') or {}
            r[a + '_done'] = dn
            r[a + '_judged'] = dn and pr in (J.get(a) or {})
            g = {f: (per.get(f) or {}).get('grade', 0) for f in fx} if dn else {f: 0 for f in fx}
            r[a] = max(g.values())
            for c, cl in (('exists', EXISTS), ('code', CODE_CLASS), ('stated', STATED)):
                r[f'{a}_{c}'] = None if cat is None else max([g[f] for f in fx if cat[f] in cl] or [0])
        rows.append(r)
    return rows


def hits(rows, arm, key='', partial=False, only=None):
    thr = 1 if partial else 2
    k = arm + (f'_{key}' if key else '')
    rs = [r for r in rows if only is None or r.get(only)]
    return sum(1 for r in rs if (r.get(k) or 0) >= thr), len(rs)


def paired(rows, x, y, key='', partial=False, only=None):
    thr = 1 if partial else 2
    rs = [r for r in rows if r[x + '_done'] and r[y + '_done'] and (only is None or r.get(only))]
    kx, ky = x + (f'_{key}' if key else ''), y + (f'_{key}' if key else '')
    hx = lambda r: (r.get(kx) or 0) >= thr
    hy = lambda r: (r.get(ky) or 0) >= thr
    a = sum(hx(r) and hy(r) for r in rs)
    b = sum(hx(r) and not hy(r) for r in rs)
    c = sum(hy(r) and not hx(r) for r in rs)
    d = len(rs) - a - b - c
    diff, lo, hi = newcombe_paired(a, b, c, d)
    return {'n': len(rs), 'both': a, f'{x}_only': b, f'{y}_only': c, 'neither': d, 'delta_hits': b - c, 'diff': diff, 'ci95': (lo, hi),
            'x_only_prs': [r['pr'] for r in rs if hx(r) and not hy(r)], 'y_only_prs': [r['pr'] for r in rs if hy(r) and not hx(r)]}


def fa_table(root, s):
    clean = [c['pr'] for c in s['clean']]
    fmap = jl(root + 'step5-fa/map.json', {}) or {}
    by = {(v['pr'], v['cand']): k for k, v in fmap.items()}
    res = {'strict': {a: 0 for a in ARMS}, 'unrep': {'l1': 0, 'l2a': 0}, 'done': {a: 0 for a in ARMS}, 'n_both': 0,
           'fa_items': len(fmap), 'fa_verified': 0, 'fa_reproduced': 0, 'fa_missing': 0, 'unrep_items': []}
    for p in clean:
        A = {a: alerts(root, a, p) if is_done(out_of(root, a) + p) else None for a in ARMS}
        for a in ARMS:
            if A[a] is not None:
                res['done'][a] += 1
                res['strict'][a] += bool(A[a])
        if A['l1'] is None or A['l2a'] is None:
            continue
        res['n_both'] += 1
        res['unrep']['l1'] += bool(A['l1'])
        un = False
        for a2 in A['l2a']:
            if any(near(a2, b) for b in A['l1']):
                un = True
                continue
            iid = by.get((p, a2['cand']))
            v = jl(f'{root}step5-fa/out/{p}/verify-{iid}.json') if iid else None
            if not v:
                res['fa_missing'] += 1
                un = True
                if iid:
                    res['unrep_items'].append(iid)
            else:
                res['fa_verified'] += 1
                if ((v.get('replay_merge') or {}).get('reproduced')) is True:
                    res['fa_reproduced'] += 1
                else:
                    un = True
                    res['unrep_items'].append(iid)
        res['unrep']['l2a'] += un
    res['precision_l2a_only_top3'] = (res['fa_reproduced'], res['fa_verified'])
    res['ok'] = None if not res['n_both'] else res['unrep']['l2a'] <= res['unrep']['l1'] + THRESHOLDS['fa_pr_margin']
    return res


def cost_table(root, s):
    ids = s['order']
    out = {}
    for a in ARMS:
        cs = [cost(root, a, p) for p in ids if is_done(out_of(root, a) + p)]
        out[a] = {'n': len(cs), 'usd_total': round(sum(c['usd'] for c in cs), 2),
                  'mean_usd': round(statistics.mean([c['usd'] for c in cs]), 3) if cs else None,
                  'mean_skel_usd': round(statistics.mean([c['skel'] for c in cs]), 3) if cs else None}
    pr_ = [p for p in ids if is_done(out_of(root, 'l1') + p) and is_done(out_of(root, 'l2a') + p)]
    m = {a: statistics.mean([cost(root, a, p)['skel'] for p in pr_]) if pr_ else None for a in ('l1', 'l2a')}
    out['paired'] = {'n': len(pr_), 'mean_skel_usd': m, 'ratio': round(m['l2a'] / m['l1'], 3) if pr_ and m['l1'] else None,
                     'ok': (m['l2a'] <= THRESHOLDS['cost_x'] * m['l1']) if pr_ else None}
    return out


def health_table(root, s):
    h = {a: {} for a in ARMS}
    both = [p for p in s['order'] if is_done(out_of(root, 'l1') + p) and is_done(out_of(root, 'l2a') + p)]   # F7: paired
    for a in ARMS:
        for p in (both if a != 'baseline' else s['order']):
            if os.path.isdir(out_of(root, a) + p):
                for k, v in health(root, a, p).items():
                    h[a][k] = h[a].get(k, 0) + v
    t = {a: h[a].get('total', 0) for a in ARMS}
    return {'per_arm': h, 'n_paired': len(both), 'ok': (t['l2a'] <= t['l1'] + THRESHOLDS['health_margin']) if both else None}


def keep_rule(rows, fa_ok, cost_ok, health_ok, partial=False):
    """IMPROVE-DECISION section 4, step-5 keep rule for l2a over l1. Pure function (selftest)."""
    if rows and rows[0].get('in_exists') is None:
        return {'outcome': 'NO DECISION', 'why': 'step-1 categories not available (needs --after-f3 and step1/final.jsonl)'}
    pe = paired(rows, 'l2a', 'l1', 'exists', partial, only='in_exists')
    pc = paired(rows, 'l2a', 'l1', 'code', partial, only='in_code')
    ps = paired(rows, 'l2a', 'l1', 'stated', partial, only='in_stated')
    res = {'d_exists': pe['delta_hits'], 'd_code': pc['delta_hits'], 'd_stated': ps['delta_hits'], 'n_exists_paired': pe['n'],
           'ci95_exists_diff': pe['ci95'], 'exists': pe, 'code': pc, 'stated': ps, 'guards': {'fa': fa_ok, 'cost': cost_ok, 'health': health_ok}}
    res['m1_only'] = pe['delta_hits'] > 0 and pc['delta_hits'] <= 0
    res['ci_includes_0'] = pe['ci95'][0] <= 0 <= pe['ci95'][1]
    res['application_text'] = 'no measured improvement' if res['ci_includes_0'] else 'measured improvement (paired interval excludes 0)'
    if pe['n'] < THRESHOLDS['exists_n_min']:
        return {**res, 'outcome': 'DESCRIPTIVE ONLY', 'why': f"exists n = {pe['n']} < {THRESHOLDS['exists_n_min']}: no keep decision"}
    conds = {'d_exists >= +2': pe['delta_hits'] >= THRESHOLDS['d_exists_min'], 'd_code >= 0': pc['delta_hits'] >= THRESHOLDS['d_code_min'],
             'FA l2a <= l1 + 1': fa_ok is True, 'cost <= 1.15x': cost_ok is True, 'health <= l1 + 1': health_ok is True}
    fail = [k for k, v in conds.items() if not v]
    out = 'KEEP l2a' if not fail else 'DO NOT KEEP l2a'
    return {**res, 'conditions': conds, 'outcome': out + (' (M1 effect only)' if res['m1_only'] and not fail else ''),
            'why': 'all conditions hold' if not fail else 'fails: ' + ', '.join(fail)}


def null_counts(root):
    res = {}
    for a in ARMS:
        n = jl(f'{root}step5-judge/{a}-alert-null.json') or {}
        per = n.get('per') or {}
        res[a] = {'yes': sum(v.get('grade') == 2 for v in per.values()), 'judged': sum(any(x.get('judged') for x in v['fixes'].values())
                                                                                     for v in per.values())}
    return res


def audit_pool(rows, fa, n=THRESHOLDS['audit_items']):
    """F9: keep-rule audit items (max 4); the shared step-5 pool of 6 is built by the external comparison (not included)."""
    p = paired(rows, 'l2a', 'l1')
    disc = sorted([('bug', x, 'l2a-only') for x in p['x_only_prs']] + [('bug', x, 'l1-only') for x in p['y_only_prs']], key=lambda t: h256(t[1]))
    cl = sorted([('clean-alert', x, 'l2a-only unreproduced') for x in fa['unrep_items']], key=lambda t: h256(t[1]))
    return [list(t) for t in (disc + cl)[:n]]


def preexisting_counts(root):
    from reviewers.mas_exec_detect import last_json
    res = {}
    for a in ('l1', 'l2a'):
        n_items = n_agents = 0
        o = out_of(root, a)
        for i in sorted(os.listdir(o)) if os.path.isdir(o) else []:
            for role, failed, r in agent_rows(o + i):
                if failed or role == 'mapper' or role.startswith('refuter'):
                    continue
                js = last_json(r.get('output'), 'findings') or last_json(r.get('output'), 'ledger')
                k = min(3, len([x for x in (js or {}).get('preexisting') or [] if isinstance(x, dict)]))
                n_items += k
                n_agents += bool(k)
        res[a] = {'items': n_items, 'agents_with_items': n_agents}
    return res


def readout(root=MAS, after_f3=False, write=True, root_attr=ROOT + 'attr-judge/'):
    s = jl(root + 'step5-set.json')
    assert s, 'step5-set.json missing'
    f3 = (jl(root + 'review/STEP5-HASHES.json') or {}).get('status')
    cats = None
    if after_f3:
        assert f3 == 'frozen', 'step-1 verdicts are read only after F3 is frozen'
        cats = step1_items(root_attr)
    J = {a: (jl(f'{root}step5-judge/{a}-alert.json') or {}).get('per') or {} for a in ARMS}
    JA = {a: (jl(f'{root}step5-judge/{a}-cand.json') or {}).get('per') or {} for a in ARMS}   # F13 rename
    rows = bug_rows(root, s, J, cats)
    rows_all = bug_rows(root, s, JA, cats)
    FA, C, H = fa_table(root, s), cost_table(root, s), health_table(root, s)
    y = keep_rule(rows, FA['ok'], C['paired']['ok'], H['ok'])
    yp = keep_rule(rows, FA['ok'], C['paired']['ok'], H['ok'], partial=True)
    sens = y['outcome'] != yp['outcome']
    rep = jl(ROOT + 'attr-judge/checkattr-report.json')['per_pr']
    slice_ = set(ES.slice_prs())   # evaluation sets are not published (SETS_FILE, see eval_sets.py)
    lab = {st: sum(1 for p, v in rep.items() if v['status'] == st and p not in slice_) for st in ('confirmed', 'unresolved', 'other-origin')}
    lab_all = {st: sum(1 for v in rep.values() if v['status'] == st) for st in ('confirmed', 'unresolved', 'other-origin')}
    miss_j = {a: [r['pr'] for r in rows if r[a + '_done'] and not r[a + '_judged']] for a in ARMS}
    L = ['step 5: l1 SKELETON configuration (mapper, GEN-1, GEN-2, GEN-fill, L-contracts, L-logic, refuters top 16; not full l1), '
         'l2a skeleton, single-agent baseline; one run per arm' + ('; DEFINITION-SENSITIVE: the keep outcome changes when "partial" '
                                                                   'counts; owner decides' if sens else '')]
    L.append(f"KEEP RULE (hit = judge yes): {y['outcome']} - {y['why']}" + (f"; application text: {y['application_text']}" if 'application_text' in y else ''))
    L.append(f"Keep rule with yes + partial: {yp['outcome']} - {yp['why']}")
    for a in ARMS:
        ka, _ = hits(rows, a)
        kp, _ = hits(rows, a, partial=True)
        line = f"{a}: (a) {ka}/{N_A} {wilson(ka, N_A)}; (b) {ka}/{len(rows)} {wilson(ka, len(rows))}"
        if cats is not None:
            for key, nm in (('exists', '(c) exists'), ('code', 'code class'), ('stated', 'stated-goal (M1 target)')):
                k, n = hits(rows, a, key, only='in_' + key)
                line += f'; {nm} {k}/{n} {wilson(k, n)}'
        else:
            line += '; (c) not read (needs --after-f3)'
        line += f"; partial-incl. (b) {kp}/{len(rows)}; bug PRs not run {sum(not r[a + '_done'] for r in rows)}"
        L.append(line)
    if cats is not None:
        L.append(f"Paired l2a - l1: exists d {y.get('d_exists'):+d} (n {y.get('n_exists_paired')}, diff CI95 {y.get('ci95_exists_diff')}), "
                 f"code d {y.get('d_code'):+d}, stated-goal d {y.get('d_stated'):+d}; M1 effect only: {y.get('m1_only')}")
    pb = paired(rows, 'l2a', 'l1')
    L.append(f"Paired l2a - l1 on (b): d {pb['delta_hits']:+d} of n {pb['n']} (diff {pb['diff']}, CI95 {pb['ci95']}); discordant "
             f"l2a-only {len(pb['x_only_prs'])}, l1-only {len(pb['y_only_prs'])}")
    for x in ('l1', 'l2a'):
        pq = paired(rows, x, 'baseline')
        L.append(f"Paired {x} - baseline on (b) (descriptive): d {pq['delta_hits']:+d} of n {pq['n']} (CI95 {pq['ci95']})")
    L.append('All candidates, pre-refuter (second line, never decides; not the "all alert-level" line of the external comparison (not included); MAS = every candidate '
             'cluster, baseline = every finding): ' +
             ', '.join(f'{a} {hits(rows_all, a)[0]}/{len(rows_all)}' for a in ARMS))
    L.append(f"False alarms, clean PRs: strict (>= 1 top-3 alert) l1 {FA['strict']['l1']}/{FA['done']['l1']}, l2a {FA['strict']['l2a']}/"
             f"{FA['done']['l2a']}, baseline {FA['strict']['baseline']}/{FA['done']['baseline']}; unreproduced flagged (DD rule) l1 "
             f"{FA['unrep']['l1']}, l2a {FA['unrep']['l2a']} of {FA['n_both']} -> guard {FA['ok']}; FA items {FA['fa_items']}, verified "
             f"{FA['fa_verified']}, reproduced {FA['fa_reproduced']}, not run (cap) {FA['fa_missing']}; precision of l2a-only top-3 "
             f"{FA['precision_l2a_only_top3'][0]}/{FA['precision_l2a_only_top3'][1]}")
    cl = ', '.join('{} n {} mean ${} total ${}'.format(a, C[a]['n'], C[a]['mean_usd'], C[a]['usd_total']) for a in ARMS)
    L.append(f"Cost: {cl}; "
             f"paired skeleton (mapper subtracted) {C['paired']['mean_skel_usd']} ratio {C['paired']['ratio']} -> guard {C['paired']['ok']}")
    L.append(f"Health: {H['per_arm']} -> guard {H['ok']}")
    L.append('error_max_turns per arm: ' + ', '.join(f"{a} {H['per_arm'][a].get('error_max_turns', 0)}" for a in ARMS))
    L.append(f"Null control (judge yes against a fix of another PR): {null_counts(root)}")
    L.append(f"Labels: non-slice {lab} (all 45: {lab_all}); judge record missing for done PRs: {miss_j}")
    L.append(f"Human audit, keep-rule items (max 4; the shared pool of 6 is built by the external comparison, "
             f"not included): {audit_pool(rows, FA)}")
    L.append(f"Pre-existing channel (counts only; never ranked, alerted, judged or counted): {preexisting_counts(root)}")
    res = {'lines': L, 'keep': y, 'keep_partial': yp, 'definition_sensitive': sens, 'rows': rows, 'rows_all': rows_all, 'fa': FA,
           'cost': C, 'health': H, 'labels': lab, 'f3': f3, 'after_f3': after_f3, 'thresholds': THRESHOLDS, 'date': time.strftime('%F %T'),
           'scorer_sha': hashlib.sha256(open(os.path.abspath(__file__), 'rb').read()).hexdigest()[:12]}
    if write:
        jdump(res, root + 'review/step5-readout.json')
    print('\n'.join(L))
    return res


# ---------------- selftest ----------------
def selftest():
    assert wilson(0, 0) == (0.0, 0.0) and wilson(5, 10)[0] < 0.5 < wilson(5, 10)[1]
    d, lo, hi = newcombe_paired(5, 3, 1, 11)
    assert abs(d - 0.1) < 1e-9 and lo < 0.1 < hi and -1 <= lo and hi <= 1
    assert newcombe_paired(0, 0, 0, 20)[1:] [0] <= 0 <= newcombe_paired(0, 0, 0, 20)[2]

    def row(pr, l1, l2a, cat='changed-code'):
        r = {'pr': pr, 'in_exists': cat in EXISTS, 'in_code': cat in CODE_CLASS, 'in_stated': cat in STATED}
        for a, g in (('l1', l1), ('l2a', l2a), ('baseline', 0)):
            r.update({a: g, a + '_done': True, a + '_judged': True, f'{a}_exists': g if cat in EXISTS else 0,
                      f'{a}_code': g if cat in CODE_CLASS else 0, f'{a}_stated': g if cat in STATED else 0})
        return r
    rows = [row(str(i), 0, 0) for i in range(12)]
    rows[0]['l2a'] = rows[0]['l2a_exists'] = rows[0]['l2a_code'] = 2
    rows[1]['l2a'] = rows[1]['l2a_exists'] = rows[1]['l2a_code'] = 2
    k = keep_rule(rows, True, True, True)
    assert k['outcome'] == 'KEEP l2a' and k['d_exists'] == 2 and k['ci_includes_0'] in (True, False), k
    assert keep_rule(rows, False, True, True)['outcome'] == 'DO NOT KEEP l2a'
    assert keep_rule(rows[:11], True, True, True)['outcome'] == 'DESCRIPTIVE ONLY'
    rs = [row(str(i), 0, 0, 'stated-goal' if i < 2 else 'changed-code') for i in range(12)]
    for r in rs[:2]:
        r['l2a'] = r['l2a_exists'] = r['l2a_stated'] = 2
    k2 = keep_rule(rs, True, True, True)
    assert k2['m1_only'] and 'M1 effect only' in k2['outcome'], k2
    rp = [row(str(i), 0, 0) for i in range(12)]
    for r in rp[:2]:
        r['l2a'] = r['l2a_exists'] = r['l2a_code'] = 1
    assert keep_rule(rp, True, True, True)['outcome'] == 'DO NOT KEEP l2a'
    assert keep_rule(rp, True, True, True, partial=True)['outcome'] == 'KEEP l2a'   # definition-sensitive case
    nr = [dict(r, in_exists=None) for r in rows]
    assert keep_rule(nr, True, True, True)['outcome'] == 'NO DECISION'
    import tempfile   # F1: an old FAILED marker of a resumed PR does not hide a newer summary.json; a newer one does
    with tempfile.TemporaryDirectory() as td:
        open(f'{td}/FAILED', 'w').write('x')
        os.utime(f'{td}/FAILED', (1000, 1000))
        open(f'{td}/summary.json', 'w').write('{}')
        assert is_done(td)
        os.utime(f'{td}/FAILED', None)
        os.utime(f'{td}/summary.json', (1000, 1000))
        assert not is_done(td)
    print('score_step5 selftest ok')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['readout']:
        readout(after_f3='--after-f3' in a)
    elif a[:1] == ['selftest']:
        selftest()
    else:
        print(__doc__)
