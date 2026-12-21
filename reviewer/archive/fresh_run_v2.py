"""l3.2 runner: the idea-recall check (gate before a fresh run). New file 2026-10-27. It changes no frozen file.
Plan: DESIGN-L3V2.md section 6 (adjudicated: review/L3V2-ADJ.md "Final check plan").
  Arms on the same PR and the same prepared trees, idea stage only (P0-P2, no prover):
    X (tag icx) = l3.2, K = 1, effort max, C2 on, own GAP      (l3v2.ARM_X)
    C (tag icc) = l3.1 config, one fresh run, effort high, no C2, own GAP   (l3v2.ARM_C)
  Step 0 (tag icv1): the frozen judge on the STORED l3.1 ideas of the set-2 PRs that missed on all alerts. Idea-miss PRs
  (no grade 2) in sha256("20261027-l3v2-ideacheck|<pr>") order; the first SAMPLE_N are the sample, the rest reserve.
  Judge input of an arm = ALL ideas of the arm (p2 ideas + grouped; no top-3 cut), frozen judge_l3 / judge_step5.
  Null: NULL_K = 3 wrong fixes per PR (fixes of other set-2 bug PRs, same package first), on both arms.
  Hard cap: CHECK_CAP for everything (step 0, agents, judge). PR cap = min(PR_CAP, CHECK_CAP - spent - JUDGE_RESERVE).
  A PR starts only if spent + 1.25 x mean PR cost (first PR: EXPECTED_PR) <= CHECK_CAP. Quota guards: l3 W stop 0.78,
  H wait 0.55 (quota_gate before each PR, quota_mid before each agent and each paid judge call). Subscription only.
    python3 fresh_run_v2.py idea-check plan            -> $0: pool, seed order, caps, cost estimate; writes no file
    python3 fresh_run_v2.py idea-check step0 [--go]    -> PAID with --go (about $2): icv1 judge, sample file, freeze
    python3 fresh_run_v2.py idea-check run [--go]      -> PAID with --go: arms X and C per sample PR, judge, null
    python3 fresh_run_v2.py idea-check report          -> $0: ideacheck-v2/report.json (decision rule, $0 items)
    python3 fresh_run_v2.py smoke [--go]               -> PAID with --go (< $1): Sonnet and Opus accept effort max
Reads newset2-run-v1/ (set file, report-v1.json, stored l3.1 p2 ideas). Never reads newset2-run/ (the stopped run)."""
import glob, hashlib, json, os, random, shutil, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
if any(k.startswith('ANTHROPIC_') for k in os.environ):
    raise SystemExit('fresh_run_v2.py: subscription only; unset ANTHROPIC_*')
import newset_run as N   # noqa: E402

V1R = HERE + 'newset2-run-v1/'
N.NS = N.ROOT + 'newset2/'
N.NR = HERE + 'ideacheck-v2/'
N.SET_F = V1R + 'newset-set.json'
N.FREEZE_F = N.NR + 'FREEZE.json'
N.NS_TOTAL_CAP = CHECK_CAP = 88.0
N.NS_W_STOP = 0.78
N.TAGS = ('icv1', 'icx', 'icc')
SEED = '20261027-l3v2-ideacheck'
SAMPLE_N, NULL_K = 6, 3
PR_CAP, EXPECTED_PR, JUDGE_RESERVE, JUDGE_ITEM_USD = 20.0, 14.0, 1.5, 0.10
ARM_NOMINAL = {'icx': 11.4, 'icc': 8.6}   # generators + GAP hard cap per arm at f = 1 (sum = PR_CAP)
SAMPLE_F = N.NR + 'sample.json'
ROWS_F = N.NR + 'rows.json'
OWN = ('fresh_run_v2.py', 'l3v2.py', 'prompts_l3v2.py', 'tests_l3v2.py', 'l3v1.py', 'prompts_l3v1.py', 'DESIGN-L3V2.md')


def load_set():
    """The l3.1 fresh-run set file (built and leak-checked on 2026-10-26). REMOVED.json of newset2-run/ is not read."""
    s = N.jload(N.SET_F)
    assert s and s.get('bugs'), f'{N.SET_F} missing'
    return s


N.load_set = load_set
_install = N.install


def install():
    if not N._INST.get('tag'):
        os.environ['FA_OUT_DIR'] = N.NR + 'l3-judge/icx/fa/out'
        import l3v2   # noqa: F401  (patches l3_run: l3.1 + l3.2)
    I = _install('icx')
    assert getattr(I['L3'], 'VERSION', None) == 'l3.2', 'l3_run is not switched to l3.2'
    import l3v2
    I['V2'] = l3v2
    return I


def set_tag(I, tag):
    """judge_l3 reads these module globals at call time."""
    JL = I['JL']
    assert tag in N.TAGS
    JL.TAG, JL.LEVEL = tag, 'l3' + tag
    JL.OUT, JL.JDIR = N.NR + f'out-l3-{tag}/', N.NR + f'l3-judge/{tag}/'


# ---------------- pool, sample, freeze ----------------
def pool():
    """Set-2 PRs that missed on all alerts (report-v1 PRIMARY), in seed order."""
    s = load_set()
    hits = set((N.jload(V1R + 'report-v1.json') or {}).get('all_alerts_PRIMARY', {}).get('hit_prs') or [])
    assert hits, 'newset2-run-v1/report-v1.json has no hit list'
    return sorted((p for p in s['bugs'] if p not in hits), key=lambda p: hashlib.sha256(f'{SEED}|{p}'.encode()).hexdigest())


def freeze_files():
    fs = {f: HERE + f for f in N.l3_files() + list(N.FROZEN_EXTRA) + list(OWN) if os.path.exists(HERE + f)}
    fs['newset2-run-v1/newset-set.json'] = N.SET_F
    fs['newset2-run-v1/report-v1.json'] = V1R + 'report-v1.json'
    return fs


def freeze_write():
    if os.path.exists(N.FREEZE_F):
        return
    N.jdump({'status': 'frozen', 'date': time.strftime('%F %T'), 'seed': SEED, 'sample_n': SAMPLE_N, 'null_k': NULL_K,
             'check_cap': CHECK_CAP, 'pr_cap': PR_CAP, 'sha256': {k: N.sha_f(p) for k, p in freeze_files().items()}}, N.FREEZE_F)


def freeze_bad():
    fz = N.jload(N.FREEZE_F)
    if not fz:
        return ['no ideacheck-v2/FREEZE.json (run step0 --go)']
    return [k for k, p in freeze_files().items() if fz['sha256'].get(k) != N.sha_f(p)]


# ---------------- judge ----------------
def null_picks(I, prs):
    """{pr: [(other_pr, fix) x NULL_K]}: fixes of other set-2 bug PRs with no shared fix, same package first; seeded."""
    S, E = I['S'], I['E']
    bugs = S['bugs']
    pk = {p: E.package_of(p) for p in bugs}
    out = {}
    for pr in prs:
        rnd = random.Random(f'{SEED}|null|{pr}')
        ok = [o for o in sorted(bugs, key=int) if o != pr and not set(bugs[o]['fixes']) & set(bugs[pr]['fixes'])]
        same = [o for o in ok if pk[o] == pk[pr]]
        rnd.shuffle(same)
        other = [o for o in ok if o not in same]
        rnd.shuffle(other)
        picks, seen = [], set()
        for o in same + other:
            fx = rnd.choice(sorted(bugs[o]['fixes']))
            if fx not in seen and fx not in bugs[pr]['fixes']:
                picks.append((o, fx))
                seen.add(fx)
            if len(picks) == NULL_K:
                break
        out[pr] = picks
    return out


def judge_tag(I, tag, prs, go, null_k=None, picks=None):
    """Frozen judge on all ideas (alerts.json) of the PRs in this tag. null_k: the k-th wrong fix per PR."""
    JL, J, S = I['JL'], I['J'], I['S']
    set_tag(I, tag)
    JL.PRS[:] = list(prs)
    J.the_set = lambda root=None: {**S, 'order': list(prs)}
    kw = {}
    if null_k is not None:
        kw = {'null': True, 'null_pairs_fn': lambda s: {p: tuple(picks[p][null_k]) for p in prs if len(picks.get(p) or []) > null_k}}
    if go:
        J.no_api_env()
        assert J.f3_frozen(), 'frozen judge (F3) not frozen'
        per, items = J.build_items(JL.ARM, JL.LEVEL, kw.get('null', False), N.NR, None, kw.get('null_pairs_fn'))
        stop = JL.guard(len(items) * JUDGE_ITEM_USD)
        if stop:
            raise SystemExit(stop)
    r = J.run_level(JL.ARM, JL.LEVEL, go, **kw)
    if go and r:
        JL.ledger_add(f"judge-{tag}{'-null' + str(null_k) if null_k is not None else ''}", r['usd_new'])
        if null_k is not None:
            src = N.NR + f'step5-judge/{JL.ARM}-{JL.LEVEL}-null.json'
            shutil.copy(src, N.NR + f'step5-judge/{JL.ARM}-{JL.LEVEL}-null{null_k}.json')
    return r


def ideas_alerts(L3, V2, p2):
    """ALL ideas of P2 as judge alerts, in prover order (no top-N cut; the alert index = prover-order rank)."""
    return [L3.alert_of(it, 'idea', it.get('impact_gen')) for it in V2.ideas_in_order(p2)]


# ---------------- step 0 ----------------
def step0(go):
    I = install()
    L3, V2 = I['L3'], I['V2']
    prs = pool()
    if not go:
        print(json.dumps({'step0': 'dry', 'pool': prs}))
        return
    freeze_write()
    bad = freeze_bad()
    assert not bad, f'freeze differs: {bad}'
    for pr in prs:
        p2 = N.jload(f'{V1R}out-l3-newset/{pr}/p2.json')
        assert p2, f'{pr}: stored l3.1 p2.json missing'
        d = L3.out_dir('icv1') + pr
        N.jdump(ideas_alerts(L3, V2, p2), f'{d}/alerts.json')
        N.jdump({'pr': pr, 'usd': 0, 'stored_l31_ideas': True}, f'{d}/summary.json')
    r = judge_tag(I, 'icv1', prs, True)
    per = (r or {}).get('per') or {}
    miss = [p for p in prs if p in per and per[p].get('grade') != 2]
    N.jdump({'seed': SEED, 'pool': prs, 'idea_hit': [p for p in prs if p in per and per[p].get('grade') == 2],
             'idea_miss_order': miss, 'sample': miss[:SAMPLE_N], 'reserve': miss[SAMPLE_N:], 'date': time.strftime('%F %T')}, SAMPLE_F)
    print(json.dumps({'pool': len(prs), 'idea_miss': len(miss), 'sample': miss[:SAMPLE_N], 'spent': L3.total_spent()}))


# ---------------- run ----------------
def rows():
    return N.jload(ROWS_F, {}) or {}


def arm_caps(spent):
    """PR cap = min(PR_CAP, CHECK_CAP - spent - JUDGE_RESERVE); both arm caps scale by the same factor."""
    pr_cap = min(PR_CAP, CHECK_CAP - spent - JUDGE_RESERVE)
    f = max(0.0, pr_cap / PR_CAP)
    return pr_cap, {t: round(v * f, 2) for t, v in ARM_NOMINAL.items()}


def may_start(spent, done_costs):
    mean = sum(done_costs) / len(done_costs) if done_costs else EXPECTED_PR
    return spent + 1.25 * mean <= CHECK_CAP


def idea_review(L3, V2, pr, tag):
    """l3_run.review up to P2 (same stage code), then all ideas as judge alerts and a summary."""
    L3.patch_run()
    d = L3.out_dir(tag) + pr
    os.makedirs(d, exist_ok=True)
    L3.install_harness_env()
    for m in ('FAILED', 'summary.json', 'alerts.json'):
        if os.path.exists(f'{d}/{m}'):
            os.remove(f'{d}/{m}')
    t0 = time.time()
    p0 = L3.stage_p0(pr, d)
    if p0.get('skipped'):
        N.jdump([], f'{d}/alerts.json')
        N.jdump({'pr': pr, 'skipped': p0['skipped'], 'usd': 0}, f'{d}/summary.json')
        return
    t1 = time.time()
    p1 = L3.stage_p1(pr, d, p0, t1 + L3.PR_WALL_S)
    t2 = time.time()
    p2 = L3.stage_p2(pr, d, p0, p1)
    al = ideas_alerts(L3, V2, p2)
    ag = p1.get('agents') or {}
    s = {'pr': pr, 'tag': tag, 'cfg': V2.cfg_key(), 'arm_cap': V2.CFG.get('arm_cap'), 'usd': round(L3.agent_spent(d, True), 4),
         'gen_usd_by_run': V2.gen_usd_by_run(p1), 'p1_secs': round(t2 - t1), 'p0_secs': round(t1 - t0),
         'n_ideas': len(al), 'n_prove_order': len(p2.get('ideas') or []), 'n_grouped': len(p2.get('grouped') or []),
         'n_agents': len(ag), 'stopped_at_budget': sorted(r for r, a in ag.items() if a.get('subtype') == 'error_max_budget_usd'),
         'capped_agents': sorted(r for r, a in ag.items() if a.get('capped')), 'c2': (p0.get('v2') or {}).get('c2')}
    N.jdump(al, f'{d}/alerts.json')
    N.jdump(s, f'{d}/summary.json')


def arm_done(L3, tag, pr):
    return N.pr_result(L3, tag, pr) == 'complete'


def run(go):
    I = install()
    L3, V2 = I['L3'], I['V2']
    smp = N.jload(SAMPLE_F)
    assert smp, 'run step0 first'
    if go:
        bad = freeze_bad()
        assert not bad, f'freeze differs: {bad}'
        L3.GO['on'] = True
    rw = rows()
    order = smp['idea_miss_order']
    for pr in order:
        complete = [p for p, r in rw.items() if r.get('complete')]
        if len(complete) >= SAMPLE_N:
            break
        if rw.get(pr, {}).get('complete') or rw.get(pr, {}).get('prep_failed'):
            continue
        spent = L3.total_spent()
        costs = [r['usd'] for r in rw.values() if r.get('complete')]
        if not may_start(spent, costs):
            N.log(f'stop: spent ${spent} + 1.25 x mean > ${CHECK_CAP}', 'ideacheck.log')
            break
        pr_cap, caps = arm_caps(spent)
        N.log(f'{pr}: spent ${spent}; PR cap ${pr_cap:.2f}; arm caps {caps}', 'ideacheck.log')
        if not go:
            continue
        if not L3.quota_gate():
            N.log('stop: quota (W >= 0.78)', 'ideacheck.log')
            break
        s0 = L3.total_spent()
        N.prep([pr], 1, 12.0)
        if not N.prepped(pr):
            rw[pr] = {'prep_failed': True, 'date': time.strftime('%F %T')}
            N.jdump(rw, ROWS_F)
            N.log(f'{pr}: prep failed; next PR in seed order (reserve)', 'ideacheck.log')
            continue
        try:
            for tag, cfg in (('icx', V2.ARM_X), ('icc', V2.ARM_C)):
                V2.configure(**cfg, arm_cap=caps[tag])
                assert V2.arm_hard_cap() <= caps[tag] + 1e-6
                if not arm_done(L3, tag, pr):
                    idea_review(L3, V2, pr, tag)
                if L3.R.QUOTA_STOP.is_set():
                    break
        except Exception as e:   # noqa: BLE001
            N.log(f'{pr}: FAILED {type(e).__name__}: {str(e)[:300]}', 'ideacheck.log')
        finally:
            V2.configure(**V2.FRESH)
            for side in ('repo', 'base'):
                shutil.rmtree(f'{N.MX}{pr}/{side}', ignore_errors=True)
        if L3.R.QUOTA_STOP.is_set():
            N.log('stop: quota stop inside the PR (resume later; cached agents are reused)', 'ideacheck.log')
            break
        if not (arm_done(L3, 'icx', pr) and arm_done(L3, 'icc', pr)):
            N.log(f'{pr}: an arm is not complete; stop for a manual look', 'ideacheck.log')
            break
        done = [p for p in order if arm_done(L3, 'icx', p) and arm_done(L3, 'icc', p)]
        picks = null_picks(I, done)
        N.jdump(picks, N.NR + 'null-picks.json')
        for tag in ('icx', 'icc'):
            judge_tag(I, tag, done, True)
            for k in range(NULL_K):
                judge_tag(I, tag, done, True, null_k=k, picks=picks)
        rw[pr] = {'complete': True, 'usd': round(L3.total_spent() - s0, 4), 'pr_cap': pr_cap, 'arm_caps': caps,
                  'date': time.strftime('%F %T')}
        N.jdump(rw, ROWS_F)
    print(json.dumps({'complete': [p for p, r in rows().items() if r.get('complete')], 'spent': L3.total_spent()}))


# ---------------- report ($0) ----------------
def grades(tag, null_k=None):
    f = N.NR + f"step5-judge/l3-l3{tag}{'-null' + str(null_k) if null_k is not None else ''}.json"
    return (N.jload(f) or {}).get('per') or {}


def decide(x, c, null_yes_x):
    """Pre-registered rule (review/L3V2-ADJ.md)."""
    if x <= c:
        return 'FAIL'
    if x >= 2 and null_yes_x == 0:
        return 'PASS'
    return 'WEAK'


def report():
    I = install()
    L3 = I['L3']
    smp = N.jload(SAMPLE_F) or {}
    rw = rows()
    prs = [p for p in smp.get('idea_miss_order') or [] if rw.get(p, {}).get('complete')]
    hit = lambda per, p: (per.get(p) or {}).get('grade') == 2
    out = {'n_prs': len(prs), 'prs': prs, 'arms': {}}
    for tag in ('icx', 'icc'):
        per = grades(tag)
        nulls = [grades(tag, k) for k in range(NULL_K)]
        sums = [N.jload(f'{L3.out_dir(tag)}{p}/summary.json') or {} for p in prs]
        ranks = {}
        for p in prs:
            idx = [v.get('finding_index') for v in ((per.get(p) or {}).get('fixes') or {}).values() if v.get('grade') == 2]
            if idx:
                ranks[p] = sorted(i for i in idx if isinstance(i, int))
        n = max(1, len(sums))
        out['arms'][tag] = {
            'matched_prs': [p for p in prs if hit(per, p)], 'n_matched': sum(hit(per, p) for p in prs),
            'partial_prs': [p for p in prs if (per.get(p) or {}).get('grade') == 1],
            'null_yes': sum(hit(nl, p) for nl in nulls for p in prs), 'null_yes_prs': sorted({p for nl in nulls for p in prs if hit(nl, p)}),
            'mean_usd': round(sum(s.get('usd') or 0 for s in sums) / n, 3),
            'mean_gen_usd_run1': round(sum((s.get('gen_usd_by_run') or {}).get('r1', 0) for s in sums) / n, 3),
            'mean_gap_usd': round(sum((s.get('gen_usd_by_run') or {}).get('GAP', 0) for s in sums) / n, 3),
            'stopped_at_budget': sum(len(s.get('stopped_at_budget') or []) for s in sums),
            'agents': sum(s.get('n_agents') or 0 for s in sums),
            'mean_p1_secs': round(sum(s.get('p1_secs') or 0 for s in sums) / n),
            'mean_ideas': round(sum(s.get('n_ideas') or 0 for s in sums) / n, 1),
            'c2': {p: s.get('c2') for p, s in zip(prs, sums)},
            'matched_idea_prover_rank': ranks, 'prover_cap': 48}
    X, C = out['arms']['icx'], out['arms']['icc']
    out['paired'] = {p: {'X': p in X['matched_prs'], 'C': p in C['matched_prs']} for p in prs}
    out['cost_factor_max_vs_high'] = round(X['mean_gen_usd_run1'] / C['mean_gen_usd_run1'], 2) if C['mean_gen_usd_run1'] else None
    out['k3_idea_stage_estimate_usd'] = round(3 * X['mean_gen_usd_run1'] + X['mean_gap_usd'], 2)
    out['fresh_run_k'] = 3 if X['mean_gen_usd_run1'] <= 9.0 else 2
    out['decision'] = decide(X['n_matched'], C['n_matched'], X['null_yes']) if prs else 'NO DATA'
    out['rule'] = ('PASS: X >= 2 matched PRs AND X > C AND no null yes on X. WEAK: X > C but X < 2, or a null yes on X. '
                   'FAIL: X <= C. Fresh run K = 3 unless one max run costs more than $9 per PR.')
    out['note'] = ('Gate on seen PRs, selected on stored l3.1 idea misses (both arms are fresh draws on the same PRs, so the '
                   'selection bias is the same for both). Not a claim; the claim needs the third fresh set.')
    out['spent'] = L3.total_spent()
    N.jdump(out, N.NR + 'report.json')
    print(json.dumps({k: v for k, v in out.items() if k != 'arms'} | {'arms': {t: {k: v for k, v in a.items() if k != 'c2'}
                                                                        for t, a in out['arms'].items()}}, indent=1))
    return out


# ---------------- plan ($0) ----------------
def plan():
    s = load_set()
    prs = pool()
    items = sum(len(s['bugs'][p]['fixes']) for p in prs)
    smp = N.jload(SAMPLE_F)
    est_pr = 13.8   # X: one l3.1 run $4.6 x 1.5 + GAP about $0.9 = about $7.8; C: about $5.2; judge about $0.8
    out = {'run_dir': N.NR, 'check_cap_usd': CHECK_CAP, 'check_cap_pct_w': round(CHECK_CAP / 15, 1), 'pr_cap_usd': PR_CAP,
           'arm_hard_caps_at_f1': ARM_NOMINAL, 'w_stop': 0.78, 'h_wait': 0.55, 'seed': SEED, 'pool_all_alert_misses': prs,
           'step0_judge_items': items, 'step0_est_usd': round(items * JUDGE_ITEM_USD, 2), 'sample_n_target': SAMPLE_N,
           'sample': (smp or {}).get('sample', 'after step0 (idea-miss PRs in seed order)'),
           'est_usd_per_pr': est_pr, 'est_total_usd': round(items * JUDGE_ITEM_USD + SAMPLE_N * est_pr, 1),
           'est_total_pct_w': round((items * JUDGE_ITEM_USD + SAMPLE_N * est_pr) / 15, 1),
           'n_prs_if_every_pr_hits_its_cap': int((CHECK_CAP - items * JUDGE_ITEM_USD - JUDGE_RESERVE) // PR_CAP),
           'null_k': NULL_K, 'step0_done': bool(smp), 'freeze': freeze_bad() if os.path.exists(N.FREEZE_F) else 'not yet (step0 --go)',
           'trees_prepped_now': sum(N.prepped(p) for p in prs), 'disk_free_gb': round(N.free_gb(), 1)}
    print(json.dumps(out, indent=1))
    return out


# ---------------- smoke ----------------
def smoke(go, pr='33045'):
    """One Sonnet and one Opus agent with effort max, max-turns 2, budget $0.30 each, on a prepared practice tree."""
    import sandbox as SB
    assert N.prepped(pr), f'{pr}: no prepared tree for the smoke call'
    if not go:
        print(json.dumps({'smoke': 'dry', 'pr': pr, 'max_usd': 0.6}))
        return
    out = {}
    for m in ('claude-sonnet-5-5', 'claude-opus-5-5'):
        r = SB.run_agent(pr, f'smoke-max-{m.split("-")[1]}', 'Answer briefly.', 'Reply with the word OK. Do not use tools.',
                         model=m, effort='max', max_turns=2, timeout=600, tag='smoke-', budget=0.3)
        out[m] = {'output': r['output'][:40], 'is_error': r['is_error'], 'subtype': r.get('subtype'), 'models': r['models'],
                  'usd': r['usage']['usd'], 'audit': r['audit'], 'infra_fail': r['infra_fail'], 'stderr': (r.get('stderr') or '')[-200:]}
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    a = sys.argv[1:]
    go = '--go' in a
    if a[:2] == ['idea-check', 'plan']:
        plan()
    elif a[:2] == ['idea-check', 'step0']:
        step0(go)
    elif a[:2] == ['idea-check', 'run']:
        run(go)
    elif a[:2] == ['idea-check', 'report']:
        report()
    elif a[:1] == ['smoke']:
        smoke(go)
    else:
        print(__doc__)
