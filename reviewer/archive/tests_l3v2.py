"""Unit tests for l3.2 (l3v2.py, prompts_l3v2.py, fresh_run_v2.py). $0, no docker, no model, no write in a run dir.
    python3 tests_l3v2.py
Run tests_l3.py and tests_l3v1.py too (own processes)."""
import hashlib, json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
os.environ.setdefault('FA_OUT_DIR', tempfile.mkdtemp(prefix='l3v2-fa-'))
import l3v2 as V       # noqa: E402
import l3v1 as V1      # noqa: E402
import l3_run as L     # noqa: E402
import prompts_l3v1 as P1   # noqa: E402
import prompts_l3v2 as P2   # noqa: E402

sha_f = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()


def test_frozen_files_unchanged():
    fz = json.load(open(HERE + 'review/L3-FREEZE.json'))['sha256']
    assert not [f for f, h in fz.items() if sha_f(HERE + f) != h], 'frozen l3 files changed'
    v1 = json.load(open(HERE + 'newset2-run-v1/FREEZE.json'))['sha256']
    bad = [f for f, h in v1.items() if '/' not in f and sha_f(HERE + f) != h]
    assert not bad, f'l3.1 frozen files changed: {bad}'


def test_switch_installed():
    assert L.P is P2 and L.VERSION == 'l3.2'
    for n in ('stage_p0', 'stage_p2', 'stage_p5', 'call_checked'):
        assert getattr(L, n) is getattr(V, n), n
    for n in ('show', 'gen_jobs', 'norm_idea', 'stage_p1', 'test_gate', 'final_impact'):
        assert getattr(L, n) is getattr(V1, n), n   # l3.1 parts unchanged
    for n in ('prove_one', 'stage_p3', 'stage_p4', 'same_root', 'merge_exact', 'quota_mid', 'quota_gate', 'call'):
        assert getattr(L, n).__module__ == 'l3_run', n


def test_l31_order_kept_for_top3():
    """The shown top 3 come from l3v1.show -> l3v1.cap_alerts (l3.1 order). C3 is report only."""
    assert L.show is V1.show
    src = open(HERE + 'l3v1.py').read()
    assert "groups.sort(key=lambda g: (g['tier'], -min(g['sup'], 3), g['pos']))" in src
    assert not hasattr(V, 'cap_alerts'), 'l3v2 must not replace the l3.1 cap'


def test_configure_and_hard_cap():
    c = V.configure(**V.ARM_C, arm_cap=8.6)
    assert c['effort'] == 'high' and not c['c2'] and not c['v2_p2'] and c['k'] == 1
    assert L.USD['gen_opus'] == 1.6 and L.GEN_PHASE_CAP == 7.0 and V.arm_hard_cap() == 8.6
    V.configure(**V.ARM_X, arm_cap=11.4)
    assert L.USD['gen_opus'] == 2.4 and L.GEN_PHASE_CAP == 9.0 and V.arm_hard_cap() == 11.4
    V.configure(**V.ARM_X, arm_cap=6.0)   # scaled arm cap: generators shrink, GAP budget stays
    assert V.arm_hard_cap() <= 6.0 + 1e-9 and L.GEN_PHASE_CAP == 3.6
    # Budget.reserve with the l3 rule never passes the arm cap (generators, then GAP with its own cap)
    spent = {'v': 0.0}
    b = L.Budget()
    jobs = [('GEN', 'GEN', None, None, 'opus'), ('READERS', 'READERS', None, None, 'opus'), ('TEST-FIRST', 'TEST-FIRST', None, None, 'sonnet')] * 3
    jobs = [(f'{j[0]}{i}',) + j[1:] for i, j in enumerate(jobs)]
    for role, amt in L.gen_budgets(jobs).items():
        g = b.reserve('d', amt, L.GEN_PHASE_CAP, spent_fn=lambda d: spent['v'], min_amount=L.MIN_GRANT * amt)
        spent['v'] += g   # worst case: each agent spends its full grant
        b.release('d', g)
    g = b.reserve('d', L.USD['gen_opus'], L.GEN_PHASE_CAP + L.USD['gen_opus'], spent_fn=lambda d: spent['v'],
                  min_amount=L.MIN_GRANT * L.USD['gen_opus'])
    spent['v'] += g
    assert spent['v'] <= 6.0 + 1e-6, spent
    V.configure(**V.FRESH)
    assert L.GEN_PHASE_CAP == 27.0 and L.CAP_PR == 39.4


def test_fresh_run_pr_cap_is_min():
    import fresh_run_v2 as F
    pr_cap, caps = F.arm_caps(0.0)
    assert pr_cap == 20.0 and caps == {'icx': 11.4, 'icc': 8.6} and abs(sum(caps.values()) - 20.0) < 1e-9
    pr_cap, caps = F.arm_caps(76.0)   # 88 - 76 - 1.5 = 10.5 < 20
    assert pr_cap == 10.5 and abs(sum(caps.values()) - 10.5) < 0.02
    assert F.CHECK_CAP == 88.0 and F.N.NS_TOTAL_CAP == 88.0 and F.N.NS_W_STOP == 0.78
    assert F.may_start(2.0, []) and not F.may_start(80.0, [14.0]) and F.may_start(60.0, [14.0, 16.0])


def test_effort_only_p1():
    seen = []
    old = V._orig['call_checked']
    V._orig['call_checked'] = lambda pr, d, role, *a, **kw: seen.append((role, a[7], kw.get('effort'))) or {}
    try:
        V.configure(**V.ARM_X)
        args = ('sys', 'prompt', '/pub', 'opus', 1.0, 50, 9.0)
        L.call_checked('1', '/d', 'GEN', *args, 'P1')
        L.call_checked('1', '/d', 'GAP', *args, 'P1')
        L.call_checked('1', '/d', 'prove-x', *args, 'P3')
        V.configure(**V.ARM_C)
        L.call_checked('1', '/d', 'GEN', *args, 'P1')
    finally:
        V._orig['call_checked'] = old
        V.configure(**V.FRESH)
    assert seen == [('GEN', 'P1', 'max'), ('GAP', 'P1', 'max'), ('prove-x', 'P3', None), ('GEN', 'P1', 'high')], seen


def test_jobs_k_runs_and_prompts():
    dos = {'files': [{'file': f'packages/x/src/f{i}.ts', 'reviewable': True, 'test': False, 'status': 'M'} for i in range(5)]
           + [{'file': 'packages/x/src/a.ee.ts', 'reviewable': True, 'test': False, 'status': 'M'}]}
    base = V1.gen_jobs({'slices': [], 'lenses': ['SCOPE'], 'ui_files': []})
    assert V.expand_jobs(base, '1', dos, 1, False) == [tuple(j) for j in base], 'K = 1: l3.1 jobs unchanged'
    jobs = V.expand_jobs(base, '1', dos, 3, False)
    assert len(jobs) == 3 * len(base) and all(len(j) == 5 for j in jobs)
    r2 = [j for j in jobs if j[0] == 'READERS.r2'][0]
    rest, k, order = P2.parse_v2(r2[2])
    assert k == 2 and sorted(order) == sorted(f'packages/x/src/f{i}.ts' for i in range(5)), 'no .ee. file in the order'
    assert P1.parse_extra(rest)[1] == V.rotate('CONTRACT', 2, False) != 'CONTRACT'
    t1 = P2.gen_prompt('READERS', base[1][2], None)
    assert t1 == P1.gen_prompt('READERS', base[1][2], None), 'run 1 prompt = l3.1 prompt'
    t2 = P2.gen_prompt(r2[1], r2[2], None)
    assert 'FILE ORDER (run 2)' in t2 and t2.endswith('End with ONLY the JSON {"ideas": [...]}.')
    assert V.file_order('1', 2, dos) == V.file_order('1', 2, dos), 'seeded order is stable'
    assert V.run_of('READERS.r3') == 3 and V.run_of('GEN-s1') == 1 and L.max_ideas('GEN-s1.r2') == P1.MAX_IDEAS_SLICE


def raw(cls, line, file='a.ts', trig='x'):
    return {'file': file, 'line': line, 'trigger': f'when {trig}', 'wrong_outcome': 'w', 'expected': 'e', 'class': cls}


def test_stage_p1_fake_agents_k3():
    d = tempfile.mkdtemp(prefix='l3v2p1-')
    os.makedirs(f'{d}/pub')
    seen = {}

    def fake(pr, dd, role, system, prompt, *a, **kw):
        seen[role] = prompt
        return {'role': role, 'output': json.dumps({'ideas': [raw('INPUT-EDGE', 5, trig=role)]}), 'usage': {'usd': 0.1, 'turns': 1},
                'model': 'x', 'void': {}}
    dos = {'files': [{'file': 'a.ts', 'reviewable': True, 'test': False, 'status': 'M'}]}
    V.configure(**V.FRESH)
    jobs = V.expand_jobs(V1.gen_jobs({'slices': [], 'lenses': [], 'ui_files': []}), '1', dos, 3, False)
    p0 = {'jobs': [list(j) for j in jobs], 'added': {}, 'ui_files': []}
    old = L.call_checked, L.gap_points
    L.call_checked, L.gap_points = fake, (lambda pr, p0, ideas: [])
    try:
        p1 = L.stage_p1('1', d, p0, 1e12)
    finally:
        L.call_checked, L.gap_points = old
    assert len(seen) == len(jobs) and sum('FILE ORDER' in p for p in seen.values()) == 2 * len(jobs) // 3
    assert len(p1['ideas']) == len(jobs)
    m = L.merge_exact(p1['ideas'])
    for it in m:
        it['score'] = 0
    prove, grouped = V.order_ideas(m)
    assert len(prove) + len(grouped) == len(m), 'no idea is lost'
    assert sum(x['v2_pass'] == 1 for x in prove) == 1 and prove[0]['agreement'] == len(jobs), 'one same-line group, all agents'


def test_order_ideas_passes_and_cap():
    ideas = []
    for g in range(30):
        for r in range(3):
            ideas.append({'iid': f'I{g:02d}{r}', 'file': 'a.ts', 'line': 10 * g, 'trigger': f'when t{g}{r}', 'roles': [f'GEN.r{r + 1}'],
                          'source': f'GEN.r{r + 1}', 'score': 30 - g + (r == 1)})
    ideas.append({'iid': 'Igap', 'file': 'b.ts', 'line': 1, 'trigger': 'when g', 'roles': ['GAP'], 'source': 'GAP', 'score': 99})
    prove, grouped = V.order_ideas(ideas, max_provers=48)
    assert len(prove) == 48 and len(prove) + len(grouped) == len(ideas)
    p1 = [x for x in prove if x['v2_pass'] == 1]
    assert len(p1) == 31 and p1[-1]['iid'] == 'Igap', 'GAP-only group last in pass 1'
    assert all(x['iid'].endswith('1') for x in p1[:-1]), 'representative = highest score'
    assert [x['v2_pass'] for x in prove] == [1] * 31 + [2] * 17
    assert {x['v2_state'] for x in grouped} == {'GROUPED', 'OVER-PROVER-CAP'}
    assert all(x['agreement'] == 3 for x in p1[:-1])


def test_judge_sees_all_ideas():
    """Diag path: alerts = all P2 ideas (prove order + grouped); judge_l3.findings passes all alerts (no TOP = 3 cut)."""
    import fresh_run_v2 as F
    p2 = {'ideas': [{'iid': f'I{i}', 'file': 'a.ts', 'line': i, 'trigger': 't', 'wrong_outcome': 'w', 'expected': 'e', 'score': 0}
                    for i in range(7)],
          'grouped': [{'iid': f'G{i}', 'file': 'a.ts', 'line': i, 'trigger': 't2', 'wrong_outcome': 'w', 'expected': 'e', 'score': 0}
                      for i in range(5)]}
    al = F.ideas_alerts(L, V, p2)
    assert [a['iid'] for a in al] == [f'I{i}' for i in range(7)] + [f'G{i}' for i in range(5)]
    argv = sys.argv
    sys.argv = ['judge_l3.py', '--tag', 'testv2']
    try:
        import judge_l3 as JL
    finally:
        sys.argv = argv
    d = tempfile.mkdtemp(prefix='l3v2j-') + '/'
    os.makedirs(d + '99')
    json.dump(al, open(d + '99/alerts.json', 'w'))
    json.dump({}, open(d + '99/summary.json', 'w'))
    old = JL.OUT, list(JL.PRS)
    JL.OUT, JL.PRS[:] = d, ['99']
    try:
        shown, cids = JL.findings(JL.ARM, '99', JL.LEVEL)
    finally:
        JL.OUT, JL.PRS[:] = old[0], old[1]
    assert len(shown) == 12 and cids == [a['iid'] for a in al]


def mk_tree():
    t = tempfile.mkdtemp(prefix='l3v2c2-')
    os.makedirs(f'{t}/packages/p/src')
    a = ['import { bar } from "./b";', '', 'export function foo(x: number) {', '  const y = bar(x);', '  return helper(y);', '}', '',
         'function helper(v: number) {', '  return v + 1;', '}'] + [f'// pad {i}' for i in range(200)]
    b = [f'// line {i}' for i in range(100)] + ['export function bar(n: number) {', '  return n * 2;', '}'] + [f'// t {i}' for i in range(100)]
    c = [f'// c {i}' for i in range(150)] + ['import { foo } from "./a";', 'export const z = foo(3);'] + [f'// d {i}' for i in range(150)]
    open(f'{t}/packages/p/src/a.ts', 'w').write('\n'.join(a))
    open(f'{t}/packages/p/src/b.ts', 'w').write('\n'.join(b))
    open(f'{t}/packages/p/src/c.ts', 'w').write('\n'.join(c))
    open(f'{t}/packages/p/src/x.ee.ts', 'w').write('export const q = foo(1);\n')
    dos = {'files': [{'file': 'packages/p/src/a.ts'}],
           'changed_symbols': [{'name': 'foo', 'file': 'packages/p/src/a.ts', 'line': 3, 'exported': True,
                                'readers': ['packages/p/src/x.ee.ts', 'packages/p/src/c.ts']}]}
    return t, dos


def test_c2_windows_caps_no_whole_files():
    t, dos = mk_tree()
    text, meta = V.c2_section(dos, t)
    assert text.startswith(P2.C2_HEAD) and meta['n_symbols'] == 1
    assert 'packages/p/src/c.ts:137-167' in text, 'call site window +-15'
    assert 'packages/p/src/b.ts:98-121' in text, 'callee window -3..+20 in the imported file'
    assert 'helper' in text and 'x.ee.ts' not in text, 'local callee; no .ee. file'
    assert meta['n_lines'] <= V.C2_MAX_LINES and len(text.encode()) <= V.C2_MAX_BYTES + 400
    assert all(int(e) - int(s) + 1 <= 2 * V.CALLER_WIN + 1 for s, e in re.findall(r':(\d+)-(\d+) \(', text)), 'windows only'
    text2, meta2 = V.c2_section(dos, t, max_lines=40)
    assert meta2['n_lines'] <= 40 and meta2['caps_hit'], 'line cap cuts whole windows'
    text3, meta3 = V.c2_section(dos, t, max_bytes=500)
    assert meta3['n_bytes'] <= 500 and meta3['caps_hit']


def test_c3_rank_report_only():
    ideas = [{'iid': 'A', 'file': 'a.ts', 'line': 1, 'v2_agents': ['GEN']},
             {'iid': 'B', 'file': 'b.ts', 'line': 1, 'v2_agents': ['GEN', 'READERS', 'GEN.r2']},
             {'iid': 'C', 'file': 'c.ts', 'line': 1, 'v2_agents': ['GEN']}]
    alerts = [{'iid': x['iid'], 'file': x['file'], 'line': 1} for x in ideas]
    states = {'A': 'SHOWN-T', 'B': 'SHOWN-T', 'C': 'SHOWN-U'}
    top = V.c3_rank(alerts, states, ideas)
    assert [x['iid'] for x in top] == ['B', 'A', 'C'], 'tier first, then agreement'


def test_quota_guards_and_no_api_env():
    assert L.W_STOP in (0.78, 0.98) and L.H_PAUSE == 0.55
    import fresh_run_v2 as F
    src = open(HERE + 'fresh_run_v2.py').read()
    assert 'L3.quota_gate()' in src and 'JL.guard(' in src and 'QUOTA_STOP' in src
    assert F.N.NS_W_STOP == 0.78, 'install sets l3 W_STOP to 0.78 for the check'
    for f in ('l3v2.py', 'prompts_l3v2.py', 'fresh_run_v2.py'):
        s = open(HERE + f).read()
        assert not re.search(r'os\.environ\[[\'"]ANTHROPIC_|ANTHROPIC_API_KEY', s), f
    env = dict(os.environ, ANTHROPIC_API_KEY='x')
    p = subprocess.run([sys.executable, HERE + 'fresh_run_v2.py', 'idea-check', 'plan'], env=env, capture_output=True, text=True)
    assert p.returncode != 0 and 'subscription only' in (p.stderr + p.stdout)


def test_decision_rule_and_pool():
    import fresh_run_v2 as F
    assert F.decide(2, 0, 0) == 'PASS' and F.decide(3, 1, 0) == 'PASS'
    assert F.decide(2, 0, 1) == 'WEAK' and F.decide(1, 0, 0) == 'WEAK'
    assert F.decide(1, 1, 0) == 'FAIL' and F.decide(0, 0, 0) == 'FAIL' and F.decide(2, 3, 0) == 'FAIL'
    pool = F.pool()
    hits = json.load(open(HERE + 'newset2-run-v1/report-v1.json'))['all_alerts_PRIMARY']['hit_prs']
    assert len(pool) == 24 - len(hits) and not set(pool) & set(hits)
    src = open(HERE + 'fresh_run_v2.py').read()
    assert F.SAMPLE_N == 6 and F.NULL_K == 3 and "'newset2-run/" not in src and 'REMOVED_F' not in src, 'never reads the stopped run'


def test_overfit_lint_new_texts():
    t = P2.ORDER_TEXT + P2.C2_HEAD + P2.C2_NOTE
    assert not re.search(r'\d{4,}', t) and not re.search(r'[\w-]+\.(ts|vue|js|json)\b', t)
    assert json.loads(P2.all_texts())['VERSION'] == 'l3.2'


if __name__ == '__main__':
    n = 0
    for k, v in list(globals().items()):
        if k.startswith('test_') and callable(v):
            v()
            n += 1
            print('ok', k)
    print(f'{n} tests passed')
