"""Fresh runner for l3.1: copy of fresh_run.py that runs l3.1 (l3v1.py + prompts_l3v1.py) instead of l3 on the newset2
bug PRs. New file 2026-10-26. It changes no frozen file. Differences from fresh_run.py:
  - run dir newset2-run-v1/ (own set file, null pairs, freeze, attempts, outputs, judge files)
  - the removal list is the one of the l3 fresh run (newset2-run/REMOVED.json, same owner label check), so both runs use
    the same PRs in the same order (same seed)
  - N.install first imports l3v1 (in-memory switch of l3_run to l3.1), after FA_OUT_DIR is set as newset_run.install does
  - the freeze hashes the l3 files of review/L3-FREEZE.json AND the l3.1 files (l3v1.py, prompts_l3v1.py, tests_l3v1.py)
    AND this file; judge_l3.py, judge_step5.py and the hit rule are the frozen ones (unchanged)
    python3 fresh_run_v1.py plan           -> $0: prints the configuration and the current hashes; writes no file
    python3 fresh_run_v1.py build-set      -> $0: newset2-run-v1/newset-set.json (+ leakage check)
    python3 fresh_run_v1.py null-pairs     -> $0
    python3 fresh_run_v1.py freeze --by NAME -> $0 (refused after the first paid call)
    python3 fresh_run_v1.py check          -> $0
    python3 fresh_run_v1.py go [--batch N] [--parallel P] [--go]   -> PAID with --go: prep a batch, run l3.1, delete its trees
    python3 fresh_run_v1.py status         -> $0
    python3 fresh_run_v1.py all-make       -> $0: out-l3-newsetall/<pr>/alerts.json (+summary.json) from alerts-all.json
    python3 fresh_run_v1.py judge [--tag newset|newsetall] --go | null --go   -> PAID frozen judge / null control
    python3 fresh_run_v1.py report         -> $0: newset2-run-v1/analysis.json (frozen analysis; + CAPPED/SPOT-MERGED buckets)
    python3 fresh_run_v1.py report-v1      -> $0: newset2-run-v1/report-v1.json: PRIMARY all-alerts hits k of n (Clopper-
                                              Pearson), SECONDARY top-3 hits (judged with the merge text; and $0 from the
                                              all-alerts judge: own iid / with merged_iids), comments per PR, loss buckets
Decision rule (pre-registered, DESIGN-L3V1.md): primary = all-alerts hits; secondary = top-3 hits and comments per PR."""
import json, os, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
import newset_run as N

N.NS = N.ROOT + 'newset2/'
N.NR = HERE + 'newset2-run-v1/'
N.SEED = '20261025-newset2'
N.NULL_SEED_NS = N.SEED + '|null'
N.order_key = lambda pr: N.sha_s(f'{N.SEED}|{pr}')
N.SET_F, N.FREEZE_F = N.NR + 'newset-set.json', N.NR + 'FREEZE.json'
N.REMOVED_F = HERE + 'newset2-run/REMOVED.json'   # same owner removal list as the l3 fresh run (read only)
N.NULL_F, N.ATT_F, N.PLAN_F = N.NR + 'null-pairs.json', N.NR + 'attempts.json', N.NS + 'PLAN.md'
N.NS_TOTAL_CAP = 340.0   # 24 PRs x l3.1 + two judge passes (newset = top 3 shown, newsetall = all alerts) + null
N.NS_W_STOP = 0.78
N.OWN = ('newset_run.py', 'newset_analysis.py', 'fresh_run_v1.py')
V1_FILES = ('l3v1.py', 'prompts_l3v1.py', 'tests_l3v1.py')
N.TAGS = ('newset', 'newsetdiag', 'newsetall')   # newsetall: all alerts before the C4 cap (PRIMARY number)
ALL_TAG = 'newsetall'
ALSO = 'Also at this spot:'

_l3_files = N.l3_files


def l3_files():
    return sorted(set(_l3_files()) | set(V1_FILES))


N.l3_files = l3_files

_install = N.install


def install(tag='newset'):
    """l3.1 switch, then the normal newset_run.install (which imports the already patched l3_run module)."""
    if not N._INST.get('tag'):
        os.environ['FA_OUT_DIR'] = N.NR + f'l3-judge/{tag}/fa/out'   # same value newset_run.install sets, before fa_verify
        import l3v1   # noqa: F401  (patches l3_run in memory)
    I = _install(tag)
    assert getattr(I['L3'], 'VERSION', None) == 'l3.1', 'l3_run is not switched to l3.1'
    return I


N.install = install


def freeze_files():
    fs = {f: HERE + f for f in N.l3_files() + list(N.FROZEN_EXTRA) + list(N.OWN)}
    fs['newset2/PLAN.md'] = N.PLAN_F
    fs['newset2-run-v1/newset-set.json'] = N.SET_F
    fs['newset2-run/REMOVED.json'] = N.REMOVED_F
    fs['newset2-run-v1/null-pairs.json'] = N.NULL_F
    return fs


N.freeze_files = freeze_files


def build_set():
    os.makedirs(N.NR, exist_ok=True)
    assert os.path.exists(N.REMOVED_F), 'newset2-run/REMOVED.json (label check of the l3 fresh run) is missing'
    N.build_set()
    s = N.load_set()
    leak = [f'{p}:{f}' for p, b in s['bugs'].items() for f in b['fixes']
            if subprocess.run(['git', '-C', N.GIT, 'merge-base', '--is-ancestor', s['fix_sha'][f], b['sha']]).returncode == 0]
    assert not leak, f'fix commit inside a bug tree: {leak}'
    print(json.dumps({'prs': len(s['bugs']), 'leak_check': 'no fix commit is an ancestor of its bug commit'}))


def drop_tree(pr):
    d = f'{N.MX}{pr}'
    if os.path.isdir(d):
        for side in ('repo', 'base'):
            shutil.rmtree(f'{d}/{side}', ignore_errors=True)
        N.log(f'{pr} trees deleted (free {N.free_gb():.1f} GB)', 'go.log')


def go(batch, parallel, paid):
    """Same as fresh_run.go: batches in set order, prep (parallel 2, disk guard 12 GB), run l3.1, delete trees of done PRs."""
    s = N.load_set()
    I = N.install('newset')
    L3 = I['L3']
    for p in s['order']:   # a tree from an earlier phase must not be reused (prep.sh trusts .prep-ok)
        assert not os.path.exists(f'{N.MX}{p}/repo/.prep-ok') or N.pr_result(L3, 'newset', p) == 'complete', \
            f'{N.MX}{p}: old tree; delete it first'
    orig = L3.safe_review   # N.run wraps safe_review on each call: put the original back, so one attempt = one row
    for i in range(0, len(s['order']), batch):
        b = s['order'][i:i + batch]
        todo = [p for p in b if N.pr_result(L3, 'newset', p) != 'complete' and N.may_run(N.attempts(), p)]
        if todo:
            N.log(f'batch {i // batch + 1}: prep {todo}', 'go.log')
            N.prep(todo, 2, 12.0)
            ready = [p for p in todo if N.prepped(p)]
            N.log(f'batch {i // batch + 1}: run {ready} (not ready: {sorted(set(todo) - set(ready))})', 'go.log')
            if ready:
                try:
                    N.run(ready, 'newset', parallel, paid)
                finally:
                    L3.safe_review = orig
            if L3.R.QUOTA_STOP.is_set() or not paid:
                N.log('stop: quota stop or no --go', 'go.log')
                return
        for p in b:
            if N.pr_result(L3, 'newset', p) == 'complete' or N.classify_attempts(N.attempts()).get(p) == 'infra-final' \
                    or not N.prepped(p):
                drop_tree(p)
    N.log('GO DONE', 'go.log')


def all_make(tag='newset'):
    """Copy of newset_run.diag_make for the l3.1 all-alerts tag: out-l3-newsetall/<pr>/alerts.json = alerts-all.json of
    the l3.1 run (all alerts after the l3 show rule, before C4). No "Also at this spot" text reaches this judge input."""
    I = N.install(tag)
    L3, S = I['L3'], I['S']
    src, dst = L3.out_dir(tag), L3.out_dir(ALL_TAG)
    n = 0
    for pr in S['order']:
        if N.pr_result(L3, tag, pr) != 'complete':
            continue
        al = N.jload(f'{src}{pr}/alerts-all.json')
        assert al is not None, f'{pr}: no alerts-all.json (not an l3.1 run)'
        al = [dict(a, problem=a['problem'].split(' ' + ALSO)[0]) for a in al]   # guard; alerts-all has no merge text
        N.jdump(al, f'{dst}{pr}/alerts.json')
        N.jdump({'pr': pr, 'usd': 0, 'all_alerts': True}, f'{dst}{pr}/summary.json')
        n += 1
    print(json.dumps({'all_prs': n}))


def patch_analysis(NA):
    """Loss buckets for the C4 states (memory only): CAPPED and SPOT-MERGED, ranked after merge and before shown."""
    if 'capped' in NA.STAGE_RANK:
        return
    _so = NA.stage_of
    NA.STAGE_RANK[:] = [s for s in NA.STAGE_RANK if s != 'shown'] + ['spot-merged', 'capped', 'shown']

    def stage_of(state):
        last = str(state or '').split(' / ')[-1]
        if last.startswith('CAPPED'):
            return 'capped'
        if last.startswith('SPOT-MERGED'):
            return 'spot-merged'
        return _so(state)
    NA.stage_of = stage_of


def report_v1(judge_dir=None, out_dir=None):
    """$0. Reads the frozen judge results of both tags and the l3.1 outputs; writes newset2-run-v1/report-v1.json."""
    import newset_analysis as NA
    jd = judge_dir or N.NR + 'step5-judge/'
    od = out_dir or N.NR
    per = lambda t: (N.jload(f'{jd}l3-l3{t}.json') or {}).get('per') or {}
    pa, pt = per(ALL_TAG), per('newset')
    prs = sorted(set(pa) | set(pt), key=int)
    g2 = lambda rec: any(v.get('grade') == 2 for v in (rec.get('fixes') or {}).values())
    g1 = lambda rec: not g2(rec) and any(v.get('grade') == 1 for v in (rec.get('fixes') or {}).values())
    res = {'n_prs': len(prs), 'judge': 'frozen judge_l3 / judge_step5, unchanged'}
    for name, p in (('all_alerts_PRIMARY', pa), ('top3_shown_with_merge_text', pt)):
        hits = [x for x in prs if x in p and g2(p[x])]
        n = sum(1 for x in prs if x in p)
        res[name] = {'hits': len(hits), 'n': n, 'cp95': [round(v, 4) for v in NA.clopper_pearson(len(hits), n)] if n else None,
                     'partial': sum(1 for x in prs if x in p and g1(p[x])), 'hit_prs': hits}
    own, withm, loss, comments = [], [], {}, {'all': [], 'top3': []}
    for x in prs:
        d = f'{od}out-l3-newset/{x}/'
        shown = N.jload(d + 'alerts.json', []) or []
        alla = N.jload(f'{od}out-l3-{ALL_TAG}/{x}/alerts.json', []) or []
        comments['top3'].append(len(shown))
        comments['all'].append(len(alla))
        states = (N.jload(d + 'p5.json') or {}).get('states') or {}
        kept = {a['iid'] for a in shown}
        merged = kept | {m for a in shown for m in a.get('merged_iids') or []}
        idx = [v.get('finding_index') for v in ((pa.get(x) or {}).get('fixes') or {}).values() if v.get('grade') == 2]
        iids = [alla[i]['iid'] for i in idx if isinstance(i, int) and 0 <= i < len(alla)]
        if not iids:
            continue
        if any(i in kept for i in iids):
            own.append(x)
        if any(i in merged for i in iids):
            withm.append(x)
        else:
            patch_analysis(NA)
            loss[x] = max((NA.stage_of(states.get(i)) for i in iids), key=lambda s: NA.STAGE_RANK.index(s) if s in NA.STAGE_RANK else -1)
    n_all = res['all_alerts_PRIMARY']['n']
    res['top3_from_all_judge'] = {'hits_own_iid': len(own), 'hits_with_merged_iids': len(withm), 'n': n_all,
                                  'note': '$0: an all-alerts hit counts if its alert is a shown top-3 alert (own iid) or merged into one'}
    res['loss_of_all_hits_in_top3'] = {'per_pr': loss, 'table': {k: list(loss.values()).count(k) for k in set(loss.values())}}
    res['merged_iids'] = {x: {a['iid']: a.get('merged_iids') or [] for a in N.jload(f'{od}out-l3-newset/{x}/alerts.json', []) or []}
                          for x in prs}
    res['comments_per_pr'] = {k: round(sum(v) / max(1, len(v)), 2) for k, v in comments.items()}
    res['decision_rule'] = ('primary = all-alerts hits k of n with Clopper-Pearson 95 %; secondary = top-3 hits and comments '
                            'per PR; n = 24: a difference of about 2 hits against the l3 rate 11/39 is inside noise')
    if not judge_dir:
        N.jdump(res, N.NR + 'report-v1.json')
    print(json.dumps({k: v for k, v in res.items() if k != 'merged_iids'}, indent=1))
    return res


def plan():
    """$0 and no file write: the configuration of the l3.1 fresh run and the current hashes of the files to freeze."""
    fs = freeze_files()
    out = {'run_dir': N.NR, 'run_dir_exists': os.path.isdir(N.NR), 'seed': N.SEED, 'total_cap_usd': N.NS_TOTAL_CAP,
           'weekly_stop': N.NS_W_STOP, 'removed_list': N.REMOVED_F,
           'files_to_freeze': {k: (N.sha_f(p)[:12] if os.path.exists(p) else 'missing (made by build-set / null-pairs)')
                               for k, p in sorted(fs.items()) if not k.startswith(('newset2/', 'newset2-run'))},
           'set_files': sorted(k for k in fs if k.startswith(('newset2/', 'newset2-run'))),
           'frozen_l3_files_equal': not [f for f, h in ((N.jload(HERE + 'review/L3-FREEZE.json') or {}).get('sha256') or {}).items()
                                         if N.sha_f(HERE + f) != h],
           'judge': 'judge_l3.py + judge_step5.py (frozen, unchanged); tags newset (top 3 shown) and newsetall (all alerts)',
           'tags': list(N.TAGS)}
    print(json.dumps(out, indent=1))
    return out


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
    cmd = a[0] if a else ''
    if cmd == 'plan':
        plan()
    elif cmd == 'build-set':
        build_set()
    elif cmd == 'null-pairs':
        N.null_pairs_cmd()
    elif cmd == 'all-make':
        all_make()
    elif cmd == 'judge' and '--go' in a:
        t = opt('--tag', 'newset')
        assert t in ('newset', ALL_TAG), 'judge --tag newset|newsetall'
        N.judge_cmd(t, True)
    elif cmd == 'null' and '--go' in a:
        N.judge_cmd('newset', True, null=True)
    elif cmd == 'report':
        import newset_analysis as NA
        NA.NR = N.NR   # analysis reads the newset2-run-v1 outputs
        patch_analysis(NA)
        N.report('newset')
    elif cmd == 'report-v1':
        report_v1()
    elif cmd == 'freeze':
        N.freeze(opt('--by') or (_ for _ in ()).throw(SystemExit('freeze needs --by NAME')))
    elif cmd == 'check':
        N.check_freeze()
    elif cmd == 'go':
        go(int(opt('--batch', '8')), int(opt('--parallel', '2')), '--go' in a)
    elif cmd == 'status':
        N.status('newset')
    else:
        print(__doc__)
