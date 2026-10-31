"""Unit tests for the l3.1 parts (l3v1.py, prompts_l3v1.py, fresh_run_v1.py). $0, no docker, no model, no file in a run dir.
    python3 tests_l3v1.py
The l3 tests stay in tests_l3.py (run them too; they import the unpatched l3_run in their own process)."""
import hashlib, json, os, re, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
import l3_run as L     # noqa: E402
import prompts_l3 as P0   # noqa: E402
import l3v1 as V       # noqa: E402
import prompts_l3v1 as P1   # noqa: E402

sha_f = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()


def test_frozen_files_unchanged():
    fz = json.load(open(HERE + 'review/L3-FREEZE.json'))['sha256']
    bad = [f for f, h in fz.items() if sha_f(HERE + f) != h]
    assert not bad, f'frozen l3 files changed: {bad}'
    nf = (json.load(open(HERE + 'newset-run/FREEZE.json')) if os.path.exists(HERE + 'newset-run/FREEZE.json') else {}).get('sha256') or {}
    for f in ('newset_run.py', 'judge_step5.py', 'fa_verify.py', 'judge_l3.py'):
        if f in nf:
            assert sha_f(HERE + f) == nf[f], f'{f} differs from newset-run/FREEZE.json'


def test_switch_installed():
    assert L.P is P1 and L.VERSION == 'l3.1'
    for name in ('show', 'gen_jobs', 'norm_idea', 'final_impact', 'stage_p0', 'stage_p1', 'stage_p2', 'stage_p5', 'test_facts', 'test_gate'):
        assert getattr(L, name) is getattr(V, name), name
    assert L.CAP_PR == 13.0 and L.GEN_PHASE_CAP == 7.0 and L.CAP_PR - L.GEN_PHASE_CAP >= 10.0 - 5.0, 'prover share >= l3'
    for name in ('prove_one', 'intent_check', 'stage_p3', 'stage_p4', 'same_root', 'dup_check', 'code_score', 'contract_ok'):
        assert getattr(L, name).__module__ == 'l3_run', name
    assert P1.INTENT_SYS == P0.INTENT_SYS and P1.TRACER_SYS == P0.TRACER_SYS and P1.DUP_SYS == P0.DUP_SYS
    assert P1.ROLE_TEXT == P0.ROLE_TEXT and all(P1.LENS_TEXT[k] == v for k, v in P0.LENS_TEXT.items())


def clean_text():
    t = open(HERE + P1.CLEAN_TEXT_FILE).read()
    sec = {m.group(1): m.group(2).strip() for m in re.finditer(r'^## \d+\. ([^\n]+)\n(.*?)(?=^## |\Z)', t, re.S | re.M)}
    cls = dict(re.findall(r'^- \*\*([A-Z-]+)\*\*: (.+)$', sec['BUG CLASSES'], re.M))
    return cls, sec


def test_clean_text_verbatim():
    cls, sec = clean_text()
    assert list(cls) == list(P1.CLASSES) and cls == P1.CLASSES, 'classes = L3V1-CLEAN-TEXT.md (verbatim, same order)'
    assert P1.LENS_TEXT['INTENT'] == 'LENS INTENT\n' + sec['LENS INTENT']
    assert P1.LENS_TEXT['UI-TEXT'] == 'LENS UI-TEXT\n' + sec['LENS UI-TEXT']
    assert len(P1.CLASSES) == 10 and V.CHARTER_ORDER == P1.CLASS_NAMES


def test_charters():
    roles = ['GEN', 'READERS', 'TEST-FIRST', 'DELETED', 'L-SCOPE', 'L-DTO', 'L-INTENT']
    ch = V.charters(roles, ui=False)
    assert ch['READERS'] == 'CONTRACT' and ch['L-SCOPE'] == 'ACCESS' and ch['DELETED'] == 'ERROR-PATH'
    assert len(set(ch.values())) == len(roles), 'distinct charters when classes suffice'
    assert not set(ch.values()) & set(P1.UI_CLASSES), 'no UI charter without UI files'
    ch2 = V.charters(roles + ['L-UI-TEXT'], ui=True)
    assert ch2['L-UI-TEXT'] == 'USER-TEXT' and len(set(ch2.values())) == len(roles) + 1
    many = [f'GEN-s{k}' for k in range(1, 4)] + roles[1:] + ['L-UI-TEXT', 'L-FE-STATE', 'L-MIGRATION']
    ch3 = V.charters(many, ui=True)
    assert set(ch3) == set(many) and set(ch3.values()) == set(P1.CLASS_NAMES), 'every class has an owner'


def test_gen_jobs_and_prompts():
    p0 = {'slices': [], 'lenses': ['SCOPE'], 'ui_files': []}
    jobs = V.gen_jobs(p0)
    roles = [j[0] for j in jobs]
    assert roles == ['GEN', 'READERS', 'TEST-FIRST', 'DELETED', 'L-SCOPE', 'L-INTENT'], roles
    assert all(len(j) == 5 for j in jobs), 'l3_run.stage_p1 unpacks 5 fields'
    assert P1.parse_extra(jobs[4][2]) == ('SCOPE', 'ACCESS') and P1.parse_extra(jobs[1][2]) == (None, 'CONTRACT')
    assert 'L-INTENT' not in [j[0] for j in V.gen_jobs({**p0, 'intent_ok': False})], 'fix 7: no intent source -> no lens'
    p0['ui_files'] = ['packages/frontend/x/src/A.vue', 'packages/frontend/@n8n/i18n/src/locales/en.json']
    ui = [j for j in V.gen_jobs(p0) if j[0] == 'L-UI-TEXT'][0]
    assert ui[3] == p0['ui_files'] and ui[4] == 'opus'
    t = P1.gen_prompt(ui[1], ui[2], ui[3])
    assert t.startswith('LENS UI-TEXT\n') and 'A.vue' in t and 'YOUR CHARTER CLASS: USER-TEXT' in t and 'BUG CLASSES' in t
    assert 'write at most' not in t.split('PRIMARY FILES')[1].split('BUG CLASSES')[0], 'UI lens keeps 3 ideas'
    t = P1.gen_prompt('READERS', 'C:CONTRACT', None)
    assert t.startswith(P0.ROLE_TEXT['READERS']) and 'YOUR CHARTER CLASS: CONTRACT' in t
    # fix 2: the charter does not force an idea
    assert 'only if you find a defect' in P1.CHARTER_TEXT and 'must be in this class' not in P1.CHARTER_TEXT
    # fix 3: no spread text and no "most visible theme" for GAP
    g = P1.gap_prompt(['a.ts:1: if (x)'])
    assert 'BUG CLASSES' in g and 'SPREAD RULE' not in g and 'most visible theme' not in g
    assert 'SPREAD RULE' in t and 'Code drops' not in P1.all_texts()
    assert '"class"' in P1.gen_sys() and 'UI IDEAS' in P1.PROVER_SYS and '|sibling|' in P1.PROVER_SYS
    assert 'do not stub, mock or replace' in P1.PROVER_SYS
    assert L.max_ideas('L-UI-TEXT') == 3 and L.max_ideas('L-INTENT') == 3 and L.max_ideas('GEN-s1') == 2


def test_intent_ok_rule():
    body = '# PR #1: t\n\n## Description\nThis change moves the retry into the queue worker.\n'
    empty = '# PR #1: t\n\n## Description\n<!-- template -->\n## Summary\n\n'
    assert V.intent_ok(body, {}) and not V.intent_ok(empty, {})
    assert V.intent_ok(empty, {'pr_tests': [{'file': 'a.test.ts', 'status': 'A'}]})
    assert not V.intent_ok(empty, {'pr_tests': [{'file': 'a.test.ts', 'status': 'D'}]})


def test_ui_files_rule():
    F = lambda f, test=False, st='M': {'file': f, 'reviewable': True, 'test': test, 'status': st}
    dos = {'files': [F('packages/frontend/editor-ui/src/A.vue'), F('packages/frontend/editor-ui/src/A.test.ts', True),
                     F('packages/frontend/@n8n/i18n/src/locales/en.json'), F('packages/cli/src/x.ts'),
                     F('packages/frontend/editor-ui/src/B.vue', st='D'), F('packages/frontend/editor-ui/src/s.scss', st='A'),
                     F('packages/frontend/editor-ui/src/stores/x.store.ts'),
                     F('packages/frontend/editor-ui/src/composables/useX.ts')]}
    assert V.ui_files(dos) == ['packages/frontend/editor-ui/src/A.vue', 'packages/frontend/@n8n/i18n/src/locales/en.json',
                               'packages/frontend/editor-ui/src/s.scss'], 'stores and composables (.ts) are not UI files'


def raw(cls, line=3, file='a.ts'):
    return {'file': file, 'line': line, 'trigger': 't', 'wrong_outcome': 'w', 'expected': 'e', 'class': cls}


def test_spread_rule_keeps_repeats():
    V._tl.seen, V._tl.ui_files = {}, ['a.vue']
    try:
        a, _ = L.norm_idea(raw('INPUT-EDGE'), 'GEN')
        b, _ = L.norm_idea(raw('input edge', 4), 'GEN')
        c, _ = L.norm_idea(raw('INPUT-EDGE', 5), 'READERS')
        d, _ = L.norm_idea(raw('nonsense', 6), 'GEN')
        g1, _ = L.norm_idea(raw('INPUT-EDGE', 7), 'GAP')
        g2, _ = L.norm_idea(raw('INPUT-EDGE', 8), 'GAP')
        u1, why = L.norm_idea(raw('USER-TEXT', 9, 'b.vue'), 'L-UI-TEXT')
        u2, _ = L.norm_idea(raw('USER-TEXT', 9, 'a.vue'), 'L-UI-TEXT')
    finally:
        V._tl.seen, V._tl.ui_files = None, None
    assert a['class'] == 'INPUT-EDGE' and not a['class_repeat']
    assert b and b['class_repeat'], 'fix 3: a repeat is kept and flagged'
    assert c and not c['class_repeat'], 'other agents may use the class'
    assert d['class'] == 'UNSET' and not d['class_repeat']
    assert not g1['class_repeat'] and not g2['class_repeat'], 'fix 3: no spread rule for GAP'
    assert u1 is None and 'outside its UI files' in why and u2, 'fix 7: UI-TEXT ideas only on its UI files'
    f, _ = L.norm_idea(raw('INPUT-EDGE'), 'GEN')
    assert f and not f['class_repeat'], 'outside stage_p1 no spread state'
    g, why = L.norm_idea({'file': 'a.ts'}, 'GEN')
    assert g is None and 'missing' in why, 'l3 format check still runs'


def test_stage_p2_repeats_last():
    d = tempfile.mkdtemp(prefix='l3v1p2-')
    mk = lambda i, line, rep, src: {'id': i, 'file': 'packages/a/src/x.ts', 'line': line, 'trigger': 't' + i, 'wrong_outcome': 'w',
                                    'expected': 'e', 'impact_gen': 'security' if rep else None, 'source': src, 'class': 'INPUT-EDGE',
                                    'class_repeat': rep}
    p1 = {'ideas': [mk('A', 10, True, 'GEN'), mk('B', 30, False, 'GEN'), mk('C', 50, False, 'READERS')]}
    out = L.stage_p2('1', d, {'added': {'packages/a/src/x.ts': [10, 30, 50]}}, p1)
    assert [x['trigger'] for x in out['ideas']][-1] == 'tA' and out['n_class_repeat'] == 1, 'repeat after non-repeats'
    assert out['ideas'][0]['score'] <= [x for x in out['ideas'] if x['trigger'] == 'tA'][0]['score'], 'even with a higher score'
    assert json.load(open(f'{d}/p2.json'))['v1_sorted']


def test_stubs_gate():
    ch = {'packages/frontend/editor-ui/src/components/CredentialPicker.vue', 'packages/frontend/editor-ui/src/x.ts'}
    assert V.stubs_changed("renderComponent(X, { global: { stubs: { CredentialPicker: true, Other: true } } })", ch) == ['CredentialPicker']
    assert V.stubs_changed("mount(X, { global: { stubs: ['credential-picker'] } })", ch) == ['CredentialPicker']
    assert V.stubs_changed("mount(X, { global: { stubs: { Other: { template: '<div/>' } } } })", ch) == []
    assert V.stubs_changed('shallowMount(X)', ch) == [], 'shallow render with one changed component is allowed'
    assert V.stubs_changed('shallowMount(X)', ch | {'p/B.vue'}) == ['(shallow render)']
    rep = {'reproduced': True, 'runs': [{'repo': 'assertion', 'repo_sig': ['Expected: "a"'], 'repo_tail': ''}]}
    facts = {'calls_changed': True, 'mocks_changed': [], 'spies_changed': [], 'stubs_changed': ['CredentialPicker']}
    ok, bad = L.test_gate(rep, {}, {'contract': None}, facts, {'repo': '/x', 'base': '/x'}, '', '', [])
    assert not ok and any('stubs a changed component' in b for b in bad)


def test_text_contract_and_final_impact():
    good = {'gate_ok': True, 'extras': {'contract': {'source': 'caller', 'where': '/repo/packages/a/src/x.ts:12', 'quote': 'return a'}}}
    assert V.text_contract(good)
    for bad in ({**good, 'gate_ok': False}, {'gate_ok': True, 'extras': {'contract': {**good['extras']['contract'], 'source': 'sibling'}}},
                {'gate_ok': True, 'extras': {'contract': {**good['extras']['contract'], 'where': 'pr.md'}}},
                {'gate_ok': True, 'extras': {'contract': {**good['extras']['contract'], 'source': 'pr_text'}}}):
        assert not V.text_contract(bad), bad
    it = {'file': 'packages/frontend/@n8n/i18n/src/locales/en.json', 'class': 'USER-TEXT', 'impact_gen': 'user-facing',
          '_text_contract': True}
    assert L.final_impact(it)[0] == 'user-facing'
    assert L.final_impact({**it, '_text_contract': False})[0] == 'text-only', 'fix 6: no code contract -> text-only'
    assert L.final_impact({**it, 'class': 'INPUT-EDGE'})[0] == 'text-only'
    assert L.final_impact({**it, 'file': 'docs/x.md'})[0] == 'text-only', 'docs stay text-only'
    assert L.final_impact({'file': 'packages/cli/src/a.ts', 'impact_gen': 'data'})[0] == 'data'


def test_tier_rank():
    ev = lambda kind, src='caller': {'kind': kind, 'extras': {'contract': {'source': src}}}
    assert V.tier_rank('SHOWN-T', {'class': 'UI-RENDER'}, ev('regression')) == 0
    assert V.tier_rank('SHOWN-T', {'class': 'UI-RENDER'}, ev('new_feature')) == 1
    assert V.tier_rank('SHOWN-T', {'class': 'USER-TEXT'}, ev('new_feature')) == 1
    assert V.tier_rank('SHOWN-T', {'class': 'INPUT-EDGE'}, ev('new_feature')) == 0
    assert V.tier_rank('SHOWN-T', {'class': 'INPUT-EDGE'}, ev('regression', 'sibling')) == 1, 'sibling contract: max tier 2'
    assert V.tier_rank('SHOWN-R', {}, {}) == 2 and V.tier_rank('SHOWN-U / x', {}, {}) == 1


def al(iid, file, line, prob='p'):
    return {'file': file, 'line': line, 'problem': prob, 'evidence': 'test: x', 'impact': 'user-facing', 'fix': '', 'iid': iid,
            'score': 10, 'roles': ['GEN']}


def idea(iid, file, line, cls='INPUT-EDGE'):
    return {'iid': iid, 'file': file, 'line': line, 'trigger': f'trig {iid}', 'wrong_outcome': 'w', 'expected': 'e', 'members': [iid],
            'class': cls}


def p3_of(sigs):
    return {'ideas': {i: {'evidence_from': 'sonnet', 'sonnet': {'signature': s, 'kind': 'regression'}} for i, s in sigs.items()}}


def test_cap_alerts_same_root_only():
    alerts = [al('A', 'f.ts', 10), al('B', 'f.ts', 10), al('N', 'f.ts', 14), al('C', 'g.ts', 1), al('D', 'h.ts', 1),
              al('E', 'k.ts', 1), al('U', 'u.ts', 1)]
    ideas = [idea(x['iid'], x['file'], x['line']) for x in alerts] + [idea('M1', 'k.ts', 2), idea('M2', 'k.ts', 3)]
    states = {x['iid']: 'SHOWN-T' for x in alerts} | {'U': 'SHOWN-U', 'M1': 'MERGED-SHOWN', 'M2': 'NOT-REPRODUCED / MERGED-SHOWN'}
    p3 = p3_of({'A': ['AssertionError: x'], 'B': ['AssertionError: x'], 'N': ['AssertionError: y']})
    kept, st = V.cap_alerts(alerts, states, ideas, p3, {})
    # B: same line and same failure -> same_root -> merged into A. N: 4 lines away, other failure -> NOT merged (fix 8).
    assert st['B'] == 'SHOWN-T / SPOT-MERGED' and 'SPOT-MERGED' not in st['N']
    assert [a['iid'] for a in kept] == ['E', 'A', 'N'], [a['iid'] for a in kept]   # E support 2; A support 1 (B); then order
    assert st['C'] == 'SHOWN-T / CAPPED' and st['U'] == 'SHOWN-U / CAPPED'
    a = kept[1]
    assert 'Also at this spot: When trig B, w instead of e.' in a['problem'] and a['merged_iids'] == ['B'] and a['rank'] == 2
    assert states['B'] == 'SHOWN-T' and alerts[0]['problem'] == 'p', 'inputs not changed'
    # +-5 lines with no shared failure: two comments (l3 R2a)
    k3, s3 = V.cap_alerts([al('X', 'z.ts', 10), al('Y', 'z.ts', 15)], {'X': 'SHOWN-T', 'Y': 'SHOWN-T'},
                          [idea('X', 'z.ts', 10), idea('Y', 'z.ts', 15)], p3_of({'X': ['e1'], 'Y': ['e1']}), {})
    assert len(k3) == 2
    # tier first: a tier-2 alert never goes above a tier-1 alert; a new_feature UI alert counts as tier 2
    k2, _ = V.cap_alerts([al('U', 'u.ts', 1), al('T', 't.ts', 1), al('W', 'w.vue', 1)], {'U': 'SHOWN-U', 'T': 'SHOWN-T', 'W': 'SHOWN-T'},
                         [idea('U', 'u.ts', 1), idea('T', 't.ts', 1), idea('W', 'w.vue', 1, 'UI-RENDER')] +
                         [idea(f'x{i}', 'w.vue', 2) for i in range(5)],
                         {'ideas': {'W': {'evidence_from': 'sonnet', 'sonnet': {'kind': 'new_feature'}}}}, {})
    assert [a['iid'] for a in k2] == ['T', 'U', 'W'], [a['iid'] for a in k2]
    assert V.cap_alerts([], {}, []) == ([], {})


def test_show_writes_uncapped_list():
    d = tempfile.mkdtemp(prefix='l3v1t-')
    mk = lambda i, line: {'iid': i, 'file': 'packages/a/src/x.ts', 'line': line, 'trigger': 't' + i, 'wrong_outcome': 'w',
                          'expected': 'e', 'score': 10, 'impact_gen': 'user-facing', 'source': 'GEN', 'roles': ['GEN'], 'members': [i]}
    T = {'final': 'REPRODUCED', 'evidence_from': 'sonnet', 'sonnet': {'gate_ok': True, 'test_file': '/repo/t.test.ts',
                                                                      'kind': 'regression', 'signature': []}}
    p2 = {'ideas': [mk(f'I{k}', 10 + 20 * k) for k in range(5)]}
    p3 = {'ideas': {f'I{k}': T for k in range(5)}}
    V._tl.d = d
    try:
        kept, st = L.show(p2, p3, {})
    finally:
        V._tl.d = None
    allv = json.load(open(f'{d}/alerts-all.json'))
    assert len(allv) == 5 and len(kept) == 3 and not any('Also at this spot' in a['problem'] for a in allv)
    assert sum('CAPPED' in s for s in st.values()) == 2 and '_text_contract' not in p2['ideas'][0], 'input not changed'


def test_stage_p5_summary_fields():
    d = tempfile.mkdtemp(prefix='l3v1p5-')
    json.dump([{'iid': 'A', 'merged_iids': ['B']}], open(f'{d}/alerts.json', 'w'))
    json.dump([{'iid': 'A'}, {'iid': 'B'}, {'iid': 'C'}], open(f'{d}/alerts-all.json', 'w'))
    old = V._orig['stage_p5']
    V._orig['stage_p5'] = lambda *a: {'pr': '1', 'open_budget': ['X', 'Y']}
    try:
        p1 = {'ideas': [{'source': 'GEN', 'class': 'UNSET'}, {'source': 'GEN', 'class': 'ACCESS', 'class_repeat': True},
                        {'source': 'READERS', 'class': 'CONTRACT'}]}
        s = V.stage_p5('1', d, {'intent_ok': False, 'ui_files': ['a.vue']}, p1, {}, {}, {}, 0)
    finally:
        V._orig['stage_p5'] = old
    v = s['v1']
    assert v['n_open_budget'] == 2 and v['unset_class_by_agent'] == {'GEN': 1, 'READERS': 0}
    assert v['class_repeat_by_agent'] == {'GEN': 1, 'READERS': 0} and v['merged_iids'] == {'A': ['B']} and v['n_alerts_all'] == 3
    assert v['intent_lens'] is False and json.load(open(f'{d}/summary.json'))['v1'] == v


# paraphrases of seen fixes that reviewers found in earlier drafts; a new prompt text must not contain them (fix 4)
SEEN_PHRASES = ('hasOwnProperty', 'prototype', 'trim', 'whitespace', 'Foundry', 'Azure', 'deployment name', 'subtle', 'outline',
                'cursor', 'Databricks', 'MLflow', 'Microsoft', 'Graph', 'sourceCode', 'folderPath', 'decrypt', 'credential',
                'OpenAI', 'Gemini', 'minif', 'avatar', 'dark mode', 'sub-workflow', 'sub-agent', 'skill', 'Teams', 'only you',
                'spaces only', 'optional field', 'sibling field', 'names of an object', 'wrong causes', 'who or what', 'whom',
                'second main', 'build output', 'uniqueness', 'unique', 'shown to whom', 'child run', 'nested call', 'feeds the parent',
                'dark theme', 'light and dark', 'parent and children', 'parent and the child', 'settings page', 'design-system',
                'next step', 'specificity', 'header structure', 'layout or display mode', 'variant')


def test_prompts_overfit_lint():
    new = json.dumps({'CLASSES': P1.CLASSES, 'CLASS_LIST': P1.CLASS_LIST, 'SPREAD': P1.SPREAD_TEXT, 'CHARTER': P1.CHARTER_TEXT,
                      'INTENT': P1.LENS_TEXT['INTENT'], 'UI': P1.LENS_TEXT['UI-TEXT'], 'UIF': P1.UI_FILES_TEXT,
                      'PROVER_ADD': P1.PROVER_SYS.replace(P0.PROVER_SYS.split('RULES\n')[0], ''),
                      'GEN_ADD': [x for x in P1.GEN_SYS.splitlines() if x not in P0.GEN_SYS.splitlines()]})
    assert not re.search(r'\b\d{4,}\b', new), 'no PR or issue numbers'
    assert not re.search(r'\.(ts|vue|json)\b', new), 'no file names'
    for tok in SEEN_PHRASES:
        assert tok.lower() not in new.lower(), f'prompt names a seen-fix detail: {tok}'


def test_fresh_run_v1_config():
    import fresh_run_v1 as F
    N = F.N
    assert N.NR == HERE + 'newset2-run-v1/' and N.SEED == '20261025-newset2' and N.REMOVED_F == HERE + 'newset2-run/REMOVED.json'
    assert set(F.V1_FILES) <= set(N.l3_files()) and 'l3_run.py' in N.l3_files() and 'prompts_l3.py' in N.l3_files()
    fs = N.freeze_files()
    assert 'fresh_run_v1.py' in fs and 'judge_l3.py' in fs and 'judge_step5.py' in fs and 'l3v1.py' in fs
    assert N.install is F.install and N.freeze_files is F.freeze_files
    assert N.FREEZE_F.startswith(HERE + 'newset2-run-v1/') and N.SET_F.startswith(HERE + 'newset2-run-v1/')
    assert 'newsetall' in N.TAGS and N.NS_TOTAL_CAP == 340.0
    assert not os.path.exists(N.NR), 'no run dir yet'


def test_report_v1_and_buckets():
    import fresh_run_v1 as F
    import newset_analysis as NA
    t = tempfile.mkdtemp(prefix='l3v1rep-') + '/'
    jd, od = t + 'judge/', t
    fx = lambda g, i: {'f1': {'grade': g, 'finding_index': i}}
    os.makedirs(jd)
    json.dump({'per': {'1': {'fixes': fx(2, 1)}, '2': {'fixes': fx(2, 2)}, '3': {'fixes': fx(0, None)}}}, open(jd + 'l3-l3newsetall.json', 'w'))
    json.dump({'per': {'1': {'fixes': fx(2, 0)}, '2': {'fixes': fx(0, None)}, '3': {'fixes': fx(1, 0)}}}, open(jd + 'l3-l3newset.json', 'w'))
    for pr, alla, shown, states in (('1', ['a', 'b'], [{'iid': 'b', 'merged_iids': []}], {'a': 'SHOWN-T / CAPPED', 'b': 'SHOWN-T'}),
                                    ('2', ['a', 'b', 'c'], [{'iid': 'a', 'merged_iids': []}], {'c': 'SHOWN-T / CAPPED'}),
                                    ('3', ['a'], [{'iid': 'a', 'merged_iids': []}], {})):
        for tag, al_ in (('newsetall', [{'iid': i, 'problem': 'p'} for i in alla]), ('newset', shown)):
            os.makedirs(f'{od}out-l3-{tag}/{pr}', exist_ok=True)
            json.dump(al_, open(f'{od}out-l3-{tag}/{pr}/alerts.json', 'w'))
        json.dump({'states': states}, open(f'{od}out-l3-newset/{pr}/p5.json', 'w'))
    r = F.report_v1(jd, od)
    assert r['all_alerts_PRIMARY']['hits'] == 2 and r['all_alerts_PRIMARY']['n'] == 3
    assert r['top3_shown_with_merge_text']['hits'] == 1 and r['top3_shown_with_merge_text']['partial'] == 1
    assert r['top3_from_all_judge'] == {**r['top3_from_all_judge'], 'hits_own_iid': 1, 'hits_with_merged_iids': 1}
    assert r['loss_of_all_hits_in_top3']['per_pr'] == {'2': 'capped'} and r['comments_per_pr'] == {'all': 2.0, 'top3': 1.0}
    F.patch_analysis(NA)
    assert NA.stage_of('SHOWN-T / SPOT-MERGED') == 'spot-merged' and NA.stage_of('GATE: x') == 'gate'
    assert NA.STAGE_RANK[-3:] == ['spot-merged', 'capped', 'shown']


def test_stage_p1_fake_agents():
    """The real l3 stage_p1 with fake agents: l3.1 prompts reach each job, the class field is kept, repeats are flagged."""
    d = tempfile.mkdtemp(prefix='l3v1p1-')
    os.makedirs(f'{d}/pub')
    seen_prompts = {}

    def fake(pr, dd, role, system, prompt, *a, **kw):
        seen_prompts[role] = (system, prompt)
        ideas = [raw('INPUT-EDGE', 1, 'a.vue'), raw('INPUT-EDGE', 2, 'a.vue'), raw('ACCESS', 3, 'a.vue')]
        return {'role': role, 'output': json.dumps({'ideas': ideas}), 'usage': {'usd': 0.1, 'turns': 1}, 'model': 'x', 'void': {}}
    p0 = {'jobs': [list(j) for j in V.gen_jobs({'slices': [], 'lenses': [], 'ui_files': ['a.vue']})], 'added': {}, 'ui_files': ['a.vue']}
    old = L.call_checked, L.gap_points
    L.call_checked, L.gap_points = fake, (lambda pr, p0, ideas: ['a.ts:1: if (x)'])
    try:
        out = L.stage_p1('1', d, p0, 1e12)
    finally:
        L.call_checked, L.gap_points = old
    roles = [j[0] for j in p0['jobs']]
    assert set(seen_prompts) == set(roles) | {'GAP'} and 'L-INTENT' in roles and 'L-UI-TEXT' in roles
    assert all('YOUR CHARTER CLASS' in p and '"class"' in s for r, (s, p) in seen_prompts.items() if r != 'GAP')
    assert len(out['ideas']) == 3 * (len(roles) + 1) and not out['rejected']
    assert sum(i['class_repeat'] for i in out['ideas']) == len(roles), 'one repeat per agent, none for GAP'
    assert V._tl.seen is None


def test_design_data_replay():
    """Stored l3 outputs (design data): the l3 show rule gives the stored alerts; the l3.1 cap keeps exactly
    min(CAP_SHOW, number of comment groups) alerts, in rank order, with ranks 1..k (fix 9: no weak assertion)."""
    rd = HERE + 'h2h-run/out-l3-newset/'
    if not os.path.isdir(rd):
        return
    n = 0
    for pr in sorted(os.listdir(rd))[:20]:
        d = rd + pr + '/'
        if not os.path.exists(d + 'summary.json') or not os.path.exists(d + 'p5.json'):
            continue
        p2, p3, p4, p5 = (L.jload(d + f) or {} for f in ('p2.json', 'p3.json', 'p4.json', 'p5.json'))
        a0, _ = V._orig['show'](p2, p3, p4, p5.get('pairs'))
        assert [a['iid'] for a in a0] == [a['iid'] for a in L.jload(d + 'alerts.json')], pr
        kept, st = V.cap_alerts(a0, p5['states'], p2['ideas'], p3, p5.get('pairs'))
        n_groups = len(a0) - sum('SPOT-MERGED' in str(st.get(a['iid'])) for a in a0)
        assert len(kept) == min(V.CAP_SHOW, n_groups), pr
        assert [a['rank'] for a in kept] == list(range(1, len(kept) + 1))
        keys = [(a['tier_rank'], -min(a['support'], 3)) for a in kept]
        assert keys == sorted(keys), pr
        n_capped_lead = sum(str(st.get(a['iid'])).endswith('CAPPED') and 'SPOT-MERGED' not in str(st.get(a['iid'])) for a in a0)
        assert n_capped_lead == n_groups - len(kept), pr
        n += 1
    assert n > 5


if __name__ == '__main__':
    n = 0
    for k, v in sorted(globals().items()):
        if k.startswith('test_') and callable(v):
            v()
            n += 1
            print('ok', k)
    print(f'{n} tests passed')
