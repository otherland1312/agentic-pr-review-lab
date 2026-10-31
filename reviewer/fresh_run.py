"""Fresh runner: frozen l3 on the newset2 bug PRs (newset2/PLAN.md section 5, amendment A1 points 6 and 9).
New file 2026-10-25. It changes no frozen file. It imports newset_run.py and replaces, in memory only: the set source
(newset2/), the run dir (newset2-run/), the seed, the plan, the cap, the weekly stop and the own-file list.
The removal list newset2-run/REMOVED.json comes from the newset2 label check (strict majority WRONG).
    python3 fresh_run.py build-set        -> $0: newset2-run/newset-set.json (+ leakage check: no fix in any bug tree)
    python3 fresh_run.py null-pairs       -> $0
    python3 fresh_run.py freeze --by NAME -> $0 (refused after the first paid call)
    python3 fresh_run.py check            -> $0
    python3 fresh_run.py go [--batch N] [--parallel P] [--go]   -> PAID with --go: prep a batch, run l3, delete its trees
    python3 fresh_run.py status           -> $0
    python3 fresh_run.py judge --go | null --go   -> PAID frozen judge / null control
    python3 fresh_run.py report           -> $0: newset2-run/analysis.json"""
import json, os, shutil, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
import newset_run as N

N.NS = N.ROOT + 'newset2/'
N.NR = HERE + 'newset2-run/'
N.SEED = '20261025-newset2'
N.NULL_SEED_NS = N.SEED + '|null'
N.order_key = lambda pr: N.sha_s(f'{N.SEED}|{pr}')
N.SET_F, N.FREEZE_F, N.REMOVED_F = N.NR + 'newset-set.json', N.NR + 'FREEZE.json', N.NR + 'REMOVED.json'
N.NULL_F, N.ATT_F, N.PLAN_F = N.NR + 'null-pairs.json', N.NR + 'attempts.json', N.NS + 'PLAN.md'
N.NS_TOTAL_CAP = 280.0
N.NS_W_STOP = 0.78
N.OWN = ('newset_run.py', 'newset_analysis.py', 'fresh_run.py')


def freeze_files():
    fs = {f: HERE + f for f in N.l3_files() + list(N.FROZEN_EXTRA) + list(N.OWN)}
    fs['newset2/PLAN.md'] = N.PLAN_F
    fs['newset2-run/newset-set.json'] = N.SET_F
    fs['newset2-run/REMOVED.json'] = N.REMOVED_F
    fs['newset2-run/null-pairs.json'] = N.NULL_F
    return fs


N.freeze_files = freeze_files


def build_set():
    os.makedirs(N.NR, exist_ok=True)
    assert os.path.exists(N.REMOVED_F), 'write newset2-run/REMOVED.json from the label check first'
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
    """Same as h2h_run.go: batches in set order, prep (parallel 2, disk guard 12 GB), run l3, delete trees of done PRs."""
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


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
    cmd = a[0] if a else ''
    if cmd == 'build-set':
        build_set()
    elif cmd == 'null-pairs':
        N.null_pairs_cmd()
    elif cmd == 'judge' and '--go' in a:
        N.judge_cmd('newset', True)
    elif cmd == 'null' and '--go' in a:
        N.judge_cmd('newset', True, null=True)
    elif cmd == 'report':
        import newset_analysis as NA
        NA.NR = N.NR   # analysis reads the newset2-run outputs
        N.report('newset')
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
