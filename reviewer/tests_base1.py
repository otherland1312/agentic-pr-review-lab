"""Unit tests for base1.py (PLAN-V4N4.md section B). $0, no docker, no model, no write in a run dir or a tree root.
    python3 tests_base1.py"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
os.environ.setdefault('FA_OUT_DIR', tempfile.mkdtemp(prefix='base1-fa-'))
import base1 as B   # noqa: E402
from tests_v4n4 import Patch, fake_tree, prep_env, GOOD_MARKER   # noqa: E402

N, V = B.N, B.V


def last_json(text, key):   # the run.last_json rule, small copy for the test (no run.py import)
    pos = text.rfind(f'"{key}"')
    for i in range(pos, -1, -1):
        if text[i] == '{':
            try:
                o, end = json.JSONDecoder().raw_decode(text[i:])
            except Exception:
                continue
            if isinstance(o, dict) and key in o:
                return o
    return None


def test_prompt_is_generic():
    t = (B.SYSTEM + B.PROMPT).lower()
    for w in ('lens', 'dossier', 'checklist', 'n8n', 'workflow', 'node', 'expression', 'migration', 'scope',
              'credential', 'frontend', 'idea', 'trigger', '#'):
        assert w not in t, w
    assert 'review this pr for bugs that the change brings in' in t and 'file, line and reason' in t
    assert '/scratch/findings.json' in t and 'only the changed packages and their dependencies are built' in t
    assert B.MODEL == 'opus' and B.EFFORT == 'high' and B.B1_TURNS == 100 and B.MAX_BUGS == 10
    assert B.N.TAGS[-2:] == ('base1', 'base1all')


def test_arm_order():
    prs = [str(40000 + i) for i in range(200)]
    first = [B.arm_first(p) for p in prs]
    assert first == [B.arm_first(p) for p in prs] and set(first) == {'v4', 'base1'}
    assert 70 <= first.count('v4') <= 130


def test_k_rule():
    assert B.k_rule([]) is None and B.k_rule([0, 0]) == 1 and B.k_rule([3, 4]) == 4 and B.k_rule([2, 2, 2]) == 2 and B.k_rule([25]) == 10


def test_mcnemar_and_verdict():
    assert abs(B.mcnemar(10, 2) - 0.0386) < 1e-3 and abs(B.mcnemar(5, 0) - 0.0625) < 1e-4 and B.mcnemar(0, 0) == 1.0
    assert B.mcnemar(3, 3) == 1.0
    nf = {'v4': False, 'base1': False}
    assert B.verdict(10, 2, 30, nf) == 'v4 better'
    assert B.verdict(2, 10, 30, nf) == 'baseline better'
    assert B.verdict(5, 0, 30, nf) == 'no difference shown'
    assert B.verdict(10, 2, 9, nf).startswith('descriptive')
    assert B.verdict(10, 2, 30, {'v4': False, 'base1': True}).startswith('no claim')
    assert B.verdict(10, 2, 30, {'v4': None, 'base1': False}) == 'no claim: null control missing in v4'


def test_parse_bugs():
    out = 'text {"bugs": [{"file": "/repo/a.ts", "line": "12", "reason": "x  breaks"}, {"file": "b.ts", "reason": ""}, ' \
          '{"file": "./c.ts", "line": 3, "reason": "' + 'y' * 1500 + '"}] }'
    pb = lambda txt: B.parse_bugs(last_json(txt, 'bugs'))
    al, ok = pb(out)
    assert ok and [a['file'] for a in al] == ['a.ts', 'c.ts'] and al[0]['line'] == 12 and al[0]['problem'] == 'x breaks'
    assert len(al[1]['problem']) == 1000 and [a['iid'] for a in al] == ['b1-0', 'b1-1']
    many = json.dumps({'bugs': [{'file': f'f{i}.ts', 'line': i, 'reason': 'r'} for i in range(15)]})
    assert len(pb(many)[0]) == 10
    assert pb('no json') == ([], False) and B.parse_bugs(None) == ([], False)
    assert pb('{"bugs": []}') == ([], True)


def fake_s0(pr, d):
    os.makedirs(f'{d}/pub/hunks', exist_ok=True)
    for f in ('pr.md', 'files.txt', 'diff.patch', 's0.md'):
        open(f'{d}/pub/{f}', 'w').write(f)
    return {}


def fake_parse_out(d, r, key):   # the run.parse_out rule: answer JSON, else keep/<role>/scratch/findings.json
    js = last_json(r.get('output') or '', key)
    fp = f"{d}/keep/{r.get('role')}/scratch/findings.json"
    if js is None and os.path.isfile(fp):
        js = last_json(open(fp).read(), key)
        if js is not None:
            js['_salvaged'] = True
    return js


class FakeR:
    QUOTA_STOP = type('E', (), {'is_set': staticmethod(lambda: False)})
    s0 = staticmethod(fake_s0)
    parse_out = staticmethod(fake_parse_out)


def fake_l3(result):
    class L3:
        GO = {'on': False}

        class NeedGo(Exception):
            pass
        calls = []

        @staticmethod
        def call_checked(pr, d, role, system, prompt, prdir, model, budget, turns, cap, stage, effort='high'):
            L3.calls.append((pr, role, model, budget, turns, cap, effort, sorted(os.listdir(prdir))))
            if not L3.GO['on']:
                raise L3.NeedGo('no --go')
            os.makedirs(d + '/agents', exist_ok=True)
            json.dump({'usage': {'usd': 1.5}}, open(d + '/agents/BASE1.json', 'w'))
            return result

        is_void = staticmethod(lambda r: bool((r.get('void') or {}).get('real')))

        @staticmethod
        def agent_spent(d, include_old=False):
            f = d + '/agents/BASE1.json'
            return json.load(open(f))['usage']['usd'] if os.path.exists(f) else 0.0
    return L3


class FakeN24mod:
    @staticmethod
    def stamp(d):
        return {}


def env(t):
    return Patch((B, 'B1_D', t + 'b1/'), (B, 'ATT_F', t + 'att.json'), (B, 'LEDGER_F', t + 'led.json'),
                 (N, 'log', lambda *a, **k: None), (N, 'require_freeze', lambda: None))


def test_one_pr_paths():
    sys.modules['n24'] = FakeN24mod
    t = tempfile.mkdtemp(prefix='base1-one-') + '/'
    S = {'bugs': {'5': {'sha': 'a' * 40}}}
    ok = {'output': '{"bugs": [{"file": "a.ts", "line": 1, "reason": "r"}]}', 'usage': {'turns': 7}, 'subtype': 'success', 'role': 'BASE1'}
    with env(t):
        L3 = fake_l3(ok)
        assert B.one_pr({'L3': L3, 'R': FakeR, 'S': S}, '5', False) == 'needgo' and not os.path.exists(t + 'att.json')
        assert L3.calls[0][1:7] == ('BASE1', 'opus', 10.0, 100, 10.0, 'high') and L3.calls[0][7] == ['diff.patch', 'files.txt', 'hunks', 'pr.md', 's0.md']
        L3.GO['on'] = True
        assert B.one_pr({'L3': L3, 'R': FakeR, 'S': S}, '5', True) == 'complete' and B.done('5')
        sm = json.load(open(t + 'b1/5/summary.json'))
        assert sm['n_alerts'] == 1 and sm['usd'] == 1.5 and sm['parse_ok']
        assert json.load(open(t + 'att.json'))['5'][-1]['result'] == 'complete'
        assert B.spent(L3) == 1.5
        Lv = fake_l3(dict(ok, void={'real': True}))
        Lv.GO['on'] = True
        assert B.one_pr({'L3': Lv, 'R': FakeR, 'S': {'bugs': {'6': {'sha': 'b' * 40}}}}, '6', True) == 'complete'
        assert json.load(open(t + 'b1/6/alerts.json')) == []   # void after the re-run loses its alerts (v4 rule)
        Li = fake_l3({'infra_fail': True, 'quota': False})
        Li.GO['on'] = True
        assert B.one_pr({'L3': Li, 'R': FakeR, 'S': {'bugs': {'7': {'sha': 'c' * 40}}}}, '7', True) == 'infra'
        assert os.path.exists(t + 'b1/7/FAILED') and not B.done('7')
        # salvage: a turn stop gives no answer text; the findings file keeps the bugs found so far
        os.makedirs(t + 'b1/8/keep/BASE1/scratch')
        json.dump({'bugs': [{'file': 'z.ts', 'line': 4, 'reason': 'q'}]}, open(t + 'b1/8/keep/BASE1/scratch/findings.json', 'w'))
        Ls = fake_l3({'output': '', 'subtype': 'error_max_turns', 'role': 'BASE1'})
        Ls.GO['on'] = True
        assert B.one_pr({'L3': Ls, 'R': FakeR, 'S': {'bugs': {'8': {'sha': 'd' * 40}}}}, '8', True) == 'complete'
        sm = json.load(open(t + 'b1/8/summary.json'))
        assert sm['salvaged'] and sm['parse_ok'] and sm['n_alerts'] == 1 and B.broken() == []
        Ln = fake_l3({'output': 'no json', 'subtype': 'success', 'role': 'BASE1'})
        Ln.GO['on'] = True
        B.one_pr({'L3': Ln, 'R': FakeR, 'S': {'bugs': {'9': {'sha': 'e' * 40}}}}, '9', True)
        assert B.broken() == ['9']


def test_run_base1_cap_and_attempts():
    sys.modules['n24'] = FakeN24mod
    t = tempfile.mkdtemp(prefix='base1-cap-') + '/'
    S = {'bugs': {p: {'sha': 'a' * 40} for p in ('1', '2', '3')}}
    with env(t), Patch((B, 'B1_TOTAL_CAP', 37.0)):   # 37 - $25 judge reserve = 12 for agents
        L3 = fake_l3({'infra_fail': True})
        B.run_base1({'L3': L3, 'R': FakeR, 'S': S}, ['1'], 1, True)
        assert [r['result'] for r in json.load(open(t + 'att.json'))['1']] == ['infra'] * 3   # max 3 infra attempts
        L3b = fake_l3({'output': '{"bugs": []}'})
        B.run_base1({'L3': L3b, 'R': FakeR, 'S': S}, ['2', '3'], 1, True)
        assert B.done('2') and not B.done('3'), 'cap: 1.5 spent + 10 > 12 stops PR 3'


def test_go_both_order_and_drop():
    t = tempfile.mkdtemp(prefix='base1-go-') + '/'
    prs = ['11', '12', '13', '14', '15', '16']
    for p in prs:
        fake_tree(t + 'mx/', p, 0, GOOD_MARKER)
    calls, p = prep_env(t, prs)
    json.dump({x: {'sha': 'a' * 40} for x in prs}, open(t + 'man.json', 'w'))
    done = {'v4': set(), 'b1': set()}
    seq = []

    class L3:
        safe_review = None
        total_spent = staticmethod(lambda: 0.0)
        agent_spent = staticmethod(lambda d, include_old=False: 0.0)
        CAP_PR, DUP_RESERVE, TOTAL_CAP = 13.0, 1.0, 0.0

        class R:
            class QUOTA_STOP:
                is_set = staticmethod(lambda: False)

    def v4run(ps, *a):
        seq.extend(('v4', x) for x in ps)
        done['v4'].update(ps)

    def b1run(I, ps, *a):
        seq.extend(('base1', x) for x in ps)
        done['b1'].update(ps)
    dropped = []
    with p, env(t), Patch((V, 'MANIFEST_F', t + 'man.json'), (V, 'require_n24', lambda: None),
                          (N, 'install', lambda tag: {'L3': L3}), (N, 'attempts', lambda: {}),
                          (N, 'pr_result', lambda L, tg, x: 'complete' if x in done['v4'] else 'incomplete'),
                          (B, 'done', lambda x: x in done['b1']), (V, 'base1_final', lambda x: x in done['b1']),
                          (N, 'run', v4run), (B, 'run_base1', b1run), (B.F1, 'drop_tree', lambda x: dropped.append(x))):
        B.go_both(8, 2, True)
        assert L3.TOTAL_CAP == N.NS_TOTAL_CAP - V.V4_JUDGE_RESERVE == 344.0
    for x in prs:
        arms = [a for a, y in seq if y == x]
        assert arms[0] == B.arm_first(x) and sorted(arms) == ['base1', 'v4'], (x, arms)
    assert sorted(dropped) == sorted(prs)


def test_cap_stop_both_arms():
    class L3:
        CAP_PR, DUP_RESERVE, TOTAL_CAP = 13.0, 1.0, 344.0
        total_spent = staticmethod(lambda: 331.0)
    t = tempfile.mkdtemp(prefix='base1-capstop-') + '/'
    with env(t):
        assert B.cap_stop(L3).startswith('v4 cap') and B.cap_stop(L3, v4_todo=False) is None
        L3.total_spent = staticmethod(lambda: 10.0)
        N.jdump({'judge-base1': B.B1_TOTAL_CAP - B.B1_JUDGE_RESERVE - 5}, t + 'led.json')
        assert B.cap_stop(L3).startswith('base1 cap') and B.cap_stop(L3, b1_todo=False) is None


def test_make_k_and_files():
    t = tempfile.mkdtemp(prefix='base1-make-') + '/'
    order = ['1', '2', '3']
    S = {'order': order, 'bugs': {p: {'sha': 'a', 'fixes': ['9']} for p in order}}

    class L3:
        out_dir = staticmethod(lambda tag: f'{t}out-l3-{tag}/')
    for p, n in (('1', 1), ('2', 4), ('3', 2)):
        N.jdump([{'file': 'x'}] * n, f'{t}out-l3-newsetall/{p}/alerts.json')
        N.jdump([{'file': f'f{i}', 'line': i, 'problem': 'r', 'iid': f'b1-{i}'} for i in range(5)], f'{t}b1/{p}/alerts.json')
        N.jdump({'usd': 1}, f'{t}b1/{p}/summary.json')
    with env(t), Patch((N, 'install', lambda tag: {'L3': L3, 'S': S}), (N, 'pr_result', lambda *a: 'complete'),
                       (N, 'attempts', lambda: {}), (V, 'MANIFEST_F', t + 'man.json'), (B, 'K_F', t + 'k.json'),
                       (N, 'NR', t)):
        out = B.make()
        assert out['K'] == 3 and out['v4_mean'] == 2.333
        assert len(json.load(open(t + 'out-l3-base1/2/alerts.json'))) == 3
        assert len(json.load(open(t + 'out-l3-base1all/2/alerts.json'))) == 5
        os.makedirs(t + 'step5-judge')
        open(t + 'step5-judge/l3-l3base1.json', 'w').write('{}')
        try:
            B.make()
        except SystemExit as e:
            assert 'judge input is fixed' in str(e)
        else:
            raise AssertionError('make after a base1 judge output')


def test_open_prs():
    s = {'order': ['1', '2', '3', '4']}
    op = B.open_prs(s, {'1', '2'}, {'1'}, {'4': {'runnable': False}}, {}, {'2': 'infra-final'})
    assert op == ['3'], op


def test_report_paired():
    t = tempfile.mkdtemp(prefix='base1-rep-') + '/'
    order = [str(i) for i in range(1, 13)]
    json.dump({'order': order, 'bugs': {p: {'sha': 'x', 'fixes': ['9']} for p in order}}, open(t + 'newset-set.json', 'w'))
    fx = lambda g: {'fixes': {'9': {'grade': g}}}
    v4h, b1h = {'1', '2', '3', '4', '5'}, {'1', '6'}
    os.makedirs(t + 'step5-judge')
    json.dump({'per': {p: fx(2 if p in v4h else 0) for p in order}}, open(t + 'step5-judge/l3-l3newsetall.json', 'w'))
    json.dump({'per': {p: fx(2 if p in b1h else 0) for p in order[:11]}}, open(t + 'step5-judge/l3-l3base1.json', 'w'))
    json.dump({'per': {p: fx(2 if p in b1h | {'7'} else 0) for p in order[:11]}}, open(t + 'step5-judge/l3-l3base1all.json', 'w'))
    for p in order:
        N.jdump([{}] * 2, f'{t}out-l3-newsetall/{p}/alerts.json')
        N.jdump([{}], f'{t}out-l3-base1/{p}/alerts.json')
    json.dump({'flag': False}, open(t + 'null-result.json', 'w'))
    json.dump({'flag': False}, open(t + B.NULL_OUT, 'w'))
    rec = {'node': 'v', 'ci_image_id': 'c', 'agent_image_id': 'a'}
    r = B.report(t, rec)
    pp = r['paired_PRIMARY']
    assert pp['unpaired'] == {'12': ['judged', 'not run or not judged']} and r['base1_ends']['complete'] == 0
    assert r['pub_differs'] == [] and r['arms']['v4 (all alerts)']['usd_per_pr_mean'] == 0
    assert pp['n_pairs'] == 11 and pp['v4_only (b)'] == 4 and pp['base1_only (c)'] == 1 and pp['both_hit'] == 1
    assert pp['verdict'] == 'no difference shown' and abs(pp['mcnemar_exact_p'] - 0.375) < 1e-3
    a = r['arms']
    assert (a['v4 (all alerts)']['hits'], a['v4 (all alerts)']['n']) == (5, 12)
    assert a['v4 (all alerts)']['alerts_per_pr_mean'] == 2.0 and a['base1 first K (PRIMARY)']['alerts_per_pr_mean'] == 1.0
    assert a['base1 all (secondary)']['hits'] == 3
    os.remove(t + B.NULL_OUT)
    assert B.report(t, rec)['paired_PRIMARY']['verdict'] == 'no claim: null control missing in base1'


if __name__ == '__main__':
    fails = 0
    for k, f in sorted(globals().items()):
        if k.startswith('test_') and callable(f):
            try:
                f()
                print('ok  ', k)
            except Exception as e:   # noqa: BLE001
                fails += 1
                import traceback
                print('FAIL', k, type(e).__name__, e, traceback.format_exc()[-800:])
    print('failures', fails)
    sys.exit(1 if fails else 0)
