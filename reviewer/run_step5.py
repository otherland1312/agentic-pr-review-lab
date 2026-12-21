"""Step-5 runner (IMPROVE-DECISION section 3 step 5 and section 4; PLAN-DELTA-DECISION section 4; USER-DECISIONS 2026-10-15
option A: l1 skeleton + l2a skeleton + single-agent baseline on the 23 bug PRs that v3 traced to a fix (automatic) + 10 clean PRs). New file 2026-10-15.
It imports run.py, prompts_l1, prompts_l2a, single_agent and peer_sites UNCHANGED and patches run.py at runtime only (the
run_detect.py pattern; run_detect.py itself is F2-frozen and is not imported):
  R.P / R.VARIANT / R.PROMPT_SHA   l1 = prompts_l1 (as is); l2a = prompts_l2a
  R.OUT                            out-step5-<arm>/ (new dirs: no stale agent cache)
  R.S0D                            l1 + baseline: out-s0-step5/ (base S0, NEW); l2a: out-s0-step5-l2a/ (copy + 'Peer sites', NEW)
  R.DEV, R.ALLOWED, R.SPL['sha']   the 33 set PRs from step5-set.json (merge shas from features.json)
  R.lenses_for                     keeps only the skeleton roles (DD 2.6): GEN-1, GEN-2, L-contracts, L-logic (+ GEN-fill, + mapper)
  R.MAX_REFUTE                     16 in both MAS arms (WITH refuters; alert level, top 3)
  R.v1b_candidates                 None in both MAS arms
  R.write_known / R.reuse_mapper   l2a only: T5 header; reuse the l1 mapper of the same PR (shared mapper, asserted)
  R.agent                          l2a refuters get the base s0.md (D5, as run_detect.py)
  single_agent (baseline)          SA.OUT = out-step5-baseline/, SA.allowed = set PRs, SA_USD / SA_TURNS from this file.
                                   Prompt = single_agent.SYSTEM + PROMPT unchanged (plain single reviewer, no MAS roles).
Stops (one synchronous check before the first PR, then before each PR and every 60 s): Q2/Q3 (blocks.rule_arm_start); no new
container at W >= W_STOP (0.78, week-2 default; operator setting STEP5_W_STOP=x sets W_STOP = x and Q3 = max(0.85, x), as
DETECT_W_STOP); --w-now is mandatory for --go (F5); an old reading never stops running agents, a fresh one does; cost cap PER
ARM: arm spend + reserved budgets + $1 dedup per running MAS PR + $20 margin <= CAP_USD[arm]; no new container below 15 GB
free on /home (F4).
Order: one decisive order over all 33 PRs (sha256('20261012-detect-decisive|'+pr)). Pair batches of 3 (F3): a batch starts
only if W + batch estimate < W_STOP and every arm cap holds; then l1, then l2a and baseline on the PRs l1 finished (inside a
started batch they stop only at Q3, plus cap and disk); after the batch all 3 arms must be done for every id, else rc 4 and
stop. run returns non-zero if any PR was skipped. A resumed PR gets its old FAILED marker renamed (F1).
Paid runs (--go) need F3: review/STEP5-HASHES.json with status "frozen" and every hash equal. Subscription only (mx-egress
OAuth): the script refuses to start if any ANTHROPIC_* variable is set.
    python3 run_step5.py check                          -> $0 dry run: env, hashes, set, trees, S0, quota, plan, cost estimate
    python3 run_step5.py order                          -> $0: clean order + validity (1)-(2) -> step5-clean-order.json, prep list
    python3 run_step5.py draw                           -> $0: final set (needs prep) -> step5-set.json
    python3 run_step5.py s0                             -> $0 (docker): base S0 dirs, then the l2a S0 dirs (peer sites)
    python3 run_step5.py leak                           -> $0: /repo leak check L1-L4 -> step5-leakcheck.json
    python3 run_step5.py hashes                         -> $0: writes review/STEP5-HASHES.json (status: ready for F3)
    python3 run_step5.py freeze --by NAME               -> coordinator only: status "frozen" (hashes must be equal)
    python3 run_step5.py run <arm> [--ids a,b] [--go] [--parallel N] [--w-now W [--h-now H]] [--exists-only]
    python3 run_step5.py pairs [--batch 3] [--go] [...] -> per batch of ids: l1, then l2a, then baseline (one process per arm)
    python3 run_step5.py collect <arm>                  -> $0: pre-existing channel per PR (counts only; never scored)
--exists-only: cut order (2) of IMPROVE-DECISION: bug PRs restricted to the step-1 "exists" labels (code reads
attr-judge/step1/final.jsonl at run time; prints counts only; needs F3 frozen). All 10 clean PRs and the baseline stay."""
import hashlib, json, os, re, shutil, statistics, subprocess, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
ROOT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/v3/'
_bad_env = sorted(k for k in os.environ if k.startswith('ANTHROPIC_'))
if _bad_env:
    raise SystemExit(f'run_step5.py: subscription only (mx-egress OAuth); unset {_bad_env}')
for k_, v_ in (('MX_VARIANT', 'l1'),):
    assert os.environ.get(k_, v_) == v_, f'{k_} must be {v_} (or unset)'
    os.environ[k_] = v_
os.environ.pop('MX_OUT_TAG', None)
assert not os.environ.get('MX_REUSE_MAPPER'), 'run_step5.py sets MX_REUSE_MAPPER itself'
assert not os.environ.get('SA_OUT_TAG'), 'run_step5.py sets the baseline out dir itself (unset SA_OUT_TAG)'
BASELINE_USD, BASELINE_TURNS = 7.5, 150   # F3 parameter: cost-matched to the l1 skeleton incl. mapper ($7.49/PR, 4 guard PRs)
for k_, v_ in (('SA_USD', str(BASELINE_USD)), ('SA_TURNS', str(BASELINE_TURNS))):
    assert os.environ.get(k_, v_) == v_, f'{k_} is fixed by run_step5.py ({v_})'
    os.environ[k_] = v_
sys.path.insert(0, HERE)
_CWD = os.getcwd()
import run as R             # noqa: E402
os.chdir(_CWD)
import prompts_l1 as P1     # noqa: E402
import prompts_l2a as P2    # noqa: E402
import peer_sites as PS     # noqa: E402
import quota as Q           # noqa: E402
import blocks as B          # noqa: E402
import detect_hashes as DH  # noqa: E402
import eval_sets as ES      # noqa: E402

ARMS = ('l1', 'l2a', 'baseline')
MX_ROLES = ('GEN-1', 'GEN-2', 'L-contracts', 'L-logic')   # DD 2.6 skeleton (+ GEN-fill by the coverage ledger, + mapper)
MAX_REFUTE, TOP = 16, 3
SLICE = ES.slice_prs()   # evaluation sets are not published (SETS_FILE, see eval_sets.py)
DECISIVE_SEED = '20261012-detect-decisive|'
DECISIVE_COMMIT = '14551ea8cdd61fd218c511730402abd8af6ec15f0e5257f245b37d057ac7713d'   # DETECT-PREREG section 7 (n = 37)
N_BUGS, N_FIX_ITEMS, N_CLEAN, N_PREP_CLEAN = 23, 24, 10, 15
RULE_F = HERE + 'review/STEP5-DRAW-RULE.md'
ORDER_F, SET_F, LEAK_F = HERE + 'step5-clean-order.json', HERE + 'step5-set.json', HERE + 'step5-leakcheck.json'
PREP_F = HERE + 'prep-list-step5.txt'
F3_F = HERE + 'review/STEP5-HASHES.json'
NOISE, M4F = HERE + 'detect-noise.json', HERE + 'm4-decision.json'
S0_BASE, S0_L2A = HERE + 'out-s0-step5/', HERE + 'out-s0-step5-l2a/'
REPORT = ROOT + 'attr-judge/checkattr-report.json'
STEP1_FINAL = ROOT + 'attr-judge/step1/final.jsonl'   # read by code at run/scoring time only, after F3
FEATURES = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-defect-backtest/data/features.json'
CAP_USD = {'l1': 300.0, 'l2a': 300.0, 'baseline': 300.0}   # per arm (F3); operator may only LOWER it with --cap
W_STOP = 0.78   # week-2 default (USER-DECISIONS 2026-10-14/15); Q3 0.85 in blocks.py
if os.environ.get('STEP5_W_STOP'):
    W_STOP = float(os.environ['STEP5_W_STOP'])
    B.Q3_W = max(B.Q3_W, W_STOP)
MARGIN_USD, DEDUP_USD, Q_MAX_AGE = 20.0, 1.0, 1800
DISK_MIN_GB, DISK_PATH = 15.0, '/home'   # F4: no new container below 15 GB free on /home
USD_PER_W = 1500.0   # 1 % W = about $15 (F3 batch projection)
IN_BATCH = {'on': False}   # F3: l2a / baseline inside a started batch stop only at Q3 (and cap, disk)
OPS = {'w_now': None, 'h_now': None, 'running': set(), 'cap': None}
CUT_LOCK = threading.Lock()
BUNDLE = 'step5-20261015'
STOP = {'why': None, 'done': False}
sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
sha_s = lambda s: hashlib.sha256(s.encode()).hexdigest()
out_of = lambda arm: HERE + f'out-step5-{arm}/'
dkey = lambda pr: hashlib.sha256((DECISIVE_SEED + pr).encode()).hexdigest()


# ---------------- set ----------------
def bug_set():
    """{pr: [counted fixes]}: PRs with v3 status "confirmed" (automatic, agrees with the label) minus the slice; only fixes whose v3 origin is this PR."""
    pp = R.jload(REPORT)['per_pr']
    bugs = {p: sorted(f for f, o in v['fixes'].items() if o == p) for p, v in pp.items() if v['status'] == 'confirmed' and p not in SLICE}
    assert len(bugs) == N_BUGS, f'bug set n = {len(bugs)}, expected {N_BUGS}'
    assert sum(map(len, bugs.values())) == N_FIX_ITEMS and all(bugs.values()), 'counted fix items differ from F1 (24)'
    return bugs


def label_counts():
    pp = R.jload(REPORT)['per_pr']
    ns = [v['status'] for p, v in pp.items() if p not in SLICE]
    return {s: ns.count(s) for s in ('confirmed', 'unresolved', 'other-origin')}


def sets_json():
    return json.load(open(ROOT + 'reviewer-dev/sets.json'))   # id lists only; nothing printed


def decisive_check():
    S = sets_json()
    ns = [b if isinstance(b, str) else b['pr'] for b in S['check']['bugs']]
    ns = sorted([p for p in ns if p not in SLICE], key=dkey)
    ok = len(ns) == 37 and sha_s('\n'.join(ns)) == DECISIVE_COMMIT
    assert ok, 'decisive order commitment differs from DETECT-PREREG section 7'
    assert set(bug_set()) <= set(ns)
    return ns


_FEAT = None


def sha_of(pr):
    global _FEAT
    if _FEAT is None:
        _FEAT = json.load(open(FEATURES))
    return (_FEAT.get(pr) or {}).get('sha')


def slice_ids():
    src = open(HERE + 'run_check.py').read()   # = mutate.slice_ids (mutate.py imports docker helpers; parse here)
    out = set()
    for rx in (r'^BUGS = (\[[^\]]*\])', r'^CLEAN = (\[[^\]]*\])', r'^RES_BUGS, RES_CLEAN = (\[[^\]]*\]), (\[[^\]]*\])'):
        for x in re.search(rx, src, re.M).groups():
            out |= set(json.loads(x.replace("'", '"')))
    assert len(out) == 19, 'slice id parse'
    return out


def exposed_ids():
    """PRs with a directory in any mas-exec out*/ dir (exposure check by code)."""
    seen = set()
    for o in os.listdir(HERE):
        if o.startswith('out') and os.path.isdir(HERE + o):
            seen |= {x for x in os.listdir(HERE + o) if x.isdigit()}
    return seen


def clean_pool():
    S = sets_json()
    ids = lambda xs: {x if isinstance(x, str) else x['pr'] for x in xs}
    excl = set(slice_ids()) | set(R.SPL['sha'])
    for k in ('dev', 'test_primary', 'test_secondary'):
        excl |= ids(S[k]['bugs']) | ids(S[k]['clean'])
    dd = R.jload(HERE + 'detect-draw.json')
    excl |= {m['host'] for m in dd['mutants']} | {g['pr'] for g in dd['guard']} | set(dd.get('walked') or [])
    excl |= {d['host'] for d in dd.get('drops') or [] if d.get('host')}
    excl |= exposed_ids()
    pool = [p for p in S['check']['clean'] if p not in excl]
    return sorted(pool, key=dkey), len(S['check']['clean']), len(excl & set(S['check']['clean']))


def reviewable(pr, s):
    """run.s0 skip rule by git only: a reviewable code file and at least 1 hunk."""
    hs, names = R.hunks(s)
    rv = [f for f in names if not R.NOREVIEW.search(f)]
    code = [f for f in rv if re.search(r'\.(ts|tsx|js|mjs|cjs|vue|json|ya?ml|sql|sh)$|Dockerfile', f) and not f.endswith('.md')]
    return bool(code and hs), len([h for h in hs if not R.TESTFILE.search(h['file'])])


def prepped(pr):
    return all(os.path.exists(f'{R.SB.MX}{pr}/{s}/.prep-ok') for s in ('repo', 'base'))


def frozen_draw():
    return os.path.exists(SET_F) or bool(R.jload(F3_F))


def order():
    assert not frozen_draw(), 'F12: step5-set.json or STEP5-HASHES.json exists; the draw is frozen (no overwrite)'
    assert os.path.exists(RULE_F), 'write review/STEP5-DRAW-RULE.md first (rule and seed before the draw)'
    pool, n_check, n_excl = clean_pool()
    bugs = bug_set()
    decisive_check()
    rows, n_ok = [], 0
    for pr in pool:
        s = sha_of(pr)
        if not s:
            rows.append({'pr': pr, 'valid': False, 'why': 'no merge sha'})
            continue
        ok, nh = reviewable(pr, s)
        rows.append({'pr': pr, 'sha': s, 'valid': ok, 'why': None if ok else 'no reviewable code', 'n_src_hunks': nh})
        n_ok += ok
        if n_ok >= N_PREP_CLEAN + 10:   # enough candidates for prep and reserves
            break
    out = {'rule_sha256': sha(RULE_F), 'seed': DECISIVE_SEED, 'n_check_clean': n_check, 'n_excluded': n_excl, 'n_pool': len(pool),
           'pool_sha256': sha_s('\n'.join(pool)), 'rows': rows, 'date': time.strftime('%F %T')}
    R.jdump(out, ORDER_F)
    valid = [r for r in rows if r['valid']]
    with open(PREP_F, 'w') as fh:
        fh.write(''.join(f'{p} {sha_of(p)}\n' for p in sorted(bugs, key=dkey)))
        fh.write(''.join(f"{r['pr']} {r['sha']}\n" for r in valid[:N_PREP_CLEAN]))
    print(json.dumps({'n_pool': len(pool), 'n_excluded_check_clean': n_excl, 'checked': len(rows), 'valid': len(valid),
                      'prep_list': len(bugs) + min(N_PREP_CLEAN, len(valid)), 'bugs_prepped': sum(prepped(p) for p in bugs)}))


def draw():
    assert not frozen_draw(), 'F12: step5-set.json or STEP5-HASHES.json exists; the draw is frozen (no overwrite)'
    o = R.jload(ORDER_F)
    assert o, 'run order first'
    assert o['rule_sha256'] == sha(RULE_F), 'STEP5-DRAW-RULE.md changed after the order was written'
    bugs = bug_set()
    clean, used, drop = [], [], []
    for r in o['rows']:
        if len(clean) == N_CLEAN:
            break
        if not r['valid']:
            drop.append({'pr': r['pr'], 'why': r['why']})
            continue
        if not prepped(r['pr']):
            drop.append({'pr': r['pr'], 'why': 'prep failed or not run'})
            continue
        clean.append({'pr': r['pr'], 'sha': r['sha']})
    assert len(clean) == N_CLEAN, f'only {len(clean)} valid prepped clean PRs; prep more (see {PREP_F})'
    first_valid = [r['pr'] for r in o['rows'] if r['valid']][:N_CLEAN]
    reserves = [c['pr'] for c in clean if c['pr'] not in first_valid]
    allp = sorted(list(bugs) + [c['pr'] for c in clean], key=dkey)
    out = {'rule_sha256': o['rule_sha256'], 'order_sha256': sha(ORDER_F), 'seed': DECISIVE_SEED,
           'bugs': {p: {'sha': sha_of(p), 'fixes': bugs[p]} for p in sorted(bugs, key=dkey)}, 'clean': clean,
           'reserves_used': reserves, 'drops_before_last': [d for d in drop],
           'bugs_not_prepped': sorted(p for p in bugs if not prepped(p)), 'order': allp,
           'sha_bugs': sha_s('\n'.join(sorted(bugs, key=int))), 'sha_clean': sha_s('\n'.join(sorted((c['pr'] for c in clean), key=int))),
           'sha_fix_items': sha_s('\n'.join(sorted(f'{p}<-{f}' for p in bugs for f in bugs[p]))), 'sha_order': sha_s('\n'.join(allp)),
           'date': time.strftime('%F %T')}
    R.jdump(out, SET_F)
    print(json.dumps({'bugs': len(bugs), 'clean': len(clean), 'reserves_used': len(reserves), 'drops': len(drop),
                      'bugs_not_prepped': len(out['bugs_not_prepped'])}))


def the_set():
    s = R.jload(SET_F)
    assert s, 'step5-set.json missing: run order, prep, draw'
    return s


def set_ids(s=None):
    s = s or the_set()
    return list(s['order'])


def sha_map(s=None):
    s = s or the_set()
    m = {p: v['sha'] for p, v in s['bugs'].items()}
    m.update({c['pr']: c['sha'] for c in s['clean']})
    return m


def exists_only_ids(s):
    """Cut order (2): bug PRs whose step-1 label is in "exists"; code reads final.jsonl; prints counts only."""
    sys.path.insert(0, ROOT + 'attr-judge')
    import step1_prompts as SP
    assert f3_status() == 'frozen', '--exists-only reads step-1 verdicts: only after F3 is frozen'
    lab = {r['label']: r['category'] for r in map(json.loads, open(STEP1_FINAL)) if 'label' in r}
    keep = [p for p in s['order'] if p not in s['bugs'] or lab.get(p) in SP.EXISTS]
    print(f"exists-only: {sum(p in s['bugs'] for p in keep)} of {len(s['bugs'])} bug PRs kept; {len(s['clean'])} clean PRs kept")
    return keep


# ---------------- arms ----------------
def register(s=None):
    for p, h in sha_map(s).items():
        assert R.SPL['sha'].get(p, h) == h, f'{p}: sha differs from splits.json'
        R.SPL['sha'][p] = h
        R.DEV.add(p)
        R.ALLOWED.add(p)


def import_sa():
    import single_agent as SA
    os.chdir(_CWD)
    assert SA.SA_USD == BASELINE_USD and SA.SA_TURNS == BASELINE_TURNS and not SA.TAG
    return SA


def setup(arm):
    assert arm in ARMS
    assert (R.jload(M4F) or {}).get('decision') == 'NO', 'm4-decision.json is not NO: M4 would need both arms; stop and ask'
    s = the_set()
    register(s)
    R.v1b_candidates = lambda pr: None
    if arm == 'baseline':
        SA = import_sa()
        R.S0D = S0_BASE
        SA.OUT = out_of('baseline')
        ids = set(set_ids(s))
        SA.allowed = lambda pr: pr in ids
        return SA
    R.OUT = out_of(arm)
    R.S0D = S0_BASE if arm == 'l1' else S0_L2A
    R.MAX_REFUTE = MAX_REFUTE
    orig_lenses = R.lenses_for
    R.lenses_for = lambda files, s0r, added=(): [r for r in orig_lenses(files, s0r, added) if r in MX_ROLES]
    if arm == 'l2a':
        R.P, R.VARIANT, R.PROMPT_SHA = P2, 'l2a', sha(P2.__file__)[:12]
        assert R.msha(P2) == R.MAPPER_SHA == R.msha(P1), 'l2a mapper prompt must equal l1'
        os.environ['MX_REUSE_MAPPER'] = 'out-step5-l1'
        orig_wk, orig_rm = R.write_known, R.reuse_mapper

        def write_known(pr, d, pub, w1, res1):   # T5 header (as run_detect.py)
            k = orig_wk(pr, d, pub, w1, res1)
            p = f'{pub}/known.md'
            t = open(p).read() if os.path.exists(p) else ''
            if t.startswith(P2.KNOWN_HEADER_L1 + '\n'):
                open(p, 'w').write(P2.KNOWN_HEADER_L2A + t[len(P2.KNOWN_HEADER_L1):])
            return k

        def reuse_mapper(pr, d, pub):   # shared mapper: the l1 mapper of the same PR, made on the base S0
            src = f'{out_of("l1")}{pr}'
            assert os.path.exists(f'{src}/summary.json'), f'{pr}: run the l1 arm first (l2a reuses its mapper)'
            assert open(f'{src}/.s0-copied').read().strip() == f'{S0_BASE}{pr}', f'{pr}: l1 mapper did not use the base S0'
            orig_rm(pr, d, pub)
            assert os.path.exists(f'{d}/.mapper-from'), f'{pr}: mapper not reused'
        R.write_known, R.reuse_mapper = write_known, reuse_mapper
        orig_agent = R.agent

        def agent(pr, d, role, system, prompt, prdir, effort='high', budget=R.AGENT_USD, max_turns=60, deadline=None):
            if role.startswith('refuter') and prdir and os.path.exists(f'{prdir}/s0.md'):
                with CUT_LOCK:   # D5: refuters get the base s0.md in both arms
                    t = open(f'{prdir}/s0.md').read()
                    k = t.find('\n' + PS.HEADER)
                    if k >= 0:
                        open(f'{prdir}/s0.md', 'w').write(t[:k])
                    base = open(f'{S0_BASE}{pr}/pub/s0.md').read()
                    assert open(f'{prdir}/s0.md').read().rstrip('\n') == base.rstrip('\n'), f'{pr}: refuter s0.md differs from base'
            return orig_agent(pr, d, role, system, prompt, prdir, effort=effort, budget=budget, max_turns=max_turns, deadline=deadline)
        R.agent = agent
    else:
        assert R.P is P1 and R.VARIANT == 'l1'
    return None


def marker_newer(d, name):
    """F1: a FAILED / INFRA marker counts only if it is newer than summary.json (an old marker of a resumed PR does not)."""
    m, s = f'{d}/{name}', f'{d}/summary.json'
    return os.path.exists(m) and (not os.path.exists(s) or os.path.getmtime(m) > os.path.getmtime(s))


def done(arm, pr):
    d = f'{out_of(arm)}{pr}'
    return os.path.exists(f'{d}/summary.json') and not marker_newer(d, 'FAILED') and not marker_newer(d, 'INFRA')


def clear_failed(arm, pr):
    """F1: before a resume, an old FAILED marker is renamed (kept as FAILED.<time>), never deleted."""
    d = f'{out_of(arm)}{pr}'
    if not os.path.exists(f'{d}/summary.json') and os.path.exists(f'{d}/FAILED'):
        os.rename(f'{d}/FAILED', f"{d}/FAILED.{time.strftime('%Y%m%d-%H%M%S')}")


def arm_usd(arm):
    o, tot = out_of(arm), 0.0
    for p in os.listdir(o) if os.path.isdir(o) else []:
        d = o + p
        if arm == 'baseline':
            fs = [f'{d}/{f}' for f in os.listdir(d) if f.startswith('agent.json')] if os.path.isdir(d) else []
        else:
            ad = f'{d}/agents'
            fs = [f'{ad}/{f}' for f in os.listdir(ad) if f.endswith('.json') or '.failed' in f] if os.path.isdir(ad) else []
            fs = [f for f in fs if not f.endswith('.input.json')]
        for f in fs:
            tot += ((R.jload(f) or {}).get('usage') or {}).get('usd') or 0
    return round(tot, 2)


def quota_now():
    """Newest quota reading if at most 30 min old, else the operator value; with both, the higher W (and H)."""
    q = Q.newest()
    age = time.time() - q['mtime'] if q else None
    fresh = q is not None and age <= Q_MAX_AGE
    if not fresh and OPS['w_now'] is None:
        return None, f'quota reading too old ({None if age is None else int(age)} s); give --w-now (and --h-now) from /usage'
    out = dict(q) if q else {'status': 'allowed', 'W': 0.0, 'H': 0.0}
    if not fresh or out.get('status') == 'allowed_warning':   # owner rule 2026-10-14: warning is not a block; W stops apply
        out['status'] = 'allowed'
    if OPS['w_now'] is not None:
        out['W'] = max(OPS['w_now'], out.get('W') or 0) if fresh else OPS['w_now']
        out['H'] = max(OPS['h_now'] or 0, out.get('H') or 0) if fresh else (OPS['h_now'] if OPS['h_now'] is not None else out.get('H') or 0)
    return out, f"age {None if age is None else int(age)} s, W {out['W']:.2f}, H {(out.get('H') or 0):.2f}"


def cap_of(arm):
    c = CAP_USD[arm]
    if OPS['cap'] is not None:
        assert OPS['cap'] <= c, f'--cap may only lower the F3 cap ({c})'
        c = OPS['cap']
    return c


def projected_usd(arm):
    if arm == 'baseline':
        res = BASELINE_USD * len(OPS['running'])
    else:
        with R._lock:
            res = sum(max(0.0, v) for v in R._reserved.values())
        res += DEDUP_USD * len(OPS['running'])
    return round(arm_usd(arm) + res + MARGIN_USD, 2)


def disk_free_gb():
    return shutil.disk_usage(DISK_PATH).free / 1e9


def stop_reason(arm):
    if disk_free_gb() < DISK_MIN_GB:
        return f'DISK: {disk_free_gb():.1f} GB free on {DISK_PATH} < {DISK_MIN_GB} GB'
    q, note = quota_now()
    if q is None:
        return note
    if IN_BATCH['on']:   # F3: inside a started batch only Q3 stops l2a / baseline
        if q['status'] != 'allowed' or (q.get('W') or 0) >= B.Q3_W:
            return f"Q3: W {q['W']:.2f} status {q['status']}"
    else:
        ok, why = B.rule_arm_start(q)
        if not ok:
            return why
        if (q.get('W') or 0) >= W_STOP:
            return f"W {q['W']:.2f} >= {W_STOP}"
    u = projected_usd(arm)
    if u > cap_of(arm):
        return f'CAP {arm}: projected ${u} > ${cap_of(arm)}'
    return None


def guard_thread(arm, go, SA=None):
    while not STOP['done']:
        why = stop_reason(arm)
        if why and why.startswith('quota reading too old') and OPS['running']:
            why = None   # F5: an old reading never stops running agents; a fresh reading still does
        if why and not STOP['why'] and not why.startswith('Q2'):
            STOP['why'] = why
            R.QUOTA_STOP.set()
            if SA is not None:
                SA.QUOTA_STOP.set()
            B.notify('step5', f'stop {arm}: {why}', go)
        time.sleep(60)


# ---------------- F3 hashes ----------------
F3_FILES = ['mas-exec/run_step5.py', 'mas-exec/judge_step5.py', 'mas-exec/score_step5.py', 'mas-exec/review/STEP5-PREREG.md',
            'mas-exec/review/STEP5-DRAW-RULE.md', 'mas-exec/step5-clean-order.json', 'mas-exec/step5-set.json',
            'mas-exec/prompts_l1.py', 'mas-exec/prompts_l2a.py', 'mas-exec/run.py', 'mas-exec/single_agent.py', 'mas-exec/sandbox.py',
            'mas-exec/api_proxy.py', 'mas-exec/peer_sites.py', 'mas-exec/fa_verify.py', 'mas-exec/prompts_fa.py', 'mas-exec/fa_oracle.py',
            'mas-exec/fa_items.py', 'mas-exec/quota.py', 'mas-exec/blocks.py', 'mas-exec/detect-noise.json', 'mas-exec/m4-decision.json',
            'reviewer-eval/evaluate.py', 'reviewer-eval/reviewers/mas_exec.py', 'reviewer-eval/reviewers/mas_exec_cand.py',
            'reviewer-eval/reviewers/single_agent.py', 'attr-judge/checkattr-report.json', 'attr-judge/checkattr-labels.jsonl',
            'attr-judge/step1_prompts.py', 'attr-judge/step1_run.py', 'attr-judge/step1/F1-HASHES.json']


def f3_state():
    """Everything F3 freezes. Never contains a verdict, a finding or a fix text."""
    import score_step5 as SC
    SA = import_sa()
    E = R.E
    s = R.jload(SET_F) or {}
    st = {'files': {k: sha(ROOT + k) for k in F3_FILES if os.path.exists(ROOT + k)},
          'missing': [k for k in F3_FILES if not os.path.exists(ROOT + k)],
          'prompts': {'l1_file_sha12': sha(P1.__file__)[:12], 'l2a_file_sha12': sha(P2.__file__)[:12], 'mapper_sha12': R.msha(P1),
                      'baseline_prompt_sha12': SA.PROMPT_SHA, 'baseline_system_prompt_sha256': sha_s(SA.SYSTEM + '\n' + SA.PROMPT),
                      'refuter_sys_sha256': sha_s(P1.REFUTER_SYS), 'refuter_sys_equal_l2a': P1.REFUTER_SYS == P2.REFUTER_SYS,
                      'run_sha12': R.RUN_SHA},
          'judge': {'system_sha256': sha_s(E.JUDGE), 'model': E.JUDGE_MODEL, 'effort': E.JUDGE_EFFORT,
                    'prompt_shape': '## Findings on PR #<pr>\\n<json of file,line,problem,severity,confidence>\\n\\n + evaluate.fix_text(fix)'},
          'set': {k: s.get(k) for k in ('rule_sha256', 'order_sha256', 'sha_bugs', 'sha_clean', 'sha_fix_items', 'sha_order')},
          'fix_text_sha256': fix_text_sha(s),   # F10: the 24 judge fix texts (code computes; nobody reads them)
          'model': R.MODEL, 'roles': MX_ROLES, 'max_refute': MAX_REFUTE, 'top': TOP,
          'baseline': {'usd': BASELINE_USD, 'turns': BASELINE_TURNS, 'wall_s': SA.SA_WALL, 'effort': 'high'},
          'stops': {'w_stop_default': 0.78, 'q3_default': 0.85, 'q2_h': B.Q2_H, 'cap_usd': CAP_USD, 'margin_usd': MARGIN_USD, 'disk_min_gb': DISK_MIN_GB,
                    'batch_rule': 'start a batch only if W + batch estimate < W_STOP and all arm caps hold; inside a batch l2a and baseline stop at Q3 only',
                    'operator_override': 'STEP5_W_STOP=x -> W_STOP x, Q3 max(0.85, x); --cap may only lower'},
          'thresholds': SC.THRESHOLDS,
          's0_trees': {f'mas-exec/{d}/{i}/pub': DH.tree_sha(f'{HERE}{d}/{i}/pub') for d in ('out-s0-step5', 'out-s0-step5-l2a')
                       for i in (s.get('order') or []) if os.path.isdir(f'{HERE}{d}/{i}/pub')}}
    return st


def fix_text_sha(s):
    if not s.get('bugs'):
        return None
    h = hashlib.sha256()
    for k in sorted(f'{p}<-{f}' for p, v in s['bugs'].items() for f in v['fixes']):
        h.update(k.encode() + b'\0' + hashlib.sha256(R.E.fix_text(k.split('<-')[1]).encode()).digest())
    return h.hexdigest()


def f3_status():
    return (R.jload(F3_F) or {}).get('status')


def f3_check():
    """Returns a list of differences between review/STEP5-HASHES.json and now ([] = equal)."""
    h = R.jload(F3_F)
    if not h:
        return ['review/STEP5-HASHES.json missing']
    now = f3_state()
    bad = [k for k in ('prompts', 'judge', 'set', 'fix_text_sha256', 'model', 'baseline', 'stops', 'thresholds') if json.dumps(h['state'].get(k), sort_keys=True)
           != json.dumps(json.loads(json.dumps(now.get(k))), sort_keys=True)]
    bad += [f for f, v in h['state']['files'].items() if now['files'].get(f) != v]
    bad += [t for t, v in (h['state'].get('s0_trees') or {}).items() if now['s0_trees'].get(t) != v]
    return bad


def write_hashes():
    st = f3_state()
    out = {'freeze': 'F3', 'status': 'ready for F3, pending coordinator freeze', 'date': time.strftime('%F %T'),
           'note': 'IMPROVE-DECISION section 3: F3 = STEP5-PREREG (set, thresholds, judge prompt hash, baseline prompt) after the '
                   'step-4 readout and before the first step-5 call. Freeze: python3 run_step5.py freeze --by <name>.',
           'state': st}
    R.jdump(out, F3_F)
    print(json.dumps({'files': len(st['files']), 'missing': st['missing'], 's0_trees': len(st['s0_trees']), 'status': out['status']}))


def freeze(by):
    h = R.jload(F3_F)
    assert h, 'run hashes first'
    bad = f3_check()
    assert not bad, f'F3 hashes differ from now: {bad}'
    assert not h['state']['missing'], f"missing files: {h['state']['missing']}"
    s = the_set()
    assert all(os.path.isdir(f'{S0_BASE}{i}/pub') and os.path.exists(f'{S0_L2A}{i}/.peer-ok') for i in s['order']), 'build the S0 dirs first'
    h['status'], h['frozen_by'], h['frozen_at'] = 'frozen', by, time.strftime('%F %T')
    R.jdump(h, F3_F)
    print('F3 frozen by', by)


# ---------------- run ----------------
def manifest(arm, ids, SA=None):
    dh = R.jload(HERE + 'review/DETECT-HASHES.json') or {}
    f2 = [k for k, v in (dh.get('files') or {}).items() if sha(ROOT + k) != v]
    q, note = quota_now()
    m = {'bundle': BUNDLE, 'arm': arm, 'ids': ids, 'model': R.MODEL, 'effort': 'high', 'run_sha': R.RUN_SHA,
         'run_step5_sha': sha(__file__)[:12], 'f3_status': f3_status(), 'f3_diff': f3_check(), 'f2_files_changed': f2,
         'w_stop': W_STOP, 'q3': B.Q3_W, 'cap_usd': cap_of(arm), 'quota_start': note, 'w_start': q and q.get('W'),
         'operator_w': OPS['w_now'], 'set_sha': sha(SET_F)[:12], 'date': time.strftime('%F %T'),
         'image': subprocess.run(['docker', 'image', 'inspect', '-f', '{{.Id}}', R.SB.IMAGE], capture_output=True, text=True).stdout.strip()
         if hasattr(R.SB, 'IMAGE') else None}
    if arm == 'baseline':
        m.update({'variant': 'single', 'prompt_sha': SA.PROMPT_SHA, 'limits': {'usd': SA.SA_USD, 'turns': SA.SA_TURNS, 'wall_s': SA.SA_WALL},
                  's0_dir': R.S0D})
    else:
        m.update({'variant': R.VARIANT, 'prompt_sha': R.PROMPT_SHA, 'mapper_sha': R.MAPPER_SHA, 'roles': MX_ROLES,
                  'max_refute': R.MAX_REFUTE, 's0_dir': R.S0D, 'cache_sources': os.environ.get('MX_REUSE_MAPPER') or None,
                  's0_tree_sha': {i: DH.tree_sha(f'{R.S0D}{i}/pub') for i in ids if os.path.isdir(f'{R.S0D}{i}/pub')}})
    os.makedirs(out_of(arm), exist_ok=True)
    R.jdump(m, out_of(arm) + f"manifest-{time.strftime('%Y%m%d-%H%M%S')}.json")
    return m


def run(arm, go, par, only=None, exists_only=False):
    SA = setup(arm)
    s = the_set()
    ids = exists_only_ids(s) if exists_only else set_ids(s)
    if only:
        assert set(only) <= set(set_ids(s)), f'unknown ids: {sorted(set(only) - set(set_ids(s)))}'
        ids = [i for i in ids if i in only]
    base_ok = [i for i in ids if os.path.exists(f'{S0_BASE}{i}/s0.json')]
    if arm == 'l2a':
        assert all(os.path.exists(f'{S0_L2A}{i}/.peer-ok') for i in ids), 'build the l2a S0 dirs first (s0)'
    print('plan:', arm, len(ids), 'PRs | prompt_sha', SA.PROMPT_SHA if SA else R.PROMPT_SHA, '| out', out_of(arm),
          '| base S0 ready', len(base_ok), '| done', sum(done(arm, i) for i in ids), '| cap $', cap_of(arm), '| W_STOP', W_STOP,
          '| quota', quota_now()[1])
    if not go:
        return 0
    if OPS['w_now'] is None:
        raise SystemExit('no start: --w-now is mandatory for a paid run (F5; value from /usage)')
    bad = f3_check()
    if f3_status() != 'frozen' or bad:
        raise SystemExit(f'no start: F3 not frozen or changed ({f3_status()}; {bad[:5]})')
    why = stop_reason(arm)
    if why:
        raise SystemExit(f'no start: {why}')
    manifest(arm, ids, SA)
    threading.Thread(target=guard_thread, args=(arm, go, SA), daemon=True).start()

    skipped = []

    def one(pr):
        if done(arm, pr):
            return
        if arm != 'l1' and not done('l1', pr):   # F3: l2a reuses the l1 mapper; the baseline never runs a PR without its pair
            print(f'skip {pr}: l1 not done', flush=True)
            skipped.append(pr)
            return
        why_ = STOP['why'] or stop_reason(arm)
        if why_ and why_.startswith('quota reading too old') and OPS['running']:
            why_ = None   # F5
        if why_:
            print(f'skip {pr}: {why_}', flush=True)
            skipped.append(pr)
            return
        clear_failed(arm, pr)
        OPS['running'].add(pr)
        try:
            SA.safe(pr, True) if SA else R.safe_review(pr)
        finally:
            OPS['running'].discard(pr)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(par) as ex:
        list(ex.map(one, ids))
    STOP['done'] = True
    nd = [p for p in ids if not done(arm, p)]
    print(json.dumps({'arm': arm, 'done': len(ids) - len(nd), 'of': len(ids), 'skipped': len(skipped), 'stop': STOP['why'],
                      'arm_usd': arm_usd(arm)}))
    if R.QUOTA_STOP.is_set() or STOP['why'] or (SA and SA.QUOTA_STOP.is_set()):
        return 3
    return 5 if skipped or nd else 0   # F3: non-zero if any PR was skipped or is not done


def batch_estimate(n):
    """$ per arm for n PRs at the guard-PR rates (l1 incl. mapper; baseline 0.8 x budget)."""
    return {'l1': GUARD_USD['l1'] * n, 'l2a': GUARD_USD['l2a'] * n, 'baseline': 0.8 * BASELINE_USD * n}


def batch_gate(part):
    """F3: a batch starts only if W_now + batch estimate < W_STOP, every arm cap holds with the batch, and disk is free."""
    q, note = quota_now()
    if q is None:
        return note
    ok, why = B.rule_arm_start(q)
    if not ok:
        return why
    est = batch_estimate(len([p for p in part if not all(done(a, p) for a in ARMS)]))
    w_proj = (q.get('W') or 0) + sum(est.values()) / USD_PER_W
    if w_proj >= W_STOP:
        return f"W {q['W']:.2f} + batch {sum(est.values()) / USD_PER_W:.3f} = {w_proj:.3f} >= {W_STOP}"
    for a in ARMS:
        if arm_usd(a) + est[a] + MARGIN_USD > cap_of(a):
            return f'CAP {a}: ${arm_usd(a)} + batch ${est[a]:.0f} + margin > ${cap_of(a)}'
    if disk_free_gb() < DISK_MIN_GB:
        return f'DISK: {disk_free_gb():.1f} GB free < {DISK_MIN_GB} GB'
    return None


def pairs(go, batch, extra, exists_only=False):
    """Pair batches in decisive order: l1 on ids 1-3, then l2a and baseline on the ids that l1 finished (inside a started
    batch they stop only at Q3), then an assert that all 3 arms are done for every batch id (else rc 4, stop)."""
    s = the_set()
    ids = exists_only_ids(s) if exists_only else set_ids(s)
    if go and OPS['w_now'] is None:
        raise SystemExit('no start: --w-now is mandatory for a paid run (F5; value from /usage)')
    for k in range(0, len(ids), batch):
        part = ids[k:k + batch]
        if all(done(a, p) for a in ARMS for p in part):
            continue
        if go:
            why = batch_gate(part)
            if why:
                print(f'batch {part} not started: {why}', flush=True)
                return 3
        for arm in ARMS:
            run_ids = part if (arm == 'l1' or not go) else [p for p in part if done('l1', p)]
            if not run_ids:
                continue
            cmd = [sys.executable, __file__, 'run', arm, '--ids', ','.join(run_ids)] + (['--go'] if go else []) + extra + \
                (['--in-batch'] if arm != 'l1' else [])
            print('PAIR BATCH:', ' '.join(cmd[2:]), flush=True)
            rc = subprocess.run(cmd).returncode
            if rc != 0:
                print(f'{arm} rc {rc} in batch {part}', flush=True)
        if go:
            miss = [(a, p) for a in ARMS for p in part if not done(a, p)]
            if miss:
                print(f'pair batch {part} incomplete {miss}; rc 4, later batches not started', flush=True)
                return 4
    return 0


# ---------------- $0 preparation ----------------
def s0_build(par=3):
    """Base S0 (run.s0: probe + own tests in docker, $0) and the l2a S0 copy + 'Peer sites'. Parallel per PR; test containers
    are limited by run.TESTS (MX_TESTS, default 2)."""
    s = the_set()
    register(s)
    ms = (R.jload(NOISE) or {}).get('min_sib')
    assert ms in (2, 3), 'detect-noise.json missing'

    def one(i):
        if not prepped(i):
            return 'no trees'
        d = f'{S0_BASE}{i}'
        os.makedirs(d, exist_ok=True)
        r = R.s0(i, d)
        dst = f'{S0_L2A}{i}'
        if os.path.exists(f'{dst}/.peer-ok'):
            return 'skipped' if r.get('skipped') else 'ok'
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(d, dst)
        if r.get('skipped'):
            R.jdump({'min_sib': ms, 'lines': 0, 'skipped': True}, f'{dst}/.peer-ok')
            return 'skipped'
        hs, ch = PS.load_pub(f'{dst}/pub')
        txt, n = PS.query(f'{R.SB.MX}{i}/repo', hs, ch, ms)
        with open(f'{dst}/pub/s0.md', 'a') as fh:
            fh.write('\n' + txt + '\n')
        R.jdump({'min_sib': ms, 'lines': n}, f'{dst}/.peer-ok')
        return 'ok'
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(par) as ex:
        res = list(ex.map(one, s['order']))
    print(json.dumps({k: res.count(k) for k in ('ok', 'skipped', 'no trees')} | {'of': len(res)}))


def leak():
    import leakcheck_detect as LC
    s = the_set()
    rows = []
    for i, h in sha_map(s).items():
        files = [l.split('\t')[-1] for l in LC.g('show', '--numstat', '--no-renames', '--first-parent', '--format=', h).splitlines() if l.count('\t') >= 2]
        r = {'id': i}
        for side, rev in (('repo', h), ('base', h + '^')):
            t = f'{R.SB.MX}{i}/{side}'
            if not os.path.isdir(t):
                r[side] = 'missing'
                continue
            n, bad = LC.blobs(t, rev, files)
            r[side] = {'git_meta': len(LC.meta(t)), 'nm_git_history': len(LC.nm_git(t)), 'checked': n, 'blob_mismatch': bad}
        r['prmd_later_refs'] = LC.prmd_refs(f'{S0_BASE}{i}/pub', int(i))
        rows.append(r)
    ok = all(isinstance(r.get(x), dict) and r[x]['git_meta'] == 0 and r[x]['nm_git_history'] == 0 and r[x]['blob_mismatch'] == 0
             for r in rows for x in ('repo', 'base')) and all(r.get('prmd_later_refs') == 0 for r in rows)
    R.jdump({'ok': ok, 'rows': rows, 'date': time.strftime('%F %T')}, LEAK_F)
    print(json.dumps({'ok': ok, 'n_trees': 2 * len(rows), 'missing': sum(r.get(x) == 'missing' for r in rows for x in ('repo', 'base')),
                      'prmd_later_refs': sum(r.get('prmd_later_refs') or 0 for r in rows),
                      'prmd_not_found': sum(r.get('prmd_later_refs') is None for r in rows)}))
    return 0 if ok else 1


def collect(arm):
    """Pre-existing channel (IMPROVE P8): never ranked, alerted, judged or counted. Writes <pr>/preexisting.json; counts only."""
    assert arm in ('l1', 'l2a'), 'the baseline prompt has no pre-existing channel'
    o, tot, over = out_of(arm), 0, 0
    for p in sorted(os.listdir(o)) if os.path.isdir(o) else []:
        d = o + p
        if not os.path.isdir(d):
            continue
        rows = []
        for f in R.agent_files(d):
            role = os.path.basename(f)[:-5]
            if role == 'mapper' or role.startswith('refuter'):
                continue
            r = R.jload(f) or {}
            js = R.parse_out(d, r, 'findings') or R.parse_out(d, r, 'ledger') or {}
            pre = [x for x in js.get('preexisting') or [] if isinstance(x, dict)]
            over += len(pre) > P2.PRE_MAX
            rows += [{**x, 'role': role} for x in pre[:P2.PRE_MAX]]
        R.jdump(rows, f'{d}/preexisting.json')
        tot += len(rows)
    print(json.dumps({'arm': arm, 'n_items': tot, 'agents_over_cap': over}))


# ---------------- dry run ----------------
GUARD_USD = {'l1': 7.49, 'l2a': 6.78}   # measured mean $/PR on the 4 guard PRs (l1 incl. mapper; l2a reuses the mapper)
GUARD_HUNKS_MEDIAN = None


def check():
    hv = json.load(open(HERE + 'VALIDATION-HASHES.json'))
    ch = [k for g in ('prereg', 'changed_files', 'new_files', 'arm_code_frozen') for k, v in hv[g].items()
          if sha(ROOT + k) != v and k not in ('mas-exec/USER-DECISIONS.md', 'mas-exec/exposure.json')]
    print('subscription only: no ANTHROPIC_* variable set')
    print('VALIDATION-HASHES:', 'clean' if not ch else f'CHANGED {ch}')
    dh = R.jload(HERE + 'review/DETECT-HASHES.json') or {}
    bad = [k for k, v in (dh.get('files') or {}).items() if sha(ROOT + k) != v]
    print('DETECT-HASHES (F2) files:', 'clean' if not bad else f'CHANGED {bad}')
    print('F3:', f3_status() or 'missing', '| diff', f3_check()[:6] if R.jload(F3_F) else '-')
    print('M4:', (R.jload(M4F) or {}).get('decision'), '| W_STOP', W_STOP, 'Q3', B.Q3_W, '| caps', CAP_USD)
    print('decisive commitment ok, n = 37:', len(decisive_check()) == 37, '| label counts (non-slice):', label_counts())
    s = R.jload(SET_F)
    if not s:
        print('set: step5-set.json missing (run order, prep, draw)')
        return 0
    ids = s['order']
    register(s)
    trees = sum(prepped(i) for i in ids)
    s0b = sum(os.path.exists(f'{S0_BASE}{i}/s0.json') for i in ids)
    s0l = sum(os.path.exists(f'{S0_L2A}{i}/.peer-ok') for i in ids)
    print(f"set: bugs {len(s['bugs'])} (fix items {sum(len(v['fixes']) for v in s['bugs'].values())}), clean {len(s['clean'])}, "
          f"reserves used {len(s['reserves_used'])} | trees {trees}/{len(ids)} | S0 base {s0b} | S0 l2a {s0l}")
    hn = []
    for i, h in sha_map(s).items():
        hn.append(reviewable(i, h)[1])
    hn.sort()
    print(f'non-test hunks per PR: median {statistics.median(hn)}, p90 {hn[int(0.9 * (len(hn) - 1))]}, max {hn[-1]}, > 60: {sum(x > 60 for x in hn)}')
    SA = import_sa()
    print('prompt shas: l1', sha(P1.__file__)[:12], 'l2a', sha(P2.__file__)[:12], 'mapper', R.msha(P1), R.msha(P2),
          'baseline', SA.PROMPT_SHA, '| judge system', sha_s(R.E.JUDGE)[:12], R.E.JUDGE_MODEL, R.E.JUDGE_EFFORT)
    q = Q.newest()
    print('quota:', q and {k: q[k] for k in ('W', 'H', 'status')}, '| arm rule:', B.rule_arm_start(q))
    for a in ARMS:
        print(f'arm {a}: done {sum(done(a, i) for i in ids)}/{len(ids)}, spend ${arm_usd(a)}, projected ${projected_usd(a)} (cap ${CAP_USD[a]})')
    n = len(ids)
    est = {'l1': GUARD_USD['l1'] * n, 'l2a': GUARD_USD['l2a'] * n, 'baseline': 0.8 * BASELINE_USD * n, 'judge+null+cand': 0.12 * 3 * 3 * 26,
           'fa_cap': 40.0}
    tot = sum(est.values())
    print('cost estimate $ (guard-PR rates; larger PRs cost more):', {k: round(v) for k, v in est.items()}, f'total ${tot:.0f} = '
          f'{tot / 15:.0f} % W at $15 per 1 % (range {tot / 18:.0f}-{tot / 12:.0f} %)')
    print(f'disk: {disk_free_gb():.1f} GB free on {DISK_PATH} (guard {DISK_MIN_GB} GB)', '| ok' if disk_free_gb() >= DISK_MIN_GB else '| BELOW GUARD: no container starts')
    print('DRY: python3 run_step5.py pairs --batch 3 --go --w-now W   (only after F3 is frozen; W_STOP', W_STOP, ')')
    return 0 if not ch and not bad else 1


if __name__ == '__main__':
    a = sys.argv[1:]
    cmd = a[0] if a else 'check'
    if '--w-now' in a:
        OPS['w_now'] = float(a[a.index('--w-now') + 1])
    if '--h-now' in a:
        OPS['h_now'] = float(a[a.index('--h-now') + 1])
    if '--cap' in a:
        OPS['cap'] = float(a[a.index('--cap') + 1])
    if '--in-batch' in a:
        IN_BATCH['on'] = True
    if cmd == 'check':
        sys.exit(check())
    elif cmd == 'order':
        order()
    elif cmd == 'draw':
        draw()
    elif cmd == 's0':
        s0_build(int(a[a.index('--parallel') + 1]) if '--parallel' in a else 3)
    elif cmd == 'leak':
        sys.exit(leak())
    elif cmd == 'hashes':
        write_hashes()
    elif cmd == 'freeze':
        freeze(a[a.index('--by') + 1])
    elif cmd == 'collect':
        collect(a[1])
    elif cmd in ('run', 'pairs'):
        par = int(a[a.index('--parallel') + 1]) if '--parallel' in a else 2
        only = a[a.index('--ids') + 1].split(',') if '--ids' in a else None
        if cmd == 'run':
            sys.exit(run(a[1], '--go' in a, par, only, '--exists-only' in a))
        keep = []
        for k in ('--w-now', '--h-now', '--parallel', '--cap'):
            if k in a:
                keep += [k, a[a.index(k) + 1]]
        sys.exit(pairs('--go' in a, int(a[a.index('--batch') + 1]) if '--batch' in a else 3, keep, '--exists-only' in a))
    else:
        print(__doc__)
