"""Unit tests for run_v4n4.py (PLAN-V4N4.md). $0, no docker, no model, no write in a run dir or a tree root.
Pattern: tests_v4n24.py.
    python3 tests_v4n4.py"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
os.environ.setdefault('FA_OUT_DIR', tempfile.mkdtemp(prefix='v4n4-fa-'))
import run_v4n4 as F   # noqa: E402

N = F.N


class Patch:
    def __init__(self, *triples):
        self.t = triples

    def __enter__(self):
        self.old = [(o, k, getattr(o, k)) for o, k, _ in self.t]
        for o, k, v in self.t:
            setattr(o, k, v)

    def __exit__(self, *a):
        for o, k, v in self.old:
            setattr(o, k, v)


def test_config():
    assert N.NR == HERE + 'v4n4-run/' and N.SEED == '20261114-v4n4' and N.removed() == []
    assert N.NS_TOTAL_CAP == 374.0 == 34 * F.CAP_PER_PR and N.NS_W_STOP == F.W_STOP
    assert N.install is F.F1.install and N.freeze_files is F.freeze_files and N.check_freeze is F.check_freeze
    assert N.ns_meta is F.ns_meta and N.PLAN_F == HERE + 'PLAN-V4N4.md' and N.paid_outputs is F.paid_outputs
    assert {'fresh_run_v1.py', 'run_v4n4.py', 'tests_v4n4.py', 'base1.py', 'tests_base1.py', 'run_v4n4_null2.py',
            'run_v4n24_null2.py'} <= set(N.OWN)
    assert F.V4_JUDGE_RESERVE == 30.0 and set(F.ISO_SETS) == {'newset3', 'oldset', 'newset', 'newset2'}
    fs = F.freeze_files()
    for k in ('l3v1.py', 'prompts_l3v1.py', 'l3_run.py', 'judge_l3.py', 'judge_step5.py', 'fa_verify.py', 'runtime-n24/n24.py',
              'runtime-n24/prep_n24.sh', 'runtime-n24/site/sitecustomize.py', 'PLAN-V4N4.md', 'v4n4-run/newset-set.json',
              'v4n4-run/null-pairs.json', 'newset4/SET.json', 'newset4/prmeta-new.json', 'defect-backtest/data/prmeta.json',
              'base1.py', 'run_v4n4_null2.py', 'run_v4n24_null2.py'):
        assert k in fs, k
    assert not [k for k in fs if ('v4n24' in k and k != 'run_v4n24_null2.py') or k.startswith(('newset3/', 'oldset/'))], \
        'no v4n24 set file in this freeze'


def test_v4_code_unchanged():
    code = F.v4_code()
    assert {'l3v1.py', 'prompts_l3v1.py', 'l3_run.py', 'fresh_run_v1.py', 'judge_step5.py', 'runtime-n24/n24.py',
            'runtime-n24/site/sitecustomize.py'} <= set(code), sorted(code)
    assert not set(code) & {'run_v4n24.py', 'tests_v4n24.py', 'PLAN-V4N24.md'}
    assert not [f for f, h in code.items() if N.sha_f(HERE + f) != h], 'v4 code differs from v4n24-run/FREEZE.json'
    n24 = json.load(open(F.N24_AMEND))['sha256']
    assert not [f for f, h in n24.items() if N.sha_f(HERE + f) != h], 'runtime-n24 differs from FREEZE-N24-AMEND.json'
    assert F.ns4_set_ok(), 'newset4/SET.json differs from newset4/FREEZE.json A4'


def test_source_rows_and_isolation():
    rows, fixsha, _ = F.source_rows()
    prs = [r[1] for r in rows]
    assert len(prs) == 34 and len(set(prs)) == 34 and {r[0] for r in rows} == {'newset4'}
    assert all(len(fixsha.get(f) or ()) == 1 for r in rows for f in r[2])
    assert F.isolation(rows) == {}, 'newset4 overlaps an isolation list'
    lists = {'v4n24': {'1'}, 'clean-run': {'2'}, 'newset3': {'3'}, 'oldset': {prs[0]}}
    assert F.isolation(rows, lists) == {'oldset': [prs[0]]}
    try:
        F.isolation(rows, dict(lists, **{'clean-run': set()}))
    except AssertionError:
        pass
    else:
        raise AssertionError('empty isolation list accepted')


def fake_tree(mx, pr, rc, marker=None, sides=('repo', 'base')):
    for side in sides:
        os.makedirs(f'{mx}{pr}/{side}', exist_ok=True)
        open(f'{mx}{pr}/{side}/.prep-ok', 'w').close()
        open(f'{mx}{pr}/prep-{side}.log', 'w').write(f'install_rc=0\nsqlite_rc=0\nbuild_rc={rc}\n')
        if marker:
            open(f'{mx}{pr}/{side}/.runtime', 'w').write(marker)


SIGNED = F.signed_runtime()
GOOD_MARKER = f"{SIGNED['ci_image_id']}\nnode={SIGNED['node']}\n"


class FakeN24:
    RUNTIME = {'name': 'node24', 'node': 'v24.22.2'}


def prep_env(t, prs):
    s = {'bugs': {p: {'sha': 'a' * 40, 'fixes': ['9']} for p in prs}, 'order': list(prs), 'removed': [],
         'group': {p: 'newset4' for p in prs}}
    json.dump(s, open(t + 'set.json', 'w'))
    calls = []
    return calls, Patch((N, 'MX', t + 'mx/'), (N, 'SET_F', t + 'set.json'), (F, 'MANIFEST_F', t + 'man.json'),
                        (F, 'require_n24', lambda: FakeN24), (N, 'log', lambda *a, **k: None),
                        (N, 'prep', lambda prs, *a: calls.append(list(prs))))


def test_runnable_rule():
    mx = tempfile.mkdtemp(prefix='v4n4-mx-') + '/'
    fake_tree(mx, '1', 0)
    fake_tree(mx, '2', 1)
    with Patch((N, 'MX', mx)):
        assert F.runnable('1') and not F.runnable('2') and not F.runnable('3')


def test_prep_refuses_foreign_tree():
    for marker in (None, 'sha256:other\nnode=v24.22.2\n', SIGNED['ci_image_id'] + '\nnode=v26.5.1\n'):
        t = tempfile.mkdtemp(prefix='v4n4-') + '/'
        fake_tree(t + 'mx/', '5', 0, marker)
        calls, p = prep_env(t, ['5'])
        with p:
            try:
                F.prep()
            except SystemExit as e:
                assert 'not made by this driver' in str(e)
            else:
                raise AssertionError(f'foreign tree accepted (marker {marker!r})')
        assert calls == []


def test_prep_resume_after_restart():
    t = tempfile.mkdtemp(prefix='v4n4-') + '/'
    fake_tree(t + 'mx/', '1', 0, GOOD_MARKER)
    fake_tree(t + 'mx/', '2', 0, GOOD_MARKER, sides=('repo',))
    calls, p = prep_env(t, ['1', '2', '3'])
    with p:
        st = F.prep()
        man = json.load(open(t + 'man.json'))
        assert st['ready'] == ['1'] and calls[0] == ['2', '3'], (st, calls)
        assert man['1']['adopted'] and man['1']['preps_started'] == 1 and man['1']['runnable'] is True
        assert man['3']['preps_started'] == 0
        assert st['stop_line'].startswith('FAIL')


def test_prep_counts_finished_try():
    t = tempfile.mkdtemp(prefix='v4n4-') + '/'
    calls, p = prep_env(t, ['7'])
    with p, Patch((N, 'prep', lambda prs, *a: (calls.append(list(prs)), fake_tree(t + 'mx/', '7', 1, GOOD_MARKER)))):
        st = F.prep()
    man = json.load(open(t + 'man.json'))
    assert man['7']['preps_started'] == 2 and man['7']['runnable'] is False and calls == [['7'], ['7']], (man, calls)
    assert '7' in st['failed']


def test_manifest_fix_after_tree_delete():
    """REPORT-NOTE fault: the tree delete must not turn runnable True into False; a failed PR stays False."""
    t = tempfile.mkdtemp(prefix='v4n4-man-') + '/'
    fake_tree(t + 'mx/', '1', 0, GOOD_MARKER)
    fake_tree(t + 'mx/', '2', 1, GOOD_MARKER)
    calls, p = prep_env(t, ['1', '2'])
    with p:
        s = N.load_set()
        F.write_manifest(s, {'1': 1, '2': 1})
        for pr in ('1', '2'):
            for side in ('repo', 'base'):
                F.shutil.rmtree(f'{t}mx/{pr}/{side}')
        man = F.write_manifest(s, {})
        assert man['1']['runnable'] is True and man['2']['runnable'] is False, man
        assert F.prep_status(quiet=True)['ready'] == ['1']


def test_report_and_outcome():
    t = tempfile.mkdtemp(prefix='v4n4-rep-') + '/'
    order = [str(i) for i in range(1, 15)]
    json.dump({'order': order, 'group': {p: 'newset4' for p in order}, 'bugs': {p: {'sha': 'x', 'fixes': ['9']} for p in order}},
              open(t + 'newset-set.json', 'w'))
    fx = lambda g: {'fixes': {'9': {'grade': g}}}
    json.dump({'per': {p: fx(2 if int(p) <= 4 else 0) for p in order[:12]}}, open(t + 'judge.json', 'w'))
    json.dump({'13': {'sha': 'x', 'runnable': False}}, open(t + 'prep-manifest.json', 'w'))
    rec = {'name': 'node24', 'node': 'v24.22.2', 'ci_image_id': 'c', 'agent_image_id': 'a'}
    for p, r in (('1', rec), ('2', dict(rec, agent_image_id='other'))):
        os.makedirs(f'{t}out-l3-newset/{p}')
        json.dump(r, open(f'{t}out-l3-newset/{p}/RUNTIME.json', 'w'))
    ref24 = {'newset3': {'hits': 3, 'n': 8, 'cp95': [0.085, 0.755]}}
    r = F.report(t + 'judge.json', t, rec, ref=rec, v4n24_rows=ref24)
    g = r['groups']['newset4']
    assert (g['hits'], g['n']) == (3, 11) and g['void_runtime'] == ['2'] and g['not_runnable'] == ['13'] and g['not_run'] == ['14']
    assert g['outcome'] == 'no claim: null control not run', g['outcome']
    json.dump({'flag': False}, open(t + 'null-result.json', 'w'))
    g = F.report(t + 'judge.json', t, rec, ref=rec, v4n24_rows=ref24)['groups']['newset4']
    assert g['outcome'].endswith('(reference n < 10)'), g['outcome']
    ok, ref12 = {'flag': False}, {'newset3': {'hits': 3, 'n': 12, 'cp95': [0.05, 0.57]}}
    assert F.outcome({'n': 11, 'cp95': [0.6, 0.95]}, ref12, ok).startswith('v4 differs')
    assert F.outcome({'n': 11, 'cp95': [0.3, 0.7]}, ref12, ok).startswith('no claim of a difference')
    assert F.outcome({'n': 9, 'cp95': [0.8, 0.95]}, ref12, ok).startswith('descriptive')
    assert F.outcome({'n': 20, 'cp95': [0.8, 0.95]}, ref12, {'flag': True}).startswith('no claim: null flag')
    assert not os.path.exists(t + 'report.json')


def test_go_keeps_tree_for_base1():
    t = tempfile.mkdtemp(prefix='v4n4-go-') + '/'
    fake_tree(t + 'mx/', '1', 0, GOOD_MARKER)
    fake_tree(t + 'mx/', '2', 1, GOOD_MARKER)
    calls, p = prep_env(t, ['1', '2'])
    json.dump({x: {'sha': 'a' * 40} for x in ('1', '2')}, open(t + 'man.json', 'w'))

    class L3:
        safe_review = None
        total_spent = staticmethod(lambda: 0.0)

        class R:
            class QUOTA_STOP:
                is_set = staticmethod(lambda: False)
    ran, dropped = [], []
    with p, Patch((N, 'install', lambda tag: {'L3': L3}), (N, 'pr_result', lambda L, t_, pr: 'complete' if pr == '1' else 'incomplete'),
                  (N, 'attempts', lambda: {}), (N, 'run', lambda prs, *a: ran.append(list(prs))),
                  (F.F1, 'drop_tree', lambda pr: dropped.append(pr)), (F, 'B1_AGENT_D', t + 'b1/'), (F, 'B1_ATT_F', t + 'b1att.json')):
        F.go(8, 2, True)
        assert ran == [] and dropped == [], (ran, dropped)   # 1: v4 complete, base1 not final -> tree kept; 2: not runnable
        os.makedirs(t + 'b1/1')
        for f in ('summary.json', 'alerts.json'):
            open(t + 'b1/1/' + f, 'w').write('{}')
        F.go(8, 2, True)
        assert dropped == ['1'], dropped


def test_go_skips_not_runnable():
    t = tempfile.mkdtemp(prefix='v4n4-go2-') + '/'
    fake_tree(t + 'mx/', '1', 0, GOOD_MARKER)
    fake_tree(t + 'mx/', '2', 1, GOOD_MARKER)
    calls, p = prep_env(t, ['1', '2'])
    json.dump({x: {'sha': 'a' * 40} for x in ('1', '2')}, open(t + 'man.json', 'w'))

    class L3:
        safe_review = None
        total_spent = staticmethod(lambda: 0.0)

        class R:
            class QUOTA_STOP:
                is_set = staticmethod(lambda: False)
    ran = []
    with p, Patch((N, 'install', lambda tag: {'L3': L3}), (N, 'pr_result', lambda *a: 'incomplete'),
                  (N, 'attempts', lambda: {}), (N, 'run', lambda prs, *a: ran.append(list(prs))),
                  (F.F1, 'drop_tree', lambda pr: None)):
        F.go(8, 2, False)
    assert ran == [['1']], ran


def test_newset4_record():
    t = tempfile.mkdtemp(prefix='v4n4-rec-') + '/'
    json.dump({'amendments': [{'id': 'A4', 'files': {'SET.json': 'x'}}]}, open(t + 'nf.json', 'w'))
    open(t + 'FREEZE.json', 'w').write('{}')
    open(t + 'PLAN.md', 'w').write('x')
    with Patch((F, 'NS4_FREEZE', t + 'nf.json'), (N, 'FREEZE_F', t + 'FREEZE.json'), (N, 'PLAN_F', t + 'PLAN.md'),
               (N, 'freeze', lambda by: None)):
        assert not F.ns4_record_ok()
        F.freeze('test')
        assert F.ns4_record_ok() and json.load(open(t + 'nf.json'))['amendments'][-1]['id'] == 'A2'
        open(t + 'FREEZE.json', 'w').write('{"x": 1}')
        assert not F.ns4_record_ok()


def test_null2_cap_fits_34_pairs():
    import run_v4n4_null2 as Z
    assert 34 * Z.Q.PER_PR_USD <= Z.Q.NULL2_CAP == 12.0 and Z.Q.SEED == N.SEED and Z.Q.SETS[-1] == 'newset4'
    assert Z.Q.PAIRS_F == N.NR + 'null2-pairs.json' and Z.Q.OUT_D == HERE + 'v4n4-null2/'


def test_paid_outputs_sees_base1():
    t = tempfile.mkdtemp(prefix='v4n4-po-') + '/'
    with Patch((F, 'B1_AGENT_D', t + 'b1/'), (F, '_paid', lambda: False)):
        assert not F.paid_outputs()
        os.makedirs(t + 'b1/5/agents')
        open(t + 'b1/5/agents/BASE1.json', 'w').write('{}')
        assert F.paid_outputs()


if __name__ == '__main__':
    fails = 0
    for k, f in sorted(globals().items()):
        if k.startswith('test_') and callable(f):
            try:
                f()
                print('ok  ', k)
            except Exception as e:   # noqa: BLE001
                fails += 1
                print('FAIL', k, type(e).__name__, e)
    print('failures', fails)
    sys.exit(1 if fails else 0)
