"""Run of the frozen reviewer v4 (l3.1) on the 34 newset4 bug PRs, on the Node 24 runtime ("v4n4").
New file 2026-11-14. Plan: PLAN-V4N4.md (one plan for the v4 arm and the base1 arm). It changes no frozen file.
It is a copy of run_v4n24.py. Only these parts differ:
  - run dir v4n4-run/, seed 20261114-v4n4, plan file PLAN-V4N4.md
  - set source newset4/SET.json (after its label check, amendment A4); PR texts newset4/prmeta-new.json (+ the
    defect-backtest prmeta.json for old PRs); one group "newset4"
  - isolation check: no newset4 bug PR or fix PR is in the PR lists of v4n24, the clean run, newset3, oldset, newset
    or newset2 (the last two: v4 development sets, ADJ fix 10)
  - total cap NS_TOTAL_CAP = 34 x $11 = $374 (v4 agents + v4 judge + v4 null + null2; base1 has its own cap); the agent
    phase (go, base1.py go-both) starts no PR above NS_TOTAL_CAP - V4_JUDGE_RESERVE, so the judge keeps $30 (ADJ fix 3)
  - the not_runnable fix (v4n24-run/REPORT-NOTE.md): write_manifest does not change the entry of a PR whose trees are
    deleted, so the end-of-run tree delete cannot turn "runnable" into False
  - freeze record: freeze appends a dated amendment with the hashes of PLAN-V4N4.md and v4n4-run/FREEZE.json to
    newset4/FREEZE.json (newset4 PLAN.md section 6); check needs it. The v4 code check uses v4n24-run/FREEZE.json.
  - the freeze list adds base1.py, tests_base1.py, run_v4n4_null2.py and run_v4n24_null2.py (one freeze for both arms)
  - go keeps the trees of a PR until the base1 arm is final for that PR (base1 runs on the same trees). The paid
    command for both arms is base1.py go-both (hashed arm order per PR); go here runs the v4 arm only.
  - null_cmd takes the judge tag and the output file as arguments (defaults = the v4 values); base1 reuses it
  - report: one group, no oldset memorisation check; outcome needs the null result (missing or flag: no claim); the
    v4n24 rows are descriptive when the reference row has n < 10 (PLAN-V4N4.md A5, ADJ fix 4 and 6)
Start every command under the Node 24 wrapper (all except plan refuse to run without it):
    python3 runtime-n24/n24.py run run_v4n4.py plan             -> $0, no file write
    python3 runtime-n24/n24.py run run_v4n4.py build-set        -> $0: v4n4-run/newset-set.json (+ isolation check)
    python3 runtime-n24/n24.py run run_v4n4.py prep             -> $0: prep_n24.sh for all PRs (resumable) + prep-manifest.json
    python3 runtime-n24/n24.py run run_v4n4.py prep-status      -> $0
    python3 runtime-n24/n24.py run run_v4n4.py null-pairs       -> $0
    python3 runtime-n24/n24.py run run_v4n4.py freeze --by NAME -> $0 (refused after the first paid call)
    python3 runtime-n24/n24.py run run_v4n4.py check            -> $0
    python3 runtime-n24/n24.py run base1.py go-both [--go]      -> PAID with --go: both arms (see base1.py)
    python3 runtime-n24/n24.py run run_v4n4.py status           -> $0
    python3 runtime-n24/n24.py run run_v4n4.py all-make         -> $0 (fresh_run_v1.all_make)
    python3 runtime-n24/n24.py run run_v4n4.py judge --go       -> PAID frozen judge, all alerts (tag newsetall)
    python3 runtime-n24/n24.py run run_v4n4.py null --go        -> PAID frozen judge null control
    python3 runtime-n24/n24.py run run_v4n4.py report           -> $0: v4n4-run/report.json
    python3 tests_v4n4.py                                        -> unit tests ($0)"""
import json, os, re, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
import fresh_run_v1 as F1   # noqa: E402  (frozen set-2 driver; patches newset_run and selects l3.1)

N = F1.N
ROOT = N.ROOT                                   # .../v3/
SRC = {'newset4': ROOT + 'newset4/'}
V4N24_FREEZE = HERE + 'v4n24-run/FREEZE.json'
V4N24_REPORT = HERE + 'v4n24-run/report.json'
N24_AMEND = HERE + 'FREEZE-N24-AMEND.json'
NS4_FREEZE = ROOT + 'newset4/FREEZE.json'
RUN_META_F = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-defect-backtest/data/prmeta.json'
N.NS = SRC['newset4']
N.NR = HERE + 'v4n4-run/'
N.SEED = '20261114-v4n4'
N.NULL_SEED_NS = N.SEED + '|null'
N.order_key = lambda pr: N.sha_s(f'{N.SEED}|{pr}')
N.SET_F, N.FREEZE_F = N.NR + 'newset-set.json', N.NR + 'FREEZE.json'
N.NULL_F, N.ATT_F, N.PLAN_F = N.NR + 'null-pairs.json', N.NR + 'attempts.json', HERE + 'PLAN-V4N4.md'
N.REMOVED_F = None
N.removed = lambda: []                          # newset4/SET.json is after the label-check removal
CAP_PER_PR = 11.0                               # newset4 PLAN.md section 6: highest per-PR cost in the v4n24 log
N.NS_TOTAL_CAP = 374.0                          # 34 x $11 (PLAN-V4N4.md section 6)
W_STOP = 0.98                                   # stop just before the weekly limit; not a budget rule
N.NS_W_STOP = W_STOP
V4_JUDGE_RESERVE = 30.0                         # judge + null + null2 room inside NS_TOTAL_CAP (ADJ fix 3)
OWN_NEW = ('run_v4n4.py', 'tests_v4n4.py', 'base1.py', 'tests_base1.py', 'run_v4n4_null2.py', 'run_v4n24_null2.py')
N.OWN = tuple(F1.N.OWN) + OWN_NEW
MANIFEST_F = N.NR + 'prep-manifest.json'
B1_AGENT_D = N.NR + 'out-b1/'                   # base1 agent outputs (not out-l3-*: own spend, own cap)
B1_ATT_F = N.NR + 'base1-attempts.json'
PR_TEXT_FILES = {'newset4/prmeta-new.json': SRC['newset4'] + 'prmeta-new.json', 'defect-backtest/data/prmeta.json': RUN_META_F}
RESULT_TAG = F1.ALL_TAG                         # newsetall = all alerts (PRIMARY)
GROUPS = ('newset4',)
# isolation: PR lists that newset4 must not touch (bug PRs and fix PRs)
ISO_FREEZE = {'v4n24': HERE + 'v4n24-run/FREEZE.json', 'clean-run': HERE + 'v4clean-run/FREEZE.json'}   # field pr_ids only
ISO_SETS = {'newset3': ROOT + 'newset3/SET.json', 'oldset': ROOT + 'oldset/SET.json',
            'newset': ROOT + 'newset/SET.json', 'newset2': ROOT + 'newset2/SET.json'}   # last two: v4 development sets
V4N24_DATA = ('PLAN-V4N24.md', 'run_v4n24.py', 'tests_v4n24.py')   # v4n24 run files, not reviewer code
V4N24_DATA_DIRS = ('v4n24-run/', 'newset3/', 'oldset/', 'defect-backtest/')


def ns_meta():
    """PR texts (title, body) of newset4."""
    return N.jload(SRC['newset4'] + 'prmeta-new.json', {}) or {}


N.ns_meta = ns_meta


def signed_runtime():
    return N.jload(N24_AMEND)['runtime']


def require_n24():
    import n24
    assert os.environ.get('MX_RUNTIME') == 'n24' and N.MX == n24.RUNTIME['mx'], \
        'start with: python3 runtime-n24/n24.py run run_v4n4.py <cmd>'
    return n24


# ---------------- set ----------------
def all_master_shas():
    out = {}
    for l in N.git('log', '--first-parent', 'origin/master', '--format=%H %s').splitlines():
        h, _, s = l.partition(' ')
        m = re.search(r'\(#(\d+)\)\s*$', s)
        if m:
            out.setdefault(m.group(1), []).append(h)
    return out


def source_rows():
    """[(group, pr, fixes)] from newset4/SET.json, plus {fix_pr: merge shas} and {pr: candidate shas}."""
    rows = [('newset4', str(b['bug_pr']), sorted(str(f) for f in b['fix_prs']))
            for b in json.load(open(SRC['newset4'] + 'SET.json'))['bugs']]
    fixsha, cand = {}, {}
    for d in ('newset', 'newset2', 'newset3', 'oldset', 'newset4'):
        for l in open(ROOT + d + '/candidates.jsonl'):
            r = json.loads(l)
            fixsha.setdefault(str(r['fix_pr']), set()).add(r['merge_commit'])
            for c in r.get('candidates') or []:
                cand.setdefault(str(c['pr']), set()).add(c['sha'])
    return rows, fixsha, cand


def iso_lists():
    """{list name: set of PR numbers}: pr_ids of the v4n24 and clean-run freezes; bug and fix PRs of newset3 and oldset."""
    out = {k: {str(x) for x in (N.jload(p) or {}).get('pr_ids') or []} for k, p in ISO_FREEZE.items()}
    for k, p in ISO_SETS.items():
        out[k] = {str(x) for b in json.load(open(p))['bugs'] for x in [b['bug_pr']] + list(b.get('fix_prs') or [])}
    return out


def isolation(rows, lists=None):
    """{list: sorted overlap} of the newset4 bug PRs and fix PRs with each isolation list ({} = pass)."""
    lists = iso_lists() if lists is None else lists
    mine = {pr for _, pr, _ in rows} | {f for _, _, fx in rows for f in fx}
    assert all(lists.get(k) for k in ('v4n24', 'clean-run', 'newset3', 'oldset')), 'an isolation list is empty'
    assert all(lists.get(k) for k in ISO_SETS if k in lists), 'an isolation list is empty'
    return {k: sorted(mine & v, key=int) for k, v in lists.items() if mine & v}


def pr_list_sha(ids):
    return N.sha_s('\n'.join(sorted(ids, key=int)))


def build_set():
    """Same output format as run_v4n24.build_set; sha = squash merge commit on origin/master; order = sha256(SEED|pr)."""
    os.makedirs(N.NR, exist_ok=True)
    rows, fixsha, cand = source_rows()
    iso = isolation(rows)
    assert not iso, f'isolation check failed: overlap counts {({k: len(v) for k, v in iso.items()})}'
    ms = all_master_shas()
    meta = ns_meta()
    run_meta = N.jload(RUN_META_F, {}) or {}
    bugs, group, problems, fx_sha = {}, {}, [], {}
    for g, pr, fixes in rows:
        if pr in bugs:
            problems.append(f'{pr}: twice in the source')
            continue
        sh = ms.get(pr) or []
        if len(sh) != 1:
            problems.append(f'{pr}: {len(sh)} master commits')
            continue
        s = sh[0]
        if cand.get(pr) and cand[pr] != {s}:
            problems.append(f'{pr}: candidate sha differs')
        if not N.git('rev-parse', '--verify', '--quiet', f'{s}^').strip():
            problems.append(f'{pr}: no parent commit')
        if not ((meta.get(pr) or run_meta.get(pr) or {}).get('title')):
            problems.append(f'{pr}: no PR text')
        for f in fixes:
            if len(fixsha.get(f) or ()) != 1:
                problems.append(f'fix {f}: {len(fixsha.get(f) or ())} merge commits in candidates.jsonl')
                continue
            fx_sha[f] = next(iter(fixsha[f]))
            if not (meta.get(f) or {}).get('title'):
                problems.append(f'fix {f}: no PR text')
        bugs[pr], group[pr] = {'sha': s, 'fixes': fixes}, g
    assert not problems, problems
    leak = [f'{p}:{f}' for p, b in bugs.items() for f in b['fixes']
            if subprocess.run(['git', '-C', N.GIT, 'merge-base', '--is-ancestor', fx_sha[f], b['sha']]).returncode == 0]
    assert not leak, f'fix commit inside a bug tree: {len(leak)}'
    order = sorted(bugs, key=N.order_key)
    ids = sorted(bugs, key=int)
    out = {'seed': N.SEED, 'rule': 'bug PR = newset4/SET.json bug_pr (after label-check removal, A4); '
           'sha = squash merge commit on origin/master; fixes = fix_prs; order = sha256(seed|pr)',
           'source': {k: 'v3/' + k + '/SET.json' for k in SRC}, 'source_sha256': {k: N.sha_f(SRC[k] + 'SET.json') for k in SRC},
           'removed': [], 'bugs': {p: bugs[p] for p in order}, 'clean': [], 'order': order,
           'group': {p: group[p] for p in order}, 'group_counts': {g: sum(v == g for v in group.values()) for g in GROUPS},
           'fix_sha': dict(sorted(fx_sha.items(), key=lambda x: int(x[0]))),
           'sha_bugs': pr_list_sha(ids), 'sha_clean': N.sha_s(''),
           'sha_fix_items': N.sha_s('\n'.join(sorted(f'{p}<-{f}' for p in bugs for f in bugs[p]['fixes']))),
           'sha_order': N.sha_s('\n'.join(order)),
           'isolation': 'no fix merge commit is an ancestor of its bug commit; no bug or fix PR in the v4n24, clean-run, '
                        'newset3 or oldset PR lists', 'date': N.time.strftime('%F %T')}
    old = N.jload(N.SET_F)
    keys = ('bugs', 'order', 'group')
    if old and {k: old.get(k) for k in keys} == {k: out[k] for k in keys}:
        print(json.dumps({'unchanged': True, 'prs': len(bugs), 'pr_list_sha256': out['sha_bugs']}))
        return old
    if old and N.paid_outputs():
        raise SystemExit('paid outputs exist; the set can no longer change')
    N.jdump(out, N.SET_F)
    print(json.dumps({'prs': len(bugs), 'groups': out['group_counts'], 'pr_list_sha256': out['sha_bugs'],
                      'sha_order': out['sha_order'][:16], 'isolation': 'ok'}))
    return out


# ---------------- tree prep ($0) ----------------
def side_rc(pr, side):
    lg = f'{N.MX}{pr}/prep-{side}.log'
    txt = open(lg, errors='replace').read() if os.path.exists(lg) else ''
    return dict(re.findall(r'(install_rc|sqlite_rc|build_rc)=(\d+)', txt))


def runnable(pr):
    return N.prepped(pr) and all(side_rc(pr, s).get('build_rc') == '0' for s in ('repo', 'base'))


def marker_ok(pr, side):
    m = f'{N.MX}{pr}/{side}/.runtime'
    lines = open(m).read().splitlines() if os.path.exists(m) else []
    rt = signed_runtime()
    return bool(lines) and lines[0].strip() == rt['ci_image_id'] and f"node={rt['node']}" in lines


def side_done(pr, side):
    return 'build_rc' in side_rc(pr, side)


def trees_present(pr):
    """At least one tree side dir exists (drop_tree deletes both)."""
    return any(os.path.isdir(f'{N.MX}{pr}/{side}') for side in ('repo', 'base'))


def mark_started(s, prs):
    man = N.jload(MANIFEST_F, {}) or {}
    for pr in prs:
        e = man.setdefault(pr, {'preps_started': 0})
        e['sha'] = s['bugs'][pr]['sha']
        e.setdefault('prepped', False)
    N.jdump(man, MANIFEST_F)
    return man


def write_manifest(s, tries):
    """not_runnable fix (v4n24-run/REPORT-NOTE.md): a PR whose trees are deleted keeps its stored entry (only the try count
    can grow). Before, the end-of-run tree delete rewrote "runnable" to False."""
    man = N.jload(MANIFEST_F, {}) or {}
    for pr in s['order']:
        if not os.path.isdir(f'{N.MX}{pr}'):
            continue
        old = man.get(pr) or {}
        n = old.get('preps_started', 0) + tries.get(pr, 0)
        if trees_present(pr):
            man[pr] = {**old, 'sha': s['bugs'][pr]['sha'], 'prepped': N.prepped(pr), 'runnable': runnable(pr),
                       'repo': side_rc(pr, 'repo'), 'base': side_rc(pr, 'base'), 'preps_started': n}
        elif old:
            man[pr] = {**old, 'preps_started': n}
    N.jdump(man, MANIFEST_F)
    return man


def adopt_or_refuse(s, man):
    for pr in s['order']:
        sides = [x for x in ('repo', 'base') if os.path.exists(f'{N.MX}{pr}/{x}/.prep-ok')]
        if os.path.isdir(f'{N.MX}{pr}') and pr not in man and sides:
            if not all(marker_ok(pr, x) for x in sides):
                raise SystemExit(f'{N.MX}{pr}: tree not made by this driver (no manifest entry, no good .runtime marker); delete it first')
            man[pr] = {'sha': s['bugs'][pr]['sha'], 'adopted': 'runtime marker (no manifest entry; restart)',
                       'preps_started': int(all(side_done(pr, x) for x in ('repo', 'base')))}
            N.log(f'{pr}: tree adopted by its .runtime marker ({sides})', 'prep.log')
        assert pr not in man or man[pr]['sha'] == s['bugs'][pr]['sha'], f'{pr}: manifest sha differs'
    N.jdump(man, MANIFEST_F)
    return man


def prep(parallel=2, min_free=12.0, retries=1):
    """Same as run_v4n24.prep (prep_n24.sh, ci-work/mx-n24; resumable; one re-prep of a failed side)."""
    n24 = require_n24()
    s = N.load_set()
    adopt_or_refuse(s, N.jload(MANIFEST_F, {}) or {})
    for k in range(1 + retries):
        todo = [p for p in s['order'] if not runnable(p)]
        if k:
            todo = [p for p in todo if (N.jload(MANIFEST_F, {}).get(p) or {}).get('preps_started', 0) < 1 + retries]
            for p in todo:
                for side in ('repo', 'base'):
                    if os.path.exists(f'{N.MX}{p}/{side}/.prep-ok') and side_rc(p, side).get('build_rc') != '0':
                        N.log(f'{p} {side}: build_rc={side_rc(p, side).get("build_rc")}; delete tree for one re-prep', 'prep.log')
                        shutil.rmtree(f'{N.MX}{p}/{side}', ignore_errors=True)
        if not todo:
            break
        N.log(f'prep pass {k + 1}: {len(todo)} PRs {todo}', 'prep.log')
        started = [p for p in todo if not N.prepped(p)]
        mark_started(s, started)
        N.prep(todo, parallel, min_free)
        write_manifest(s, {p: 1 for p in started if all(side_done(p, x) for x in ('repo', 'base'))})
    st = prep_status(quiet=True)
    print(json.dumps({'runtime': f"{n24.RUNTIME['name']} {n24.RUNTIME['node']}", **st}, indent=1))
    N.log(f"PREP V4N4 DONE ready {len(st['ready'])}/{len(s['order'])} failed {st['failed']} open {st['open']}", 'prep.log')
    return st


def prep_status(quiet=False):
    s = N.load_set()
    man = N.jload(MANIFEST_F, {}) or {}
    ready, failed, open_ = [], {}, []
    for pr in s['order']:
        if runnable(pr) or (not trees_present(pr) and (man.get(pr) or {}).get('runnable') is True):
            ready.append(pr)
        elif N.prepped(pr) or (man.get(pr) or {}).get('preps_started', 0) >= 2:
            failed[pr] = {x: side_rc(pr, x) for x in ('repo', 'base')}
        else:
            open_.append(pr)
    out = {'ready': ready, 'failed': failed, 'open': open_,
           'per_group_ready': {g: sum(1 for p in ready if s['group'][p] == g) for g in GROUPS}, 'free_gb': round(N.free_gb(), 1),
           'stop_line': f"{'pass' if len(ready) >= 8 else 'FAIL'}: {len(ready)} runnable (>= 8 needed; PLAN-V4N4.md)"}
    if not quiet:
        print(json.dumps(out, indent=1))
    return out


# ---------------- freeze ----------------
def v4_code():
    """{file: sha256} of the reviewer code and runtime files in v4n24-run/FREEZE.json (no set, plan or driver file)."""
    return {k: v for k, v in N.jload(V4N24_FREEZE)['sha256'].items()
            if not k.startswith(V4N24_DATA_DIRS) and k not in V4N24_DATA}


def n24_files():
    return {k: HERE + k for k in N.jload(N24_AMEND)['sha256']}


def freeze_files():
    fs = {f: HERE + f for f in v4_code()}
    fs.update({f: HERE + f for f in N.l3_files() + list(N.FROZEN_EXTRA) + list(N.OWN)})
    fs.update(n24_files())
    fs.update({'PLAN-V4N4.md': N.PLAN_F, 'v4n4-run/newset-set.json': N.SET_F, 'v4n4-run/null-pairs.json': N.NULL_F,
               'newset4/SET.json': SRC['newset4'] + 'SET.json'})
    fs.update(PR_TEXT_FILES)
    return fs


N.freeze_files = freeze_files
_check = N.check_freeze
_paid = N.paid_outputs


def paid_outputs():
    """newset_run.paid_outputs + any base1 agent output (one freeze for both arms)."""
    import glob
    return _paid() or bool(glob.glob(B1_AGENT_D + '*/agents/*.json'))


N.paid_outputs = paid_outputs


def ns4_record_ok():
    h = N.sha_f(N.FREEZE_F) if os.path.exists(N.FREEZE_F) else None
    return bool(h) and any((a.get('files') or {}).get('mas-exec/v4n4-run/FREEZE.json') == h
                           for a in N.jload(NS4_FREEZE).get('amendments') or [])


def ns4_set_ok():
    """newset4/SET.json equals the hash of the last newset4/FREEZE.json amendment that names it (A4)."""
    want = [a['files']['SET.json'] for a in N.jload(NS4_FREEZE).get('amendments') or [] if 'SET.json' in (a.get('files') or {})]
    return bool(want) and N.sha_f(SRC['newset4'] + 'SET.json') == want[-1]


def freeze(by):
    """newset_run.freeze, then a dated amendment in newset4/FREEZE.json with the hashes of the plan and the freeze file
    (newset4 PLAN.md section 6: driver, seed, isolation check and cap frozen before any reviewer call)."""
    N.freeze(by)
    d = N.jload(NS4_FREEZE)
    n = len(d.get('amendments') or []) + 1
    d.setdefault('amendments', []).append({
        'id': f'A{n}', 'date': N.time.strftime('%F %T'),
        'what': f'v4n4 + base1 freeze by {by} (before any reviewer call on newset4): driver run_v4n4.py, base1.py, seed '
                f'{N.SEED}, isolation check, cap ${N.NS_TOTAL_CAP} (v4) and the base1 cap. Binding values: mas-exec/PLAN-V4N4.md '
                'and mas-exec/v4n4-run/FREEZE.json. run_v4n4.py check refuses a paid call when this record does not match.',
        'files': {'mas-exec/PLAN-V4N4.md': N.sha_f(N.PLAN_F), 'mas-exec/v4n4-run/FREEZE.json': N.sha_f(N.FREEZE_F)}})
    N.jdump(d, NS4_FREEZE)
    print(json.dumps({'newset4_amendment': d['amendments'][-1]['id']}))


def check_freeze(verbose=True):
    """newset_run.check_freeze + the v4 code equals v4n24-run/FREEZE.json + runtime-n24 files equal FREEZE-N24-AMEND.json +
    the image ids equal the signed ids + newset4/SET.json equals A4 + the newset4 freeze record."""
    bad = list(_check(False))
    rt = signed_runtime()
    try:
        import n24
        cur = n24.record()
        bad += [f'{k}: {cur.get(k)} is not the signed {rt[k]} (FREEZE-N24-AMEND.json)'
                for k in ('node', 'ci_image_id', 'agent_image_id') if cur.get(k) != rt[k]]
    except ImportError:
        bad.append('n24 runtime not loaded (start under runtime-n24/n24.py)')
    for f, h in v4_code().items():
        if not os.path.exists(HERE + f) or N.sha_f(HERE + f) != h:
            bad.append(f'{f}: differs from v4n24-run/FREEZE.json (v4 code)')
    for f, h in N.jload(N24_AMEND)['sha256'].items():
        if not os.path.exists(HERE + f) or N.sha_f(HERE + f) != h:
            bad.append(f'{f}: differs from FREEZE-N24-AMEND.json')
    if not ns4_set_ok():
        bad.append('newset4/SET.json differs from newset4/FREEZE.json (A4)')
    if not ns4_record_ok():
        bad.append('newset4/FREEZE.json has no amendment with the current v4n4-run/FREEZE.json hash (run freeze)')
    if verbose:
        print(json.dumps({'freeze_ok': not bad, 'problems': bad}))
    return bad


N.check_freeze = check_freeze


# ---------------- run ----------------
def base1_final(pr):
    """The base1 arm is final for this PR: complete (alerts.json + summary.json, no FAILED) or infra-final."""
    d = B1_AGENT_D + pr
    if os.path.exists(f'{d}/summary.json') and os.path.exists(f'{d}/alerts.json') and not os.path.exists(f'{d}/FAILED'):
        return True
    return N.classify_attempts(N.jload(B1_ATT_F, {}) or {}).get(pr) == 'infra-final'


def go(batch, parallel, paid):
    """run_v4n24.go (v4 arm only). Change: a tree is deleted only when the base1 arm is also final for that PR."""
    require_n24()
    s = N.load_set()
    I = N.install('newset')
    L3 = I['L3']
    man = N.jload(MANIFEST_F, {}) or {}
    for p in s['order']:
        if os.path.exists(f'{N.MX}{p}/repo/.prep-ok') and N.pr_result(L3, 'newset', p) != 'complete':
            assert (man.get(p) or {}).get('sha') == s['bugs'][p]['sha'], f'{N.MX}{p}: tree not from this run; delete it first'
    L3.TOTAL_CAP = N.NS_TOTAL_CAP - V4_JUDGE_RESERVE   # agent phase only; the judge commands run with the full cap
    N.log(f'go start (paid={paid}): total_spent ${L3.total_spent()} of cap ${N.NS_TOTAL_CAP}', 'go.log')
    orig = L3.safe_review
    for i in range(0, len(s['order']), batch):
        b = s['order'][i:i + batch]
        todo = [p for p in b if N.pr_result(L3, 'newset', p) != 'complete' and N.may_run(N.attempts(), p)]
        if todo:
            N.log(f'batch {i // batch + 1}: prep {todo}', 'go.log')
            started = [p for p in todo if not N.prepped(p)]
            mark_started(s, started)
            N.prep(todo, 2, 12.0)
            write_manifest(s, {p: 1 for p in started if all(side_done(p, x) for x in ('repo', 'base'))})
            ready = [p for p in todo if runnable(p)]
            N.log(f'batch {i // batch + 1}: run {ready} (not runnable: {sorted(set(todo) - set(ready))})', 'go.log')
            if ready:
                try:
                    N.run(ready, 'newset', parallel, paid)
                finally:
                    L3.safe_review = orig
            if L3.R.QUOTA_STOP.is_set() or not paid:
                N.log('stop: quota stop or no --go', 'go.log')
                return
        for p in b:
            v4_done = N.pr_result(L3, 'newset', p) == 'complete' or N.classify_attempts(N.attempts()).get(p) == 'infra-final'
            if v4_done and (base1_final(p) or not runnable(p)):
                F1.drop_tree(p)
    N.log('GO DONE', 'go.log')


def null_cmd(tag=RESULT_TAG, out_name='null-result.json'):
    """Judge null control on the alerts of one tag (default: all v4 alerts, tag newsetall, as the primary). Same steps as
    run_v4n24.null_cmd: freeze check, fixed null pairs, cap guard, ledger. base1 calls it with its own tag and file."""
    I = N.install(tag)
    JL, J, S = I['JL'], I['J'], I['S']
    N.require_freeze()
    got = {p: list(v) for p, v in J.null_pairs(S).items()}
    assert got == N.jload(N.NULL_F)['pairs'], 'null pairs differ from v4n4-run/null-pairs.json'
    JL.PRS[:] = list(S['order'])
    stop = JL.guard(len(S['order']) * 0.30)
    if stop:
        raise SystemExit(stop)
    r = J.run_level(JL.ARM, JL.LEVEL, True, null=True) or {}
    JL.ledger_add(f'null-{tag}', r.get('usd_new') or 0)
    yes = sum(v.get('grade') == 2 for v in (r.get('per') or {}).values())
    out = {'null_yes_prs': yes, 'n': len(r.get('per') or {}), 'flag': yes >= N.NULL_FLAG, 'usd_new': r.get('usd_new'),
           'rule': f'judge_step5.null_pairs, seed SEED|null, tag {tag}; flag at >= 2 yes'}
    N.jdump(out, N.NR + out_name)
    print(json.dumps(out))
    return out


# ---------------- report ($0) ----------------
def overlap(a, b):
    return bool(a and b) and a[0] <= b[1] and b[0] <= a[1]


def outcome(row, ref_rows, null):
    """PLAN-V4N4.md A3 and A5: null result missing or flag -> no claim; n < 10 descriptive; reference row n < 10 -> the
    v4n24 rows are descriptive (newset4 PLAN.md section 5 bar applied to the reference); else CP overlap rule."""
    if not null:
        return 'no claim: null control not run'
    if null.get('flag'):
        return 'no claim: null flag (>= 2 yes)'
    if row['n'] < 10:
        return 'descriptive only (n < 10)'
    ref = ref_rows.get('newset3') or {}
    if not ref.get('cp95'):
        return 'no v4n24 reference row'
    if (ref.get('n') or 0) < 10:
        return 'k of n with CP stated; v4n24 rows descriptive only (reference n < 10)'
    return ('no claim of a difference (CP overlaps the v4n24 newset3 row)' if overlap(row['cp95'], ref['cp95'])
            else 'v4 differs on fresh bugs (CP does not overlap the v4n24 newset3 row)')


def report(judge_file=None, out_dir=None, rec=None, ref=None, v4n24_rows=None):
    """Primary: hits in all alerts (grade 2 of the frozen judge), k of n with Clopper-Pearson 95 %. One group (newset4),
    never pooled. Every PR is in n or in one list: not_runnable, infra_final, void_runtime, not_run."""
    import newset_analysis as NA
    od = out_dir or N.NR
    if rec is None:
        import n24
        rec = n24.record()
    ref = ref or signed_runtime()
    s = N.jload(od + 'newset-set.json')
    per = (N.jload(judge_file or f'{od}step5-judge/l3-l3{RESULT_TAG}.json') or {}).get('per') or {}
    g2 = lambda x: any(v.get('grade') == 2 for v in ((per.get(x) or {}).get('fixes') or {}).values())
    rt = f"{rec['name']} {rec['node']}"
    att = N.classify_attempts(N.jload(od + 'attempts.json', {}) or {})
    man = N.jload(od + 'prep-manifest.json', {}) or {}
    rt_bad = []
    for pr in s['order']:
        r = N.jload(f'{od}out-l3-newset/{pr}/RUNTIME.json')
        if os.path.isdir(f'{od}out-l3-newset/{pr}') and (not r or any(r.get(k) != ref.get(k) for k in ('node', 'ci_image_id', 'agent_image_id'))):
            rt_bad.append(pr)
    rows = {}
    srt = lambda xs: sorted(xs, key=int)
    for g in GROUPS:
        prs = [p for p in s['order'] if s['group'][p] == g]
        judged = [p for p in prs if p in per and p not in rt_bad]
        hits = srt(p for p in judged if g2(p))
        nr = srt(p for p in prs if (man.get(p) or {}).get('runnable') is False and p not in judged)
        inf = srt(p for p in prs if att.get(p) == 'infra-final' and p not in nr)
        void = srt(p for p in prs if p in rt_bad)
        rows[g] = {'hits': len(hits), 'n': len(judged), 'of_set': len(prs), 'cp95': list(NA.clopper_pearson(len(hits), len(judged))),
                   'hit_prs': hits, 'runtime': rt, 'not_runnable': nr, 'infra_final': inf, 'void_runtime': void,
                   'not_run': srt(set(prs) - set(judged) - set(nr) - set(inf) - set(void))}
    if v4n24_rows is None:
        v4n24_rows = (N.jload(V4N24_REPORT) or {}).get('groups') or {}
    ref_rows = {k: {'hits': v.get('hits'), 'n': v.get('n'), 'cp95': v.get('cp95')} for k, v in v4n24_rows.items()}
    row = rows['newset4']
    null = N.jload(od + 'null-result.json')
    row['outcome'] = outcome(row, ref_rows, null)
    out = {'runtime': rec, 'arm': 'reviewer v4 = l3.1, frozen (v4n24 code list), driver run_v4n4.py',
           'primary': 'hits in all alerts (frozen judge_l3 + judge_step5, grade 2), Clopper-Pearson 95 %',
           'groups': rows, 'v4n24_rows': ref_rows, 'null_control': null,
           'runtime_json_bad': rt_bad,
           'limits': ['small n', 'newset4 label check: 2 of 10 decoy labels accepted by the reviewers (lenient flag at 4; an upper bound on '
                      'reviewer leniency), no human check',
                      'no human check of the hits', 'not-runnable PRs (build_rc != 0) do not run',
                      'the judge sees the PR number and the fix text', 'bugs from a 2-week fix window (fast-fixed bugs)']}
    if not judge_file:
        N.jdump(out, N.NR + 'report.json')
    print(json.dumps({k: v for k, v in out.items() if k != 'runtime'}, indent=1))
    return out


def plan():
    fs = freeze_files()
    out = {'run_dir': N.NR, 'run_dir_exists': os.path.isdir(N.NR), 'seed': N.SEED, 'total_cap_usd': N.NS_TOTAL_CAP,
           'weekly_stop': N.NS_W_STOP, 'mx': N.MX, 'runtime_env': os.environ.get('MX_RUNTIME'),
           'v4_code_equal': not [f for f, h in v4_code().items() if N.sha_f(HERE + f) != h],
           'newset4_set_equal_A4': ns4_set_ok(),
           'files_to_freeze': {k: (N.sha_f(p)[:12] if os.path.exists(p) else 'missing') for k, p in sorted(fs.items())}}
    print(json.dumps(out, indent=1))
    return out


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
    cmd = a[0] if a else ''
    if cmd and cmd != 'plan':
        require_n24()
    if cmd == 'plan':
        plan()
    elif cmd == 'build-set':
        build_set()
    elif cmd == 'prep':
        prep(int(opt('--parallel', '2')), max(12.0, float(opt('--min-free-gb', '12'))))
    elif cmd == 'prep-status':
        prep_status()
    elif cmd == 'null-pairs':
        N.null_pairs_cmd()
    elif cmd == 'freeze':
        freeze(opt('--by') or (_ for _ in ()).throw(SystemExit('freeze needs --by NAME')))
    elif cmd == 'check':
        check_freeze()
    elif cmd == 'go':
        go(int(opt('--batch', '8')), int(opt('--parallel', '2')), '--go' in a)
    elif cmd == 'status':
        N.status('newset')
    elif cmd == 'all-make':
        F1.all_make()
    elif cmd == 'judge':
        if '--go' not in a:
            raise SystemExit('judge is paid: add --go')
        N.judge_cmd(RESULT_TAG, True)
    elif cmd == 'null':
        if '--go' not in a:
            raise SystemExit('null is paid: add --go')
        null_cmd()
    elif cmd == 'report':
        report()
    else:
        print(__doc__)
