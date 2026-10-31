"""New test set runner for the FROZEN l3 (review/L3-FREEZE.json) and the FROZEN measurement (judge_l3.py -> judge_step5.py).
New file 2026-10-21. It changes no frozen file. It imports l3_run / judge_l3 / judge_step5 and replaces, in memory only:
  - the set source: l3_run.the_set / practice_prs / patch_run and judge_step5.the_set -> newset-run/newset-set.json
    (same format as step5-set.json: bugs {pr: {sha, fixes}}, clean [], order). The new set has no clean PRs.
  - the PR text of bug PRs that run.META does not have (run.pr_text) and the fix text data of the fix PRs
    (evaluate.fix_text = impact-pilot prep.fix_text: META title/body + FIXSHA diff): from newset/prmeta-new.json and the
    fix merge commits in newset/candidates.jsonl. Same code path and same text format as the practice set.
  - evaluate.package_of (null pairs) gets the merge sha of bug PRs that analysis.F does not have.
  - output dirs: newset-run/out-l3-<tag>/, newset-run/l3-judge/<tag>/, newset-run/step5-judge/ (content stays in newset-run/).
  - the total cap: only new-set spend counts (newset-run/out-l3-*/ agents + newset-run/l3-judge/spend.json), cap NS_TOTAL_CAP.
Pre-registration (review/NEWSET-ANALYSIS-PLAN.md, "Decision" 1-6):
  - PR order: sha256(SEED|pr), SEED "20261020-newset-A". Removal list (owner): newset-run/REMOVED.json, applied by build-set.
  - newset-run/FREEZE.json: sha256 of the l3 files, judge_l3.py, judge_step5.py, fa_verify.py, newset_run.py,
    newset_analysis.py, the plan, the set file, REMOVED.json, the null pairs, and the sorted PR ID list. Every paid command
    checks it (and L3-FREEZE.json, STEP5-HASHES.json) and stops on a mismatch.
  - Infra rule by code: an attempt is 'complete' (summary.json + alerts.json, no FAILED), 'quota' (quota stop; no attempt
    counted) or 'infra' (FAILED / no result). Max 2 re-runs (3 attempts); a re-run resumes from the stored stage outputs.
    The first complete attempt counts; a complete PR never runs again. Cap, OPEN-BUDGET and audit void are results.
  - Null control: judge_step5.null_pairs with seed SEED|null (fixed in newset-run/null-pairs.json). Flag at >= 2 null yes.
Subscription only (refuses ANTHROPIC_*). Paid commands need --go.
    python3 newset_run.py build-set                        -> $0: newset-run/newset-set.json (git read-only)
    python3 newset_run.py prep [--parallel N] [--min-free-gb G] [--prs a,b]   -> $0: prep.sh in run order (disk guard)
    python3 newset_run.py prep-status                      -> $0: ready / failed per PR (error type only)
    python3 newset_run.py null-pairs                       -> $0: newset-run/null-pairs.json
    python3 newset_run.py freeze --by NAME                 -> $0: newset-run/FREEZE.json (refused after the first paid call)
    python3 newset_run.py check                            -> $0: freeze check
    python3 newset_run.py run    --tag newset [--prs a,b] [--parallel N] [--go]   -> l3 (PAID with --go; else stops at NeedGo)
    python3 newset_run.py status --tag newset              -> $0
    python3 newset_run.py plan   --tag newset|newsetdiag   -> $0: judge items (cached / todo)
    python3 newset_run.py judge  --tag newset|newsetdiag --go   -> PAID frozen judge (batches of <= judge_l3.JUDGE_CAP)
    python3 newset_run.py null   --tag newset --go         -> PAID frozen judge null control
    python3 newset_run.py diag-make --tag newset           -> $0: newset-run/out-l3-newsetdiag (all ideas, as l3_diag_ideas)
    python3 newset_run.py report --tag newset              -> $0: judge_l3 report + newset_analysis.py
    python3 tests_newset.py                                -> unit tests ($0)"""
import hashlib, json, os, re, shutil, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
ROOT = os.path.dirname(HERE.rstrip('/')) + '/'
NS = ROOT + 'newset/'
NR = HERE + 'newset-run/'
_bad = sorted(k for k in os.environ if k.startswith('ANTHROPIC_'))
if _bad:
    raise SystemExit(f'newset_run.py: subscription only; unset {_bad}')

SEED = '20261020-newset-A'
NULL_SEED_NS = SEED + '|null'
SET_F, FREEZE_F, REMOVED_F = NR + 'newset-set.json', NR + 'FREEZE.json', NR + 'REMOVED.json'
NULL_F, ATT_F = NR + 'null-pairs.json', NR + 'attempts.json'
PLAN_F = HERE + 'review/NEWSET-ANALYSIS-PLAN.md'
GIT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/bench-work/n8n-history'
FEATURES = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-defect-backtest/data/features.json'
MX = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/ci-work/mx/'
TAGS = ('newset', 'newsetdiag')
MAX_ATTEMPTS = 3            # first attempt + max 2 re-runs (plan Decision 4)
NULL_FLAG = 2               # plan Decision 5: flag at >= 2 null "yes"
NS_W_STOP = 0.98
NS_TOTAL_CAP = 340.0        # new-set spend only (l3 agents + judge); coordinator may lower with --cap
FROZEN_EXTRA = ('judge_step5.py', 'fa_verify.py')
OWN = ('newset_run.py', 'newset_analysis.py')

sha_s = lambda s: hashlib.sha256(s.encode()).hexdigest()
order_key = lambda pr: sha_s(f'{SEED}|{pr}')


def sha_f(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def jload(p, default=None):
    try:
        return json.load(open(p)) if os.path.exists(p) else default
    except json.JSONDecodeError:
        return default


def jdump(o, p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    t = f'{p}.tmp{threading.get_ident()}'
    with open(t, 'w') as fh:
        json.dump(o, fh, indent=1)
    os.replace(t, p)


def git(*a):
    return subprocess.run(['git', '-C', GIT, *a], capture_output=True, text=True).stdout


def log(msg, f='run.log'):
    os.makedirs(NR + 'logs', exist_ok=True)
    line = f"{time.strftime('%F %T')} {msg}"
    print(line, flush=True)
    with open(NR + 'logs/' + f, 'a') as fh:
        fh.write(line + '\n')


# ---------------- set ----------------
def removed():
    r = jload(REMOVED_F)
    assert isinstance(r, dict) and isinstance(r.get('removed'), list), f'{REMOVED_F} missing or bad'
    return sorted({str(x['pr'] if isinstance(x, dict) else x) for x in r['removed']}, key=int)


def master_shas():
    """{pr: [sha]} of first-parent commits on origin/master with '(#pr)' at the end of the subject (squash merges)."""
    out = {}
    for l in git('log', '--first-parent', 'origin/master', '--format=%H %s', '--since=2026-05-01').splitlines():
        h, _, s = l.partition(' ')
        m = re.search(r'\(#(\d+)\)\s*$', s)
        if m:
            out.setdefault(m.group(1), []).append(h)
    return out


def build_set():
    """Same format and rules as run_step5.draw: bugs {pr: {sha: merge sha, fixes: sorted fixes that v3 attributes to pr}},
    clean [], order, sha_bugs / sha_fix_items / sha_order (same hash forms). Order = sha256(SEED|pr)."""
    src = NS + 'SET.json'
    want = open(NS + 'SET.sha256').read().split()[0] if os.path.exists(NS + 'SET.sha256') else None
    assert want is None or want == sha_f(src), 'newset/SET.json differs from SET.sha256'
    S = json.load(open(src))
    rm = removed()
    ms = master_shas()
    feat = jload(FEATURES, {}) or {}
    cand, fixsha = {}, {}
    for l in open(NS + 'candidates.jsonl'):
        r = json.loads(l)
        fixsha[str(r['fix_pr'])] = r['merge_commit']
        for c in r.get('candidates') or []:
            cand.setdefault(str(c['pr']), set()).add(c['sha'])
    bugs, problems, fx_sha = {}, [], {}
    for b in S['bugs']:
        pr = str(b['bug_pr'])
        g = ms.get(pr) or []
        if len(g) != 1:
            problems.append(f'{pr}: {len(g)} master commits')
            continue
        s = g[0]
        if cand.get(pr) and cand[pr] != {s}:
            problems.append(f'{pr}: candidate sha differs')
        if (feat.get(pr) or {}).get('sha') not in (None, s):
            problems.append(f'{pr}: features sha differs')
        if not git('rev-parse', '--verify', '--quiet', f'{s}^').strip():
            problems.append(f'{pr}: no parent commit')
        fixes = sorted(str(f) for f in b['fix_prs'])
        for f in fixes:
            assert fixsha.get(f), f'fix {f}: no merge commit in candidates.jsonl'
            fx_sha[f] = fixsha[f]
        if pr in rm:
            continue
        bugs[pr] = {'sha': s, 'fixes': fixes}
    assert not problems, problems
    order = sorted(bugs, key=order_key)
    out = {'seed': SEED, 'rule': 'bug PR = SET.json bug_pr minus REMOVED.json; sha = squash merge commit on origin/master; '
           'fixes = SET.json fix_prs (v3 attribution); order = sha256(seed|pr)', 'source': 'newset/SET.json',
           'source_sha256': sha_f(src), 'removed': rm, 'removed_sha256': sha_f(REMOVED_F),
           'bugs': {p: bugs[p] for p in order}, 'clean': [], 'order': order, 'fix_sha': dict(sorted(fx_sha.items(), key=lambda x: int(x[0]))),
           'sha_bugs': sha_s('\n'.join(sorted(bugs, key=int))), 'sha_clean': sha_s(''),
           'sha_fix_items': sha_s('\n'.join(sorted(f'{p}<-{f}' for p in bugs for f in bugs[p]['fixes']))),
           'sha_order': sha_s('\n'.join(order)), 'date': time.strftime('%F %T')}
    old = jload(SET_F)
    if old and {k: old.get(k) for k in ('bugs', 'order', 'removed')} == {k: out[k] for k in ('bugs', 'order', 'removed')}:
        print(json.dumps({'unchanged': True, 'bugs': len(bugs), 'removed': len(rm)}))
        return old
    if old and paid_outputs():
        raise SystemExit('paid outputs exist; the set can no longer change')
    jdump(out, SET_F)
    print(json.dumps({'bugs': len(bugs), 'fix_items': sum(len(v['fixes']) for v in bugs.values()), 'removed': len(rm),
                      'sha_order': out['sha_order'][:16]}))
    return out


def load_set():
    s = jload(SET_F)
    assert s, 'run build-set first'
    assert s['removed'] == removed(), 'REMOVED.json changed after build-set: run build-set (and freeze) again'
    return s


# ---------------- tree prep ($0; prep.sh unchanged) ----------------
def prepped(pr):
    return all(os.path.exists(f'{MX}{pr}/{s}/.prep-ok') for s in ('repo', 'base'))


def free_gb(path=MX):
    return shutil.disk_usage(path).free / 1e9


def prep(prs, parallel, min_free):
    s = load_set()
    prs = prs or s['order']
    lk = threading.Lock()

    def one(pr):
        if prepped(pr):
            log(f'{pr} already prepped', 'prep.log')
            return
        with lk:
            fg = free_gb()
            if fg < min_free:
                log(f'{pr} NOT STARTED: disk free {fg:.1f} GB < {min_free} GB', 'prep.log')
                return
            log(f'{pr} start (free {fg:.1f} GB)', 'prep.log')
        p = subprocess.run([HERE + 'prep.sh', pr, s['bugs'][pr]['sha']], capture_output=True, text=True)
        for l in (p.stdout + p.stderr).strip().splitlines()[-4:]:
            log(f'{pr} {l[:200]}', 'prep.log')
        log(f'{pr} done ready={prepped(pr)} (free {free_gb():.1f} GB)', 'prep.log')
    with ThreadPoolExecutor(parallel) as ex:
        list(ex.map(one, prs))
    log(f'PREP BATCH DONE ready {sum(prepped(p) for p in s["order"])}/{len(s["order"])}', 'prep.log')


def prep_status():
    s = load_set()
    rows = {}
    for pr in s['order']:
        st = {}
        for side in ('repo', 'base'):
            lg = f'{MX}{pr}/prep-{side}.log'
            txt = open(lg, errors='replace').read() if os.path.exists(lg) else ''
            rc = dict(re.findall(r'(install_rc|build_rc|sqlite_rc)=(\d+)', txt))
            st[side] = {'ok': os.path.exists(f'{MX}{pr}/{side}/.prep-ok'), **rc}
        if prepped(pr):
            kind = 'ready' + ('' if all(st[x].get('build_rc') == '0' for x in st) else ' (build_rc != 0)')
        elif not os.path.isdir(f'{MX}{pr}'):
            kind = 'not started'
        elif any(st[x].get('install_rc') not in (None, '0') for x in st):
            kind = 'failed: install_rc ' + ','.join(f"{x}={st[x].get('install_rc')}" for x in st)
        else:
            kind = 'incomplete (running or stopped)'
        rows[pr] = kind
    cnt = {}
    for v in rows.values():
        cnt[v] = cnt.get(v, 0) + 1
    print(json.dumps({'counts': cnt, 'per_pr': rows}, indent=1))
    return rows


# ---------------- freeze ----------------
def l3_files():
    return sorted((jload(HERE + 'review/L3-FREEZE.json') or {})['sha256'])


def freeze_files():
    fs = {f: HERE + f for f in l3_files() + list(FROZEN_EXTRA) + list(OWN)}
    fs['review/NEWSET-ANALYSIS-PLAN.md'] = PLAN_F
    fs['newset-run/newset-set.json'] = SET_F
    fs['newset-run/REMOVED.json'] = REMOVED_F
    fs['newset-run/null-pairs.json'] = NULL_F
    return fs


def paid_outputs():
    """Any agent output of a new-set l3 run or any new-set judge result (paid)."""
    import glob
    return bool(glob.glob(NR + 'out-l3-*/*/agents/*.json') or glob.glob(NR + 'step5-judge/*.json'))


def freeze(by):
    if paid_outputs():
        raise SystemExit('paid outputs exist; the freeze is fixed')
    s = load_set()
    assert os.path.exists(NULL_F), 'run null-pairs first'
    nf = jload(NULL_F)
    assert nf.get('sha_order') == s['sha_order'], 'null pairs are from another set; run null-pairs again'
    ids = sorted(s['bugs'], key=int)
    out = {'status': 'frozen', 'by': by, 'date': time.strftime('%F %T'), 'seed': SEED,
           'sha256': {k: sha_f(p) for k, p in freeze_files().items()},
           'pr_ids': ids, 'n_prs': len(ids), 'pr_ids_sha256': sha_s('\n'.join(ids)), 'removed': s['removed'],
           'order_sha256': s['sha_order'], 'note': 'plan Decision 2; re-freeze is possible only before the first paid call'}
    jdump(out, FREEZE_F)
    print(json.dumps({k: out[k] for k in ('status', 'n_prs', 'pr_ids_sha256', 'date')}))


def check_freeze(verbose=True):
    """[] if all equal, else the list of problems."""
    bad = []
    fz = jload(FREEZE_F)
    if not fz:
        return ['no newset-run/FREEZE.json']
    for k, p in freeze_files().items():
        if not os.path.exists(p):
            bad.append(f'{k}: missing')
        elif fz['sha256'].get(k) != sha_f(p):
            bad.append(f'{k}: hash differs')
    for k in set(fz['sha256']) - set(freeze_files()):
        bad.append(f'{k}: in FREEZE.json, not checked')
    l3 = (jload(HERE + 'review/L3-FREEZE.json') or {}).get('sha256') or {}
    for f, h in l3.items():
        if sha_f(HERE + f) != h:
            bad.append(f'{f}: differs from L3-FREEZE.json')
    st = ((jload(HERE + 'review/STEP5-HASHES.json') or {}).get('state') or {}).get('files') or {}
    for f in FROZEN_EXTRA + ('run.py', 'sandbox.py', 'prompts_fa.py', 'fa_items.py', 'api_proxy.py'):
        if st.get(f'mas-exec/{f}') != sha_f(HERE + f):
            bad.append(f'{f}: differs from STEP5-HASHES.json')
    try:
        s = load_set()
        ids = sorted(s['bugs'], key=int)
        if ids != fz.get('pr_ids') or sha_s('\n'.join(ids)) != fz.get('pr_ids_sha256'):
            bad.append('PR ID list differs')
        if s['sha_order'] != fz.get('order_sha256'):
            bad.append('order differs')
    except AssertionError as e:
        bad.append(f'set: {e}')
    if verbose:
        print(json.dumps({'freeze_ok': not bad, 'problems': bad}))
    return bad


def require_freeze():
    bad = check_freeze(False)
    if bad:
        raise SystemExit(f'freeze check failed (no paid call): {bad}')


# ---------------- install: in-memory patches of the frozen modules ----------------
_INST = {}


def ns_meta():
    return jload(NS + 'prmeta-new.json', {}) or {}


def install(tag='newset'):
    """Import l3_run, judge_l3 (with --tag), judge_step5 and patch the set source, texts, dirs and caps (memory only)."""
    assert tag in TAGS, f'--tag one of {TAGS}'
    if _INST.get('tag'):
        assert _INST['tag'] == tag, 'install once per process'
        return _INST
    S = load_set()
    os.environ['FA_OUT_DIR'] = NR + f'l3-judge/{tag}/fa/out'   # before fa_verify is imported (judge_l3 sets the same)
    sys.path.insert(0, HERE)
    import l3_run as L3
    argv = sys.argv
    sys.argv = ['judge_l3.py', '--tag', tag]
    try:
        import judge_l3 as JL
    finally:
        sys.argv = argv
    J, R = JL.J, L3.R
    E = R.E
    prep_mod, ana = sys.modules['prep'], sys.modules['analysis']
    meta = ns_meta()

    # owner 2026-10-22 "start now ... its okay": weekly stop raised for the new-set run only (W was 0.86 before the
    # reset); a quota stop does not count as an attempt, the run resumes after the reset
    L3.W_STOP = NS_W_STOP
    # set source (l3)
    L3.the_set = lambda: S
    L3.practice_prs = lambda: (list(S['bugs']), [])

    def patch_run():
        for pr, b in S['bugs'].items():
            assert R.SPL['sha'].get(pr, b['sha']) == b['sha']
            R.SPL['sha'][pr] = b['sha']; R.DEV.add(pr); R.ALLOWED.add(pr)
            if pr not in R.META and pr in meta:   # run.pr_text: title + body (same fields as the practice set)
                R.META[pr] = {'title': meta[pr].get('title', ''), 'body': meta[pr].get('body') or ''}
    L3.patch_run = patch_run

    def out_dir(t):
        assert re.fullmatch(r'[a-z0-9]+', t), 'tag: [a-z0-9]+'
        return NR + f'out-l3-{t}/'
    L3.out_dir = out_dir

    # total cap: new-set spend only
    ledger = NR + 'l3-judge/spend.json'

    def total_spent():
        import glob
        tot = sum(L3.agent_spent(d.rstrip('/'), include_old=True) for d in glob.glob(NR + 'out-l3-*/*/'))
        return round(tot + sum((jload(ledger, {}) or {}).values()), 2)
    L3.total_spent = total_spent
    L3.TOTAL_CAP = NS_TOTAL_CAP

    # judge side (judge_l3 module globals are read at call time)
    JL.JDIR = NR + f'l3-judge/{tag}/'
    JL.OUT = NR + f'out-l3-{tag}/'
    JL.LEDGER = ledger
    JL.PRS[:] = list(S['order'])
    J.the_set = lambda root=None: S
    J.JD = NR + 'step5-judge/'
    J.NULL_SEED = NULL_SEED_NS
    _rl = J.run_level

    def run_level(arm, level, go, null=False, root=None, **kw):
        return _rl(arm, level, go, null=null, root=NR, **kw)
    J.run_level = run_level

    # fix text (evaluate.fix_text = prep.fix_text: META title/body, FIXSHA diff) and package_of (analysis.F sha)
    for fx, fs in S['fix_sha'].items():
        if fx not in prep_mod.META:
            prep_mod.META[fx] = {'title': (meta.get(fx) or {}).get('title', ''), 'body': (meta.get(fx) or {}).get('body') or ''}
        prep_mod.FIXSHA.setdefault(fx, fs)
    for pr, b in S['bugs'].items():
        if pr not in ana.F:
            ana.F[pr] = {'sha': b['sha']}
    patch_run()
    _INST.update({'tag': tag, 'S': S, 'L3': L3, 'JL': JL, 'J': J, 'R': R, 'E': E})
    return _INST


# ---------------- l3 run with the infra rule ----------------
def pr_result(L3, tag, pr):
    d = L3.out_dir(tag) + pr
    if os.path.exists(f'{d}/summary.json') and os.path.exists(f'{d}/alerts.json') and not os.path.exists(f'{d}/FAILED'):
        return 'complete'
    return 'incomplete'


def failed_type(d):
    if not os.path.exists(f'{d}/FAILED'):
        return 'no result'
    lines = [l for l in open(f'{d}/FAILED', errors='replace').read().strip().splitlines() if l.strip()]
    m = re.match(r'^([\w.]+(?:Error|Exception|Exit|Interrupt)?)\b', lines[-1]) if lines else None
    return m.group(1) if m else 'error'


def attempts():
    return jload(ATT_F, {}) or {}


def classify_attempts(att):
    """Per PR: complete / infra-final (>= MAX_ATTEMPTS infra attempts) / open (may run). Quota attempts are not counted."""
    out = {}
    for pr, rows in att.items():
        if any(r['result'] == 'complete' for r in rows):
            out[pr] = 'complete'
        elif sum(r['result'] == 'infra' for r in rows) >= MAX_ATTEMPTS:
            out[pr] = 'infra-final'
        else:
            out[pr] = 'open'
    return out


def may_run(att, pr):
    return classify_attempts({pr: att.get(pr, [])}).get(pr, 'open') == 'open'


def run(prs, tag, parallel, go):
    I = install(tag)
    L3, R, S = I['L3'], I['R'], I['S']
    assert tag == 'newset', 'run: --tag newset'
    prs = prs or list(S['order'])
    assert all(p in S['bugs'] for p in prs), 'PRs must be in the new set'
    prs = sorted(prs, key=order_key)   # plan Decision 3
    if go:
        require_freeze()
        L3.GO['on'] = True
    lk = threading.Lock()
    orig_safe = L3.safe_review

    def safe_review(pr, t, from_stage):
        d = L3.out_dir(t) + pr
        if go:
            with lk:
                att = attempts()
                if not may_run(att, pr):
                    log(f'{pr} skip ({classify_attempts({pr: att[pr]})[pr]})')
                    return None
        t0 = time.time()
        r = orig_safe(pr, t, from_stage)
        res = pr_result(L3, t, pr)
        if res != 'complete':
            res = 'quota' if R.QUOTA_STOP.is_set() else ('needgo' if not go else 'infra')
        row = {'start': time.strftime('%F %T', time.localtime(t0)), 'end': time.strftime('%F %T'), 'result': res}
        if res == 'infra':
            row['error_type'] = failed_type(d)
        if go:
            with lk:
                att = attempts()
                att.setdefault(pr, []).append(row)
                jdump(att, ATT_F)
        log(f'{pr} attempt result {res}' + (f" ({row['error_type']})" if res == 'infra' else ''))
        return r
    L3.safe_review = safe_review
    for k in range(MAX_ATTEMPTS):
        todo = [p for p in prs if pr_result(L3, tag, p) != 'complete' and (not go or may_run(attempts(), p))]
        if not todo:
            break
        log(f'pass {k + 1}: {len(todo)} PRs (go={go})')
        try:
            L3.run_many(todo, tag, None, parallel)
        except SystemExit as e:
            log(f'run_many stop (exit {e.code}); quota stop = {R.QUOTA_STOP.is_set()}')
            break
        if not go or R.QUOTA_STOP.is_set():
            break
    st = classify_attempts(attempts())
    rest = [p for p in S['order'] if pr_result(L3, tag, p) != 'complete' and st.get(p) != 'infra-final']
    print(json.dumps({'complete': sum(pr_result(L3, tag, p) == 'complete' for p in S['order']),
                      'infra_final': sorted(p for p, v in st.items() if v == 'infra-final'), 'not_complete': rest,
                      'spent_newset': L3.total_spent()}))


def status(tag):
    I = install(tag)
    L3 = I['L3']
    att = classify_attempts(attempts())
    for pr in I['S']['order']:
        d = L3.out_dir(tag) + pr
        s = jload(d + '/summary.json')
        if pr_result(L3, tag, pr) == 'complete':
            print(pr, json.dumps({k: s.get(k) for k in ('usd', 'n_ideas', 'n_shown', 'n_shown_test', 'n_shown_trace')}))
        else:
            print(pr, 'FAILED' if os.path.exists(d + '/FAILED') else 'incomplete' if os.path.isdir(d) else 'not run',
                  att.get(pr, ''))
    print(json.dumps({'spent_newset': L3.total_spent()}))


# ---------------- judge ----------------
def judge_batches(JL, J, prs):
    """Split the PRs so that each judge call stays under judge_l3.JUDGE_CAP (todo x $0.10)."""
    cache = (J.jload(J.JD + 'cache.json', {}) or {}).get('main', {})
    per, items = J.build_items(JL.ARM, JL.LEVEL)
    todo_by = {}
    for it in items:
        if J.sha16(it['prompt']) not in cache:
            todo_by[it['pr']] = todo_by.get(it['pr'], 0) + 1
    lim = int(JL.JUDGE_CAP / 0.10 + 1e-9)
    batches, cur, n = [], [], 0
    for pr in prs:
        k = todo_by.get(pr, 0)
        if cur and n + k > lim:
            batches.append(cur)
            cur, n = [], 0
        cur.append(pr)
        n += k
    if cur:
        batches.append(cur)
    return batches, sum(todo_by.values())


def judge_cmd(tag, go, null=False):
    I = install(tag)
    JL, J, S = I['JL'], I['J'], I['S']
    prs = list(S['order'])
    if not go:
        JL.PRS[:] = prs
        JL.judge(False)
        if os.path.exists(NULL_F):
            J.run_level(JL.ARM, JL.LEVEL, False, null=True)
        b, n = judge_batches(JL, J, prs)
        print(json.dumps({'judge_todo': n, 'batches': len(b), 'est_usd': round(n * 0.10, 2)}))
        return
    require_freeze()
    if null:
        assert tag == 'newset'
        nf = jload(NULL_F)
        got = {p: list(v) for p, v in J.null_pairs(S).items()}
        assert got == nf['pairs'], 'null pairs differ from newset-run/null-pairs.json'
        JL.PRS[:] = prs
        stop = JL.guard(len(prs) * 0.10)
        if stop:
            raise SystemExit(stop)
        r = J.run_level(JL.ARM, JL.LEVEL, True, null=True)
        JL.ledger_add(f'null-{tag}', r['usd_new'] if r else 0)
        yes = sum(v['grade'] == 2 for v in (r or {}).get('per', {}).values())
        print(json.dumps({'null_yes_prs': yes, 'flag': yes >= NULL_FLAG, 'usd_new': (r or {}).get('usd_new')}))
        return
    batches, n = judge_batches(JL, J, prs)
    log(f'judge {tag}: {n} todo items in {len(batches)} batches')
    for b in batches:
        JL.PRS[:] = b
        JL.judge(True)
    JL.PRS[:] = prs
    if len(batches) > 1:   # all answers are cached now: 0 new calls; writes one result file with all PRs
        JL.judge(True)


def null_pairs_cmd():
    I = install('newset')
    J, S = I['J'], I['S']
    pairs = {p: list(v) for p, v in J.null_pairs(S).items()}
    jdump({'seed': NULL_SEED_NS, 'rule': 'judge_step5.null_pairs (evaluate.null_judge semantics) with seed SEED|null',
           'sha_order': S['sha_order'], 'pairs': pairs}, NULL_F)
    print(json.dumps({'pairs': len(pairs), 'same_package': None}))


def diag_make(tag):
    """As l3_diag_ideas.py make: all merged ideas (p2) of the bug PRs as alerts, for the frozen judge (tag newsetdiag)."""
    I = install(tag)
    L3, S = I['L3'], I['S']
    src, dst = L3.out_dir(tag), L3.out_dir(tag + 'diag')
    n = 0
    for pr in S['order']:
        if pr_result(L3, tag, pr) != 'complete':
            continue
        p2 = jload(f'{src}{pr}/p2.json') or {'ideas': []}
        al = [L3.alert_of(it, 'idea', it.get('impact')) for it in p2['ideas']]
        jdump(al, f'{dst}{pr}/alerts.json')
        jdump({'pr': pr, 'usd': 0, 'diag': True}, f'{dst}{pr}/summary.json')
        n += 1
    print(json.dumps({'diag_prs': n}))


def report(tag):
    I = install(tag)
    I['JL'].PRS[:] = list(I['S']['order'])
    I['JL'].report()
    import newset_analysis as NA
    NA.main(['--newset'])


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
    cmd = a[0] if a else ''
    tag = opt('--tag', 'newset')
    prs = [p for p in (opt('--prs') or '').split(',') if p]
    if opt('--cap'):
        NS_TOTAL_CAP = min(NS_TOTAL_CAP, float(opt('--cap')))   # may only lower
    if cmd == 'build-set':
        build_set()
    elif cmd == 'prep':
        prep(prs, int(opt('--parallel', '2')), float(opt('--min-free-gb', '4')))
    elif cmd == 'prep-status':
        prep_status()
    elif cmd == 'null-pairs':
        null_pairs_cmd()
    elif cmd == 'freeze':
        freeze(opt('--by') or (_ for _ in ()).throw(SystemExit('freeze needs --by NAME')))
    elif cmd == 'check':
        check_freeze()
    elif cmd == 'run':
        run(prs, tag, int(opt('--parallel', '1')), '--go' in a)
    elif cmd == 'status':
        status(tag)
    elif cmd == 'plan':
        judge_cmd(tag, False)
    elif cmd == 'judge':
        if '--go' not in a:
            raise SystemExit('judge is paid: add --go')
        judge_cmd(tag, True)
    elif cmd == 'null':
        if '--go' not in a:
            raise SystemExit('null is paid: add --go')
        judge_cmd(tag, True, null=True)
    elif cmd == 'diag-make':
        diag_make(tag)
    elif cmd == 'report':
        report(tag)
    else:
        print(__doc__)
