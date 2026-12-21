"""Unit tests for fresh_run_v3.py (DESIGN-L3V3.md sections 7-8). $0, no docker, no model, no set-3 data, no write in a
stored run dir.
    python3 tests_fresh_v3.py"""
import json, os, re, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
os.environ.setdefault('FA_OUT_DIR', tempfile.mkdtemp(prefix='frv3-fa-'))
import fresh_run_v3 as F   # noqa: E402
import l3v3 as V3          # noqa: E402
import l3_run as L         # noqa: E402
import prompts_l3v3 as P3  # noqa: E402

L.QGUARD['on'] = False


class Patch:
    """Set attributes for one block and put them back."""
    def __init__(self, *triples):
        self.t = triples

    def __enter__(self):
        self.old = [(o, k, getattr(o, k)) for o, k, _ in self.t]
        for o, k, v in self.t:
            setattr(o, k, v)

    def __exit__(self, *a):
        for o, k, v in self.old:
            setattr(o, k, v)


def tmp_out():
    root = tempfile.mkdtemp(prefix='frv3-')
    return root, (lambda t: f'{root}/out-l3-{t}/')


# ---------------- arm order, start gate ----------------
def test_arm_order():
    import hashlib
    for pr in ('1', '36716', '40337', '99999'):
        h = int(hashlib.sha256(f'20261029-l3v3|{pr}'.encode()).hexdigest(), 16)
        assert F.arm_order(pr) == (('A', 'B') if h % 2 == 0 else ('B', 'A'))
    seen = {F.arm_order(str(p)) for p in range(40)}
    assert seen == {('A', 'B'), ('B', 'A')}


def test_start_need():
    assert L.CAP_PR == 13.0 and L.DUP_RESERVE == 1.0 and V3.EXPLORER_USD == 1.6
    assert round(F.start_need(0), 6) == 29.6 and round(F.start_need(2), 6) == round(3 * 29.6, 6)


# ---------------- masking and blind judge items ----------------
def test_mask():
    t, n = F.mask('See the Repo context brief: the explorer found it; brief note. Briefly, EXPLORER.')
    assert n == 5, n   # phrase once, explorer, brief, Brief(ly), EXPLORER
    assert not re.search(r'brief|explorer', t, re.I) and t.count(F.MASK_TO) == 5
    assert F.mask('') == ('', 0) and F.mask(None) == ('', 0)


def write_arm(out, tag, pr, alerts, extra=None):
    d = out(tag) + pr
    os.makedirs(d, exist_ok=True)
    json.dump(alerts, open(f'{d}/alerts-all.json', 'w'))
    json.dump(alerts[:3], open(f'{d}/alerts.json', 'w'))
    json.dump({'pr': pr, 'usd': 8.0, **(extra or {})}, open(f'{d}/summary.json', 'w'))
    return d


def test_judge_items_blind_and_paired():
    root, out = tmp_out()
    al_a = [{'file': 'a.ts', 'line': 1, 'problem': 'x is null', 'iid': 'i1'}]
    al_b = [{'file': 'a.ts', 'line': 1, 'problem': 'per the Repo context brief, x is null', 'iid': 'i1'},
            {'file': 'b.ts', 'line': 2, 'problem': 'explorer saw a caller', 'iid': 'i2'}]
    with Patch((L, 'out_dir', out)):
        write_arm(out, 'v3a', '1', al_a)
        write_arm(out, 'v3b', '1', al_b)
        write_arm(out, 'v3a', '2', [])
        write_arm(out, 'v3b', '2', [{'file': 'c.ts', 'line': 3, 'problem': 'p', 'iid': 'i3'}])
        prompt = lambda pr, al, fx: f'## Findings on PR #{pr}\n{json.dumps(al)}\n\nFIX {fx}'
        items, km, masks = F.build_judge_items(['1', '2'], lambda pr: ['f' + pr], prompt)
        assert masks == {'A': 0, 'B': 2}
        assert sorted(km.values()) == [('A', '1', 'f1', False), ('B', '1', 'f1', False), ('B', '2', 'f2', False)], \
            'same fixes for both arms; no call for an arm with 0 alerts'
        for it in items:
            assert re.fullmatch(r'[0-9a-f]{16}', it['id'])
            assert not re.search(r'brief|explorer|v3a|v3b|arm', it['prompt'], re.I), it['prompt']
        items2, _, _ = F.build_judge_items(['1', '2'], lambda pr: ['f' + pr], prompt)
        assert [i['id'] for i in items] == [i['id'] for i in items2], 'seeded order'
        nul = {'1': ('9', 'f9'), '2': ('8', 'f8')}
        ni, nkm, _ = F.build_judge_items(['1', '2'], lambda pr: ['f' + pr], prompt, nul)
        assert sorted(nkm.values()) == [('A', '1', 'f9', True), ('B', '1', 'f9', True), ('B', '2', 'f8', True)], \
            'null: the same wrong fix for both arms; flagged PRs only'
        assert not set(km) & set(nkm)
    shutil.rmtree(root)


# ---------------- decision code ----------------
def test_mcnemar_thresholds():
    for c, bmin in ((0, 4), (1, 6), (2, 7), (3, 9), (4, 10)):
        assert F.mcnemar_p(bmin, c) <= 0.10 < F.mcnemar_p(bmin - 1, c), (c, bmin)
    assert F.mcnemar_p(0, 0) == 1.0 and abs(F.mcnemar_p(4, 0) - 1 / 16) < 1e-12


def M(**kw):
    m = {'null_yes_A': 1, 'null_yes_B': 1, 'usd_A': 8.4, 'usd_B': 9.8, 'alerts_A': 10.0, 'alerts_B': 11.0, 'b3': 1, 'c3': 1}
    m.update(kw)
    return m


def test_decide_outcomes():
    d = F.decide(25, 6, 1, M())
    assert d['outcome'] == 'ADOPT' and all(d['guards'].values())
    d = F.decide(25, 3, 1, M())
    assert d['outcome'] == 'NOT SHOWN (direction positive)' and F.NOT_SHOWN_LINE in d['line']
    assert 'about 4 of 10 runs' in F.NOT_SHOWN_LINE and 'n = 25' in F.NOT_SHOWN_LINE
    assert F.decide(25, 2, 2, M())['outcome'] == 'REJECT'
    assert F.decide(25, 1, 3, M())['outcome'] == 'REJECT'
    assert F.decide(25, 4, 0, M())['outcome'] == 'ADOPT'
    assert F.decide(25, 3, 0, M())['outcome'] == 'NOT SHOWN (direction positive)', 'b - c >= 2 but p > 0.10'
    for bad, g in ((dict(null_yes_B=3), 'G1_null'), (dict(usd_B=11.41), 'G2_cost'), (dict(alerts_B=13.01), 'G3_alerts'),
                   (dict(c3=3, b3=1), 'G4_top3')):
        d = F.decide(25, 6, 1, M(**bad))
        assert d['outcome'] == 'REJECT' and not d['guards'][g] and g in d['line'], (bad, d)
        assert F.decide(25, 3, 1, M(**bad))['outcome'] == 'REJECT', 'NOT SHOWN also needs the guards'
    edge = F.guards(M(null_yes_B=2, usd_B=11.4, alerts_B=13.0, c3=2, b3=1))
    assert all(edge.values()), 'limits are inclusive'
    d = F.decide(19, 9, 0, M())
    assert d['outcome'] == 'DESCRIPTIVE ONLY'


def test_paired_table():
    prs = ['1', '2', '3', '4', '5']
    ha = {'1': True, '2': True, '3': False, '4': False, '5': False}
    hb = {'1': True, '2': False, '3': True, '4': True, '5': False}
    assert F.paired_table(ha, hb, prs) == {'a': 1, 'b': 2, 'c': 1, 'd': 1}


def test_gonogo_rule():
    assert F.GONOGO_PRS == ('36716', '40337', '36558', '39919', '39169', '40547') and F.GONOGO_MIN_YES == 2
    v = dict.fromkeys(F.GONOGO_PRS, 'no')
    assert F.gonogo_decide(v)['decision'] == 'NO-GO'
    v['36716'] = 'yes'
    v['40337'] = 'partial'
    v['36558'] = 'partial'
    assert F.gonogo_decide(v)['decision'] == 'NO-GO', 'partial does not count'
    v['39919'] = 'yes'
    d = F.gonogo_decide(v)
    assert d['decision'] == 'GO' and d['yes'] == 2 and 'weak' in d['line']
    assert F.gonogo_parse('text {"verdict": "partial", "entry": "", "reason": "r"}') == 'partial'
    assert F.gonogo_parse('{"verdict": "no"} then {"verdict": "yes"}') == 'yes', 'the last JSON counts'
    assert F.gonogo_parse('no json') == 'no'


def test_gonogo_judge_text_general():
    """The go/no-go judge text names no PR, file or identifier (overfit rule) and asks for the verdict only."""
    t = F.GONOGO_SYS
    assert not re.search(r'\d{4,}', t) and '"verdict": "yes|partial|no"' in t
    assert not re.search(r'\b[a-z]+[A-Z]\w+\b', t), 'no camelCase identifier'


def test_gonogo_report_states():
    root, out = tmp_out()
    with Patch((L, 'out_dir', out)):
        for pr, st in zip(F.GONOGO_PRS, ('OK', 'OK', 'EMPTY', 'OK', 'PARSE', 'OK')):
            os.makedirs(f'{F.gonogo_dir(pr)}/explorer')
            json.dump({'state': st, 'targets': [1, 2], 'n_kept': 3 if st == 'OK' else 0, 'n_checked': 4, 'n_quote_ok': 4},
                      open(f'{F.gonogo_dir(pr)}/explorer/brief.json', 'w'))
        r = F.gonogo_report()
        assert not r['complete'] and 'decision' not in r, 'no verdicts yet: no decision'
        os.makedirs(out(F.GONOGO_TAG) + 'judge')
        v = {'36716': 'yes', '40337': 'no', '39919': 'yes', '40547': 'partial', '36558': 'yes'}   # 36558: no OK brief
        json.dump({'verdicts': v, 'outputs': {}, 'usd': 0.5}, open(out(F.GONOGO_TAG) + 'judge/result.json', 'w'))
        r = F.gonogo_report()
        assert r['complete'] and r['per_pr']['36558']['verdict'] == 'no' and r['per_pr']['39169']['verdict'] == 'no'
        assert r['decision']['decision'] == 'GO' and r['decision']['yes'] == 2
        assert os.path.exists(out(F.GONOGO_TAG) + 'GONOGO.json')
    shutil.rmtree(root)


# ---------------- shared P0 ----------------
def fake_stage_p0(calls):
    def f(pr, d):
        calls.append(d)
        os.makedirs(f'{d}/pub', exist_ok=True)
        os.makedirs(f'{d}/dossier', exist_ok=True)
        os.makedirs(f'{d}/s0', exist_ok=True)
        open(f'{d}/pub/dossier.md', 'w').write('# d\n\n## Changed symbols and readers outside the diff\n- x\n\n## End\n')
        open(f'{d}/pub/diff.patch', 'w').write('diff\n')
        open(f'{d}/dossier/{pr}.md', 'w').write(open(f'{d}/pub/dossier.md').read())
        open(f'{d}/s0/x.log', 'w').write('s0')
        json.dump({'ok': 1}, open(f'{d}/s0.json', 'w'))
        json.dump({'pr': pr, 'jobs': []}, open(f'{d}/p0.json', 'w'))
        return {'pr': pr}
    return f


def test_shared_p0_both_orders_and_resume():
    root, out = tmp_out()
    calls = []
    with Patch((L, 'out_dir', out), (L, 'stage_p0', fake_stage_p0(calls)), (L, 'patch_run', lambda: None),
               (L, 'install_harness_env', lambda: None)):
        V3.configure(explorer=True, roots=[out('v3b')])
        try:
            for pr in ('1', '2'):
                F.p0_shared(pr)
                assert calls[-1] == F.arm_dir('A', pr), 'P0 runs in the arm-A dir'
                ok, diff = F.pub_equal_except_dossier(pr)
                assert ok and diff == [], diff
            assert len(calls) == 2
            b = F.arm_dir('B', '1')
            md = V3.insert_brief(open(f'{b}/pub/dossier.md').read(), P3.BRIEF_HEAD + '\nx')
            open(f'{b}/pub/dossier.md', 'w').write(md)
            p0 = json.load(open(f'{b}/p0.json'))
            p0['v3'] = {'brief_sha': 'abc'}
            json.dump(p0, open(f'{b}/p0.json', 'w'))
            F.p0_shared('1')
            assert len(calls) == 2, 'a cached arm-A P0 is not run again'
            assert json.load(open(f'{b}/p0.json'))['v3'] == {'brief_sha': 'abc'}, 'a resume keeps the arm-B p0.json'
            ok, diff = F.pub_equal_except_dossier('1')
            assert ok and diff == ['dossier.md'], 'only dossier.md differs, by the brief section'
            open(f'{b}/pub/diff.patch', 'w').write('other\n')
            assert not F.pub_equal_except_dossier('1')[0]
            V3.configure(explorer=True, roots=None)
            try:
                F.p0_shared('3')
                raise AssertionError('arm flag on in the arm-A dir must stop')
            except AssertionError as e:
                assert 'arm flag' in str(e)
        finally:
            V3.configure()
    shutil.rmtree(root)


def test_run_pair_leak_guard_and_order():
    root, out = tmp_out()
    trees = {}
    ran = []
    with Patch((L, 'out_dir', out), (V3, 'trees_of', lambda pr: trees[pr]), (F, 'p0_shared', lambda pr: {'pr': pr}),
               (F, 'run_arm', lambda pr, arm, paid: ran.append((pr, arm)) or 'complete')):
        for pr in ('1', '2'):
            trees[pr] = {'repo': f'{root}/{pr}/repo', 'base': f'{root}/{pr}/base'}
            os.makedirs(trees[pr]['repo']); os.makedirs(trees[pr]['base'])
        os.makedirs(f'{root}/2/repo/.git')
        F.run_pair('1', False)
        assert ran == [('1', a) for a in F.arm_order('1')]
        try:
            F.run_pair('2', False)
            raise AssertionError('no stop')
        except AssertionError as e:
            assert '.git' in str(e)
    shutil.rmtree(root)


# ---------------- attribution ----------------
def test_attribution_link():
    locs = {'packages/b/src/caller.ts:2'}
    quotes = [L.norm('export const firstItem = () => loadItems(10)[0];')]
    assert F.linked('see packages/b/src/caller.ts:2 for it', locs, quotes)
    assert F.linked('code: export const firstItem = () =>   loadItems(10)[0];', locs, quotes)
    assert not F.linked('packages/b/src/caller.ts:20', {'packages/b/src/caller.ts:2'} - {'packages/b/src/caller.ts:2'}, [])


# ---------------- freeze, decision hash, run_w92 ----------------
def test_decision_sha_and_freeze_check():
    h = F.decision_sha()
    assert h == F.decision_sha() and len(h) == 64
    old = dict(F.DECISION_CONST)
    F.DECISION_CONST['GONOGO_MIN_YES'] = 1
    try:
        assert F.decision_sha() != h, 'a change of a decision constant changes the hash'
    finally:
        F.DECISION_CONST.clear(); F.DECISION_CONST.update(old)
    tmp = tempfile.mkdtemp(prefix='frv3fz-')
    with Patch((F, 'FREEZE_F', tmp + '/FZ.json')):
        assert F.check_freeze(False) == ['no FREEZE-L3V3.json']
        json.dump({'sha256': {'l3v3.py': F.sha_f(HERE + 'l3v3.py'), 'prompts_l3v3.py': '0' * 64},
                   'decision_sha256': h, 'amendments': []}, open(tmp + '/FZ.json', 'w'))
        assert F.check_freeze(False) == ['prompts_l3v3.py: hash differs']
        fz = json.load(open(tmp + '/FZ.json'))
        fz['amendments'] = [{'why': 'test', 'sha256': {'prompts_l3v3.py': F.sha_f(HERE + 'prompts_l3v3.py')}}]
        json.dump(fz, open(tmp + '/FZ.json', 'w'))
        assert F.check_freeze(False) == [], 'an amendment updates the hash'
    shutil.rmtree(tmp)


def test_freeze_file_list():
    fs = F.freeze_files()
    for f in ('l3v3.py', 'prompts_l3v3.py', 'tests_l3v3.py', 'l3v1.py', 'prompts_l3v1.py', 'l3_run.py', 'l3_dossier.py',
              'l3_audit.py', 'sandbox.py', 'run.py', 'prompts_l3.py', 'fresh_run_v3.py', 'tests_fresh_v3.py', 'judge_step5.py'):
        assert f in fs, f
    assert any(k.endswith('reviewer-eval/evaluate.py') for k in fs)
    assert all(os.path.exists(p) for p in fs.values())
    assert all(os.path.normpath(HERE + k) == os.path.normpath(p) for k, p in fs.items()), 'keys resolve from mas-exec/'


def test_run_w92_v3run():
    src = open(HERE + 'run_w92.py').read()
    assert "kind == 'v3run'" in src and "old = 'W_STOP = 0.78 '" in src
    assert open(HERE + 'fresh_run_v3.py').read().count('W_STOP = 0.78 ') == 1
    assert F.W_STOP == 0.78


def test_no_api_env():
    os.environ['ANTHROPIC_API_KEY'] = 'x'
    try:
        F.no_api_env()
        raise AssertionError('no stop')
    except SystemExit as e:
        assert 'subscription only' in str(e)
    finally:
        del os.environ['ANTHROPIC_API_KEY']


if __name__ == '__main__':
    n = 0
    for k, v in sorted(globals().items()):
        if k.startswith('test_') and callable(v):
            v()
            n += 1
            print('ok', k, flush=True)
    print(f'{n} tests passed')
