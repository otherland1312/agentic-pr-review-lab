"""Unit tests for the l3 code gates (l3_run.py): D5 test gate, D6 impact gate, D7 trace quote checks, code score, exact
merge, budget reservation, prover status, show rule, format check. $0, no docker, no model.
    python3 tests_l3.py        (or: python3 -m pytest -q tests_l3.py)"""
import json, os, shutil, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
import l3_run as L   # noqa: E402


def tree():
    """A small synthetic monorepo: packages/a (@x/a) with a changed file and a reader; packages/b (@x/b)."""
    t = tempfile.mkdtemp(prefix='l3t-')
    w = lambda rel, txt: (os.makedirs(os.path.dirname(f'{t}/{rel}'), exist_ok=True), open(f'{t}/{rel}', 'w').write(txt))
    w('packages/a/package.json', json.dumps({'name': '@x/a'}))
    w('packages/b/package.json', json.dumps({'name': '@x/b'}))
    w('packages/a/src/changed.ts', 'export function changedFn(x: string) {\n  if (!x) {\n    return [];\n  }\n'
      '  return x.split(",");\n}\n')
    w('packages/a/src/reader.ts', "import { changedFn } from './changed';\nexport const useIt = (v: string) => changedFn(v);\n")
    w('packages/a/src/controller.ts', "import { useIt } from './reader';\n// entry\nexport async function handle(req) {\n"
      '  const out = useIt(req.body.value);\n  return { data: out };\n}\n')
    w('packages/b/src/other.ts', 'export const other = 1;\n')
    w('scripts/build.ts', 'export const b = 1;\n')
    return t


def gate_ctx(t):
    return {'trees': {'repo': t, 'base': t}, 'changed_src': {'packages/a/src/changed.ts'}, 'readers': {'packages/a/src/reader.ts'},
            'syms_by_pkg': {'packages/a': {'changedFn'}}, 'pkgmap': L.pkg_map(t), 'prmd': '# PR #1: split values\n\n## Description\n'
            'This PR makes changedFn return an empty list for empty input.\n', 'diff': '', 'pr_test_lines': []}


def facts_of(t, text, rel='packages/a/src/__tests__/l3.test.ts'):
    g = gate_ctx(t)
    return L.test_facts(text, rel, t, g['changed_src'], g['readers'], g['syms_by_pkg'], g['pkgmap'])


REP_OK = {'reproduced': True, 'runs': [{'repo': 'assertion', 'repo_sig': ['Expected: "a"', 'Received: "b,c"'], 'repo_tail': ''},
                                       {'repo': 'assertion', 'repo_sig': ['Expected: "a"', 'Received: "b,c"'], 'repo_tail': ''}]}
CONTRACT_OK = {'why': 'the reader passes the list to the controller', 'source': 'caller',
               'quote': 'export const useIt = (v: string) => changedFn(v);', 'where': '/repo/packages/a/src/reader.ts:2'}


def test_d5_imports_and_mocks():
    t = tree()
    try:
        f = facts_of(t, "import { changedFn } from '../changed';\nit('x', () => expect(changedFn('')).toEqual(['a']));\n")
        assert f['calls_changed'] and 'changed file' in f['calls_how'], f
        f = facts_of(t, "import type { X } from '../changed';\nimport { other } from '@x/b';\n")
        assert not f['calls_changed'], 'a type-only import or another package is not a call of changed code'
        f = facts_of(t, "import { useIt } from '../reader';\n")
        assert f['calls_changed'] and 'reader' in f['calls_how']
        f = facts_of(t, "import { changedFn } from '@x/a';\nchangedFn('');\n")
        assert f['calls_changed'] and 'package' in f['calls_how']
        f = facts_of(t, "import { useIt } from '../reader';\nvi.mock('../changed', () => ({ changedFn: vi.fn() }));\n")
        assert f['mocks_changed'] == ['../changed']
        f = facts_of(t, "jest.mock('@x/a');\n")
        assert f['mocks_changed'] == ['@x/a'], 'a mock of a whole changed package is a mock of a changed module'
        f = facts_of(t, "import * as C from '../changed';\nvi.spyOn(C, 'changedFn').mockReturnValue([]);\n")
        assert f['spies_changed'] == ['changedFn']
        f = facts_of(t, "import * as C from '../changed';\nvi.spyOn(C, 'changedFn');\n")
        assert not f['spies_changed'], 'a spy that does not replace the function is allowed'
        f = facts_of(t, "const { changedFn } = await vi.importActual('../changed.js');\n")
        assert f['calls_changed'], 'ESM .js spec resolves to the .ts source'
    finally:
        shutil.rmtree(t)


def test_d5_gate():
    t = tree()
    try:
        g = gate_ctx(t)
        f = facts_of(t, "import { changedFn } from '../changed';\n")
        ok, why = L.test_gate(REP_OK, {}, {'contract': CONTRACT_OK, 'pr_tests_assert_new': 'no'}, f, g['trees'], g['prmd'], '', [])
        assert ok, why
        # not reproduced
        assert not L.test_gate({'reproduced': False}, {}, {}, f, g['trees'], g['prmd'], '', [])[0]
        # assertion API misuse
        rep = json.loads(json.dumps(REP_OK)); rep['runs'][0]['repo_tail'] = 'Matcher error: received value must be a mock or spy'
        ok, why = L.test_gate(rep, {}, {'contract': CONTRACT_OK}, f, g['trees'], g['prmd'], '', [])
        assert not ok and any('misuse' in w for w in why)
        # does not call changed code / mocks a changed module
        f2 = facts_of(t, "import { other } from '@x/b';\nvi.mock('../changed');\n")
        ok, why = L.test_gate(REP_OK, {}, {'contract': CONTRACT_OK}, f2, g['trees'], g['prmd'], '', [])
        assert not ok and any('does not call' in w for w in why) and any('mocks a changed module' in w for w in why)
        # contract: missing, too short, not found, found with whitespace and line offset, found in pr.md
        for c, want in ((None, False), ({'why': 'x', 'quote': 'abc'}, False),
                        ({'why': 'x', 'quote': 'this line is not in the file at all', 'where': '/repo/packages/a/src/reader.ts:2'}, False),
                        ({'why': 'x', 'quote': 'export   const useIt = (v: string)  =>  changedFn(v);', 'where': '/repo/packages/a/src/reader.ts:4'}, True),
                        ({'why': 'x', 'quote': 'return an empty list for empty input', 'where': 'pr.md'}, True)):
            ok, _ = L.contract_ok(c, g['trees'], g['prmd'], '')
            assert ok == want, (c, ok)
        # R2c: the prover's own claim no longer rejects
        ok, why = L.test_gate(REP_OK, {}, {'contract': CONTRACT_OK, 'pr_tests_assert_new': 'yes'}, f, g['trees'], g['prmd'], '', [])
        assert ok, why
        # code: a PR test line asserts the /repo received value
        ok, why = L.test_gate(REP_OK, {}, {'contract': CONTRACT_OK, 'pr_tests_assert_new': 'no'}, f, g['trees'], g['prmd'], '',
                              ["    expect(changedFn('b,c')).toEqual(\"b,c\");"])
        assert not ok and any('PR test line' in w for w in why)
        assert not L.pr_tests_assert({'true'}, ['expect(x).toBe(true)']), 'trivial literals never match'
        # pr.md states the new outcome as the goal (code-checked verbatim quote)
        ok, why = L.test_gate(REP_OK, {}, {'contract': CONTRACT_OK, 'goal_quote': 'makes changedFn return an empty list for empty input'},
                              f, g['trees'], g['prmd'], '', [])
        assert ok, 'R2c: a prover goal quote no longer rejects (independent intent check in P3)'
        ok, _ = L.test_gate(REP_OK, {}, {'contract': CONTRACT_OK, 'goal_quote': 'a sentence that pr.md does not have'}, f, g['trees'], g['prmd'], '', [])
        assert ok, 'a goal quote that is not in pr.md does not reject'
    finally:
        shutil.rmtree(t)


def test_d6_impact():
    it = lambda f, imp=None: {'file': f, 'impact_gen': imp}
    assert L.final_impact(it('packages/frontend/@n8n/i18n/src/locales/en.json', 'user-facing'))[0] == 'text-only'
    assert L.final_impact(it('docs/x.md'))[0] == 'text-only'
    assert L.final_impact(it('scripts/build.ts', 'data'))[0] == 'dev-tooling'
    assert L.final_impact(it('packages/cli/vitest.config.ts'))[0] == 'dev-tooling'
    assert L.final_impact(it('.github/workflows/ci.yml'))[0] == 'dev-tooling'
    assert L.final_impact(it('packages/a/src/x.ts', 'security'))[0] == 'security'
    assert L.final_impact(it('packages/a/src/x.ts', 'dev-tooling'))[0] == 'dev-tooling'
    assert L.final_impact(it('packages/a/src/x.ts'))[0] == 'user-facing'
    assert L.final_impact(it('packages/a/src/x.ts', 'data'), ['scripts/gen.ts', 'packages/a/src/__tests__/t.ts'])[0] == 'dev-tooling'
    assert L.final_impact(it('packages/a/src/x.ts', 'data'), ['scripts/gen.ts', 'packages/a/src/x.ts'])[0] == 'data'
    assert L.norm_impact('Data') == 'data' and L.norm_impact('user facing') == 'user-facing' and L.norm_impact('??') is None
    # L3-CODE-REV B1: product code in folders named tools/ or bin/, runtime *.config.ts classes and i18n code are not hidden
    for f in ('packages/@n8n/config/src/configs/database.config.ts', 'packages/cli/src/modules/mcp/tools/update-workflow.tool.ts',
              'packages/@n8n/nodes-langchain/nodes/tools/ToolCode/ToolCode.node.ts', 'packages/cli/bin/n8n',
              'packages/frontend/@n8n/i18n/src/index.ts', 'packages/@n8n/instance-ai/src/tools/x.ts'):
        assert L.final_impact(it(f, 'user-facing'))[0] == 'user-facing', f
    for f in ('packages/nodes-base/scripts/gen.ts', 'packages/frontend/editor-ui/vite.config.mts', 'packages/@n8n/db/scripts/x.ts',
              'tools/x.ts', 'packages/testing/playwright/tests/a.ts', 'packages/cli/jest.config.integration.js'):
        assert L.final_impact(it(f, 'user-facing'))[0] == 'dev-tooling', f
    assert L.final_impact(it('packages/nodes-base/nodes/X/i18n/de.json', 'user-facing'))[0] == 'text-only'


def test_d7_trace():
    t = tree()
    try:
        added = {'packages/a/src/changed.ts': [2, 3]}
        idea = {'file': 'packages/a/src/changed.ts', 'line': 2}
        steps = [{'file': '/repo/packages/a/src/controller.ts', 'line': 3, 'quote': 'export async function handle(req) {', 'kind': 'entry', 'value': 'req.body.value'},
                 {'file': '/repo/packages/a/src/reader.ts', 'line': 2, 'quote': 'export const useIt = (v: string) => changedFn(v);', 'kind': 'call', 'value': 'v'},
                 {'file': '/repo/packages/a/src/changed.ts', 'line': 3, 'quote': 'if (!x) {', 'kind': 'value', 'value': 'empty string'},
                 {'file': '/repo/packages/a/src/changed.ts', 'line': 3, 'quote': 'return [];', 'kind': 'outcome', 'value': '[]'}]
        tr = {'trace': 'TRACE', 'steps': steps}
        ok, why, _ = L.check_trace(tr, t, added, idea)
        assert ok, why
        bad = json.loads(json.dumps(tr)); bad['steps'][1]['quote'] = 'export const useIt = (v) => somethingElse(v);'
        assert not L.check_trace(bad, t, added, idea)[0], 'invented quote'
        far = json.loads(json.dumps(tr)); far['steps'][0]['line'] = 8   # quote at line 3, cited at 8: outside +-3
        assert not L.check_trace(far, t, added, idea)[0]
        near = json.loads(json.dumps(tr)); near['steps'][0]['line'] = 6; near['steps'][0]['quote'] = 'export  async function\thandle(req) {'
        assert L.check_trace(near, t, added, idea)[0], 'whitespace normalized and +-3 lines'
        assert not L.check_trace(tr, t, {'packages/a/src/changed.ts': [40]}, idea)[0], 'no step on an added line'
        ne = json.loads(json.dumps(tr)); ne['steps'][0]['kind'] = 'call'
        assert not L.check_trace(ne, t, added, idea)[0], 'step 1 must be an entry point'
        nv = json.loads(json.dumps(tr)); nv['steps'][2]['value'] = ''
        assert not L.check_trace(nv, t, added, idea)[0], 'each step names the flowing value'
        assert not L.check_trace({'trace': 'NO-TRACE', 'steps': steps}, t, added, idea)[0]
        assert not L.check_trace({'trace': 'TRACE', 'steps': steps[:2]}, t, added, idea)[0], 'at least 3 steps'
        same = json.loads(json.dumps(tr)); same['steps'][0] = {'file': '/repo/packages/a/src/changed.ts', 'line': 2, 'quote': 'if (!x) {',
                                                              'kind': 'entry', 'value': 'x'}
        assert not L.check_trace(same, t, added, idea)[0], 'step 1 is not the changed line itself'
        assert L.quote_at(['a', 'b'], 1, '}') is None, 'quotes shorter than 8 characters never match'
        nl = json.loads(json.dumps(tr)); nl['steps'][1]['line'] = 0
        assert not L.check_trace(nl, t, added, idea)[0], 'L3-CODE-REV M6: a step without a line number is invalid'
        nl['steps'][1].pop('line')
        assert not L.check_trace(nl, t, added, idea)[0]
    finally:
        shutil.rmtree(t)


def test_score_and_merge():
    dos = {'changed_symbols': [{'name': 'changedFn', 'file': 'packages/a/src/changed.ts', 'line': 1, 'n_readers_outside_diff': 2}],
           'untested_symbols': [{'name': 'changedFn'}], 'deleted_lines': [{'file': 'packages/a/src/changed.ts', 'line': 4}]}
    added = {'packages/a/src/changed.ts': [2, 3]}
    base = {'file': 'packages/a/src/changed.ts', 'line': 3, 'trigger': 'an empty string', 'wrong_outcome': 'w', 'expected': 'e',
            'source': 'GEN', 'impact_gen': 'data'}
    s, why = L.code_score({**base, 'roles': ['GEN']}, added, dos)
    assert s == 15 + 10 + 10 + 10 + 10 and 'changed line' in why, (s, why)
    s2, _ = L.code_score({**base, 'roles': ['GEN', 'READERS', 'DELETED', 'L-DTO']}, added, dos)
    assert s2 == s + 10, 'agreement adds at most 10'
    s3, _ = L.code_score({**base, 'file': 'packages/@n8n/permissions/src/x.ts', 'line': 9, 'impact_gen': 'user-facing', 'roles': ['GEN']}, added, dos)
    assert s3 == 15 + 5, 'surface weight (scope) + user-facing'
    ideas = [{**base, 'id': 'GEN-0'}, {**base, 'id': 'READERS-1', 'source': 'READERS', 'trigger': '  When an EMPTY string. '},
             {**base, 'id': 'DELETED-0', 'source': 'DELETED', 'line': 4}, {**base, 'id': 'GEN-1', 'trigger': 'a null value'}]
    m = L.merge_exact(ideas)
    assert len(m) == 3 and m[0]['members'] == ['GEN-0', 'READERS-1'] and m[0]['roles'] == ['GEN', 'READERS'], m
    assert len({x['iid'] for x in m}) == 3


def test_budget():
    b = L.Budget()
    sp = {'v': 7.0}
    f = lambda d: sp['v']
    assert b.reserve('d', 2.0, 10.0, f)
    assert not b.reserve('x', 4.0, 10.0, f), 'cap fails when nothing is in flight'
    got = []
    th = threading.Thread(target=lambda: got.append(b.reserve('d', 2.0, 10.0, f)))
    th.start()
    time.sleep(0.3)
    assert not got, 'waits while another agent is in flight'
    sp['v'] = 7.5   # the first agent spent $0.5 of its $2 reservation
    b.release('d', 2.0)
    th.join(5)
    assert got == [2.0]
    b.release('d', 2.0)
    sp['v'] = 9.5
    assert not b.reserve('d', 1.2, 10.0, f), 'hard cap'


def test_budget_grant_rest():
    """FIX-S2: with nothing in flight, the rest of the cap is granted if it is >= min_amount; else capped (0)."""
    b = L.Budget()
    f = lambda d: 8.26
    g = b.reserve('d', 0.6, 8.8, f, min_amount=0.24)
    assert g == 0.54, g
    b.release('d', g)
    assert b.reserve('d', 1.2, 8.8, f, min_amount=0.48) == 0.54
    b.release('d', 0.54)
    assert b.reserve('d', 1.2, 8.8, lambda d: 8.5, min_amount=0.48) == 0, 'rest below min_amount -> capped'
    assert b.reserve('d', 0.6, 10.0, f) == 0.6


def test_gen_budgets_and_slice_ideas():
    """FIX-S1: generator caps sum <= GEN_SHARE x PR cap; small PRs keep the role caps; slices write max 2 ideas."""
    small = [('GEN', 'GEN', None, None, 'opus'), ('READERS', 'READERS', None, None, 'opus'),
             ('TEST-FIRST', 'TEST-FIRST', None, None, 'sonnet'), ('DELETED', 'DELETED', None, None, 'sonnet')]
    b = L.gen_budgets(small)
    assert b == {'GEN': 1.6, 'READERS': 1.6, 'TEST-FIRST': 0.8, 'DELETED': 0.8}, b
    big = [(f'GEN-s{k}', 'GEN', None, ['x'], 'opus') for k in (1, 2, 3)] + small[1:] + \
          [('L-SCOPE', 'LENS', 'SCOPE', None, 'opus'), ('L-FE-STATE', 'LENS', 'FE-STATE', None, 'opus')]
    b = L.gen_budgets(big)
    assert sum(b.values()) <= L.GEN_PHASE_CAP + 1e-9 and L.GEN_PHASE_CAP == 5.0, b
    assert b['READERS'] == 2 * b['TEST-FIRST'] and b['GEN-s1'] < b['READERS'], b
    assert L.max_ideas('GEN-s2') == 2 and L.max_ideas('GEN-s2-rerun') == 2 and L.max_ideas('GEN') == 3
    assert 'at most 2 ideas' in L.P.gen_prompt('GEN', None, ['a.ts']) and 'at most 2 ideas' not in L.P.gen_prompt('GEN')


def test_final_state_bookkeeping():
    """FIX-S4: an idea whose prover ran is never OPEN-BUDGET; a retry or tracer that did not run keeps the prover state."""
    v = {'sonnet': {'model': 'sonnet', 'status': 'SETUP'}, 'opus': {'model': 'opus', 'status': 'OPEN-BUDGET'}}
    assert L.final_of(v)['status'] == 'SETUP'
    v['opus']['status'] = 'NOT-REPRODUCED'
    assert L.final_of(v)['status'] == 'NOT-REPRODUCED'
    v = {'sonnet': {'model': 'sonnet', 'status': 'REPRODUCED'}, 'opus': {'model': 'opus', 'status': 'SETUP'}}
    assert L.final_of(v)['model'] == 'sonnet'
    it = lambda i: {'iid': i, 'file': 'packages/a/src/x.ts', 'line': 10 * len(i), 'score': 1, 'trigger': 't', 'wrong_outcome': 'w',
                    'expected': 'e'}
    p2 = {'ideas': [it('I1'), it('I22'), it('I333')]}
    p3 = {'ideas': {'I1': {'final': 'SETUP', 'sonnet': {'status': 'SETUP'}}, 'I22': {'final': 'SETUP', 'sonnet': {'status': 'SETUP'}}}}
    p4 = {'traces': {'I1': {'status': 'OPEN-BUDGET'}, 'I22': {'status': 'NOT-TRACED'}}}
    _, st = L.show(p2, p3, p4)
    assert st == {'I1': 'SETUP (tracer: OPEN-BUDGET)', 'I22': 'SETUP (tracer: NOT-TRACED)', 'I333': 'OPEN-BUDGET'}, st


def test_postcss_env():
    """FIX-S3: a PostCSS plugin that resolves only through the pnpm hoist folder gets NODE_PATH in the l3 test command."""
    t = tempfile.mkdtemp(prefix='l3pc-')
    try:
        pd = 'packages/frontend/ui'
        os.makedirs(f'{t}/{pd}/node_modules/.bin')
        open(f'{t}/{pd}/postcss.config.cjs', 'w').write("module.exports = {\n plugins: {\n  // tailwindcss: {},\n  autoprefixer: {},\n"
                                                        "  'postcss-nested': { a: { b: 1 } },\n },\n};\n")
        assert L.postcss_plugins(open(f'{t}/{pd}/postcss.config.cjs').read()) == ['autoprefixer', 'postcss-nested']
        assert L.postcss_plugins("module.exports = { plugins: [require('autoprefixer')] }") == ['autoprefixer']
        assert L.env_prefix(t, pd) == '', 'not hoisted: no change'
        L._envcache.clear()
        os.makedirs(f'{t}/{L.PNPM_HOIST}/autoprefixer')
        assert L.env_prefix(t, pd) == 'NODE_PATH=/repo/node_modules/.pnpm/node_modules '
        L._envcache.clear()
        os.makedirs(f'{t}/node_modules/autoprefixer')   # resolvable from a parent folder: no change
        assert L.env_prefix(t, pd) == ''
        c = 'cd /repo/x && N8N_LOG_LEVEL=silent ./node_modules/.bin/vitest run <file>'
        assert L.with_env(c, 'NODE_PATH=/h ') == 'cd /repo/x && NODE_PATH=/h N8N_LOG_LEVEL=silent ./node_modules/.bin/vitest run <file>'
        assert L.with_env(L.with_env(c, 'NODE_PATH=/h '), 'NODE_PATH=/h ').count('NODE_PATH') == 1
        assert L.with_env(None, 'NODE_PATH=/h ') is None
    finally:
        L._envcache.clear()
        shutil.rmtree(t)
    real = f'{L.SB.MX}34041/repo'
    if os.path.exists(real + '/.prep-ok'):
        L.install_harness_env()
        rel = 'packages/frontend/editor-ui/src/features/ai/mcpAccess/SettingsMCPView.test.ts'
        assert 'NODE_PATH=/repo/node_modules/.pnpm/node_modules' in L.FV.harness_cmd(real, rel)
        assert L._FV_HARNESS(real, rel) and 'NODE_PATH' not in L._FV_HARNESS(real, rel), 'frozen command unchanged'


def test_budget_written_before_release():
    """L3-CODE-REV M1: when a waiting reservation wakes up, the finished agent's spend is already on disk."""
    d = tempfile.mkdtemp(prefix='l3b-')
    seen = []
    orig = (L.SB.run_agent, L.GO['on'], L.QGUARD['on'], L.BUD.release)

    def fake(*a, **k):
        return {'output': '{"ideas": []}', 'is_error': False, 'subtype': 'success', 'infra_fail': False, 'quota': False,
                'calls': [], 'audit': [], 'ip': None, 'models': [L.MODELS['opus']], 'usage': {'usd': 1.5, 'turns': 1, 'secs': 0},
                'transcript': 'x.jsonl'}

    def rel(dd, amount):
        seen.append(L.agent_spent(dd))
        orig[3](dd, amount)
    L.SB.run_agent, L.GO['on'], L.QGUARD['on'], L.BUD.release = fake, True, False, rel
    try:
        L.call('1', d, 'GEN', 's', 'p', None, 'opus', 2.0, 5, 10.0, 'P1')
        assert seen == [1.5], seen
    finally:
        L.SB.run_agent, L.GO['on'], L.QGUARD['on'], L.BUD.release = orig
        shutil.rmtree(d)


def test_total_cap_inflight():
    """L3-CODE-REV M2: with --parallel 2, a second PR starts only if the cap holds for both running PRs."""
    started = []
    orig = (L.total_spent, L.quota_gate, L.safe_review, L.GO['on'])
    L.total_spent, L.quota_gate, L.GO['on'] = (lambda: 285.0), (lambda: True), True
    L.safe_review = lambda pr, tag, fs: (started.append(pr), time.sleep(0.5))
    try:
        L.run_many(['a', 'b'], 'x', None, 2)
        assert len(started) == 1, started   # 285 + 10 ok; 285 + 2 x 10 > 300
    finally:
        L.total_spent, L.quota_gate, L.safe_review, L.GO['on'] = orig


def test_prover_status():
    assert L.prover_status({'reproduced': True}, {}) == 'REPRODUCED'
    assert L.prover_status({'reproduced': False, 'why': 'no test file', 'runs': []}, {}) == 'SETUP'
    assert L.prover_status({'reproduced': False, 'runs': [{'repo': 'pass'}, {'repo': 'pass'}]}, {}) == 'TESTED-PASS'
    assert L.prover_status({'reproduced': False, 'runs': [{'repo': 'load_error'}, {'repo': 'other_error'}]}, {}) == 'SETUP'
    assert L.prover_status({'reproduced': False, 'why': 'pre_existing: /base fails with the same assertion',
                            'runs': [{'repo': 'assertion'}, {'repo': 'assertion'}]}, {'kind': 'new_feature'}) == 'PRE-HARNESS'
    assert L.prover_status({'reproduced': False, 'why': 'base did not pass', 'runs': [{'repo': 'assertion', 'base': 'load_error'}] * 2},
                           {'kind': 'regression'}) == 'SETUP'
    assert L.prover_status({'reproduced': False, 'why': 'base did not pass', 'runs': [{'repo': 'assertion', 'base': 'assertion'}] * 2},
                           {'kind': 'regression'}) == 'NOT-REPRODUCED'


def test_show_rule():
    mk = lambda iid, f, ln, sc, imp='user-facing': {'iid': iid, 'file': f, 'line': ln, 'score': sc, 'trigger': 't', 'wrong_outcome': 'w',
                                                    'expected': 'e', 'why': '', 'fix': 'f', 'impact_gen': imp, 'roles': ['GEN']}
    p2 = {'ideas': [mk('A', 'a.ts', 10, 50), mk('B', 'a.ts', 12, 40), mk('C', 'b.ts', 5, 30, 'text-only'), mk('D', 'c.ts', 1, 20),
                    mk('E', 'd.ts', 1, 15), mk('F', 'e.ts', 1, 10), mk('G', 'f.ts', 1, 9)]}
    T = lambda ok=True: {'final': 'REPRODUCED', 'evidence_from': 'sonnet', 'sonnet': {'gate_ok': ok, 'gate_why': [] if ok else ['x'],
                                                                                     'test_file': '/repo/t.test.ts', 'kind': 'regression'}}
    p3 = {'ideas': {'A': T(), 'B': T(), 'C': T(), 'D': T(False), 'E': {'final': 'SETUP'}, 'F': {'final': 'SETUP'}, 'G': {'final': 'TESTED-PASS'}}}
    p4 = {'traces': {'E': {'ok': True, 'status': 'TRACED', 'n_steps': 4}, 'F': {'ok': True, 'status': 'TRACED', 'n_steps': 3}}}
    al, st = L.show(p2, p3, p4)
    assert [a['iid'] for a in al] == ['A', 'B', 'E'], al   # R2a: nearby line, no signatures -> both shown
    assert st['B'] == 'SHOWN-T' and st['C'].startswith('IMPACT-HIDDEN') and st['D'].startswith('GATE') and st['F'] == 'TRACED-NOT-SHOWN'
    assert st['G'] == 'TESTED-PASS' and st['A'] == 'SHOWN-T' and st['E'] == 'SHOWN-R'
    a = al[0]
    assert set(a) >= {'file', 'line', 'problem', 'evidence', 'impact'} and a['problem'].startswith('When t, w instead of e.')


def test_format_and_audit():
    it, why = L.norm_idea({'file': '/repo/x.ts', 'line': '12-14', 'trigger': 'a', 'wrong_outcome': 'b', 'expected': 'c', 'impact': 'Data'}, 'GEN')
    assert it and it['file'] == 'x.ts' and it['line'] == 12 and it['impact_gen'] == 'data'
    assert L.norm_idea({'file': 'x.ts', 'line': 3, 'trigger': 'a', 'wrong_outcome': ''}, 'GEN')[0] is None
    r = L.fix_model_audit({'audit': ['model:claude-sonnet-5-5', 'path:/etc'], 'models': ['claude-sonnet-5-5', 'claude-haiku-4-5']}, 'claude-sonnet-5-5')
    assert r['audit'] == ['path:/etc'] and r['audit_raw'][0].startswith('model:')
    r = L.fix_model_audit({'audit': [], 'models': ['claude-opus-5-5']}, 'claude-sonnet-5-5')
    assert r['audit'] == ['model:claude-opus-5-5'], 'a wrong model still voids'


def test_lenses_and_slices():
    dos = {'surfaces': [{'surface': 'scope', 'strength': 'tests-only'}, {'surface': 'dto', 'strength': 'strong'},
                        {'surface': 'backend-api', 'strength': 'strong'}, {'surface': 'run-mode', 'strength': 'strong'},
                        {'surface': 'fe-state', 'strength': 'strong'}]}
    assert L.choose_lenses(dos) == ['DTO', 'RUN-MODE'], L.choose_lenses(dos)
    t = tree()
    try:
        fs = lambda f, n: {'file': f, 'add': n, 'del': 0, 'reviewable': True, 'test': False, 'status': 'M'}
        small = {'files': [fs('packages/a/src/changed.ts', 100), fs('packages/b/src/other.ts', 100)]}
        assert L.make_slices(small, t) == []
        big = {'files': [fs('packages/a/src/changed.ts', 400), fs('packages/b/src/other.ts', 200), fs('scripts/build.ts', 10)]}
        sl = L.make_slices(big, t)
        assert sl == [['packages/a/src/changed.ts'], ['packages/b/src/other.ts', 'scripts/build.ts']], sl   # tiny slice merged
        big3 = {'files': [fs('packages/a/src/changed.ts', 400), fs('packages/b/src/other.ts', 200), fs('scripts/build.ts', 150)]}
        assert len(L.make_slices(big3, t)) == 3
        assert len(L.gen_jobs({'slices': sl, 'lenses': ['DTO']})) == 2 + 3 + 1
    finally:
        shutil.rmtree(t)


def test_idea_sentence_and_prompts():
    import prompts_l3 as P
    s = P.idea_sentence({'trigger': 'When the list is empty,', 'wrong_outcome': 'the page crashes.', 'expected': 'an empty table'})
    assert s == 'When the list is empty, the page crashes instead of an empty table.', s
    assert 'never close' in P.GEN_SYS.lower() or 'never close or drop' in P.GEN_SYS.lower()
    for k in P.LENSES:
        assert k in P.LENS_TEXT
    assert 'refuted' in P.PROVER_SYS and 'cannot close' in P.TRACER_SYS


def test_pipeline_fake():
    """P0-P5 end to end on one practice PR with a FAKE agent and a FAKE replay (no model, no docker). Checks the stage
    plumbing: parse, merge, score, prover states, Opus retry on setup errors only, tracer only for SETUP, show, summary,
    and --from-stage P5 from stored outputs."""
    pr, f = '34964', 'packages/cli/src/workflows/workflow-finder.service.ts'
    if not os.path.exists(f'{L.SB.MX}{pr}/repo/.prep-ok'):
        print('skip test_pipeline_fake: trees not prepared')
        return
    calls = []
    q64 = 'workflow: { id: true, versionId: true, updatedAt: true },'

    def fake_agent(pr_, role, system, prompt, model=None, effort=None, max_turns=None, tag='', prdir=None, budget=None, keep_dir=None):
        calls.append((role, model))
        idea = lambda trig, ln=64: {'file': f, 'line': ln, 'changed_line': q64, 'trigger': trig, 'wrong_outcome': 'the update fails',
                                    'expected': 'the update succeeds', 'why': 'w', 'impact': 'user-facing', 'fix': 'x'}
        if role in ('GEN', 'READERS'):
            out = {'ideas': [idea('an active workflow'), idea('an archived workflow')] + ([{'file': f}] if role == 'GEN' else [])}
        elif role in ('TEST-FIRST', 'DELETED'):
            out = {'ideas': [idea('a workflow without a project', 63)]}
        elif role.startswith('prover-'):
            if 'Sentence: When an active workflow' in prompt:
                rel = 'packages/cli/src/workflows/__tests__/l3fake.test.ts'
                os.makedirs(os.path.dirname(f'{keep_dir}/tree-diff/repo/{rel}'), exist_ok=True)
                open(f'{keep_dir}/tree-diff/repo/{rel}', 'w').write("import { WorkflowFinderService } from '../workflow-finder.service';\n")
                out = {'result': 'REPRODUCED', 'kind': 'regression', 'test_file': '/repo/' + rel, 'cmd': 'x',
                       'contract': {'why': 'callers read the version', 'source': 'caller', 'quote': q64, 'where': f'/repo/{f}:64'},
                       'goal_quote': '', 'pr_tests_assert_new': 'no'}
            else:
                out = {'result': 'CANNOT_RUN', 'test_file': '', 'notes': 'setup'}
        elif role.startswith('tracer-'):
            out = {'trace': 'NO-TRACE', 'steps': [], 'missing': 'entry'}
        elif role.startswith('intent-'):
            assert 'Sentence:' not in prompt and 'Why (from a reviewer' not in prompt, 'R2c: the checker never sees the idea'
            out = {'verdict': 'NOT_STATED', 'quote': '', 'reason': 'x'}
        else:
            raise AssertionError(role)
        return {'output': json.dumps(out), 'is_error': False, 'subtype': 'success', 'infra_fail': False, 'quota': False,
                'rate_limit': None, 'timed_out': False, 'stderr': '', 'calls': [], 'audit': [], 'ip': None, 'models': [model],
                'usage': {'usd': 0.1, 'turns': 3, 'secs': 1}, 'transcript': 'fake.jsonl'}

    def fake_replay(pr_, out, files, *a, **k):
        rel = out['test_file'].replace('/repo/', '')
        run = {'repo': 'assertion', 'repo_sig': ['Expected: 1', 'Received: 2'], 'repo_tail': '', 'base': 'pass', 'base_ran_ok': True}
        return {'reproduced': True, 'kind': out['kind'], 'test_rel': rel, 'replay_files': [rel], 'runs': [run, run], 'why': None,
                'n_runs': 2, 'signature': ['Expected: 1']}
    tag = 'faketest'
    shutil.rmtree(L.out_dir(tag), ignore_errors=True)
    orig = (L.SB.run_agent, L.FV.replay_merge, L.GO['on'], L.QGUARD['on'])
    L.SB.run_agent, L.FV.replay_merge, L.GO['on'], L.QGUARD['on'] = fake_agent, fake_replay, True, False
    try:
        s = L.review(pr, tag)
        d = L.out_dir(tag) + pr
        s0md = open(f'{d}/pub/s0.md').read()
        assert '/repo/AGENTS.md' not in s0md and '/repo/.agents/' not in s0md and 'Guidance files (/base only)' in s0md, \
            'L3-CODE-REV B2: no /repo guidance list in /pr'
        assert '/base/' in open(f'{d}/pub/dossier.md').read()
        al = json.load(open(f'{d}/alerts.json'))
        p2 = json.load(open(f'{d}/p2.json'))
        assert p2['n_raw'] == 6 and p2['n_merged'] == 3, p2['n_raw']   # GEN+READERS share 2 ideas; TEST-FIRST+DELETED share 1
        assert len(al) == 1 and al[0]['evidence'].startswith('test') and al[0]['file'] == f, al
        st = json.load(open(f'{d}/p5.json'))['states']
        assert sorted(st.values()) == ['SHOWN-T', 'TRACE-INVALID', 'TRACE-INVALID'], st
        roles = [r for r, _ in calls]
        assert sum(r.endswith('-opus') for r in roles) == 2 and sum(r.startswith('tracer-') for r in roles) == 2, roles
        assert dict(calls)['TEST-FIRST'] == L.MODELS['sonnet'] and dict(calls)['GEN'] == L.MODELS['opus']
        assert s['n_format_rejected'] == 1 and s['n_shown'] == 1 and s['usd'] > 0
        n = len(calls)
        L.GO['on'] = False
        s2 = L.review(pr, tag, from_stage='P5')   # show rule only, from stored outputs, $0
        assert len(calls) == n and s2['n_shown'] == 1
    finally:
        L.SB.run_agent, L.FV.replay_merge, L.GO['on'], L.QGUARD['on'] = orig
        shutil.rmtree(L.out_dir(tag), ignore_errors=True)


def test_fix2_mock_scope_and_merge():
    t = tree()
    try:
        g = gate_ctx(t)
        fx = lambda text, idea_file: L.test_facts(text, 'packages/a/src/__tests__/l3.test.ts', t, g['changed_src'], g['readers'],
                                                  g['syms_by_pkg'], g['pkgmap'], idea_file=idea_file)
        assert fx("jest.mock('@x/a');\n", 'packages/a/src/changed.ts')['mocks_changed'] == ['@x/a'], 'R2b: bug in the mocked package'
        assert fx("jest.mock('@x/a');\n", 'packages/b/src/other.ts')['mocks_changed'] == [], 'R2b: bug in another package'
        assert fx("vi.mock('../changed');\n", 'packages/b/src/other.ts')['mocks_changed'] == ['../changed'], 'R2b: file mock counts'
        f = fx("import { changedFn } from '@x/a';\njest.mock('@x/a');\nchangedFn('');\n", 'packages/b/src/other.ts')
        assert not f['calls_changed'], 'R2b: a call through a mocked module is not a call of changed code'
        f = fx("const distFile = path.resolve(__dirname, '../../dist/changed.js');\nspawnSync('node', [distFile]);\n", 'packages/a/src/changed.ts')
        assert f['calls_changed'] and 'built file' in f['calls_how'], f
    finally:
        shutil.rmtree(t, ignore_errors=True)
    a, b = {'file': 'x.ts', 'line': 10}, {'file': 'x.ts', 'line': 12}
    assert L.same_root(a, b, ['Received: "x"'], ['Received: "x"', 'Expected: "y"']), 'R2a: same failure merges'
    assert not L.same_root(a, b, ['Received: "x"'], ['Received: "z"']), 'R2a: other failure stays apart'
    assert not L.same_root(a, b, ['Received: "x"'], None), 'R2a: nearby line, one side without a signature -> show both'
    assert L.same_root(a, {'file': 'x.ts', 'line': 10}, ['Received: "x"'], ['Received: "z"']), 'R2a: same line -> one alert'
    assert not L.same_root(a, {'file': 'x.ts', 'line': 20}, ['s'], ['s'])
    assert not L.same_root(a, b, ['expected 1 to be +0', '+ 1', '- 0'], ['expected true to be false', '+ 1', '- 0']), 'diff lines do not merge'


def test_fix2_intent_block():
    prmd = 'This PR makes listItems return an empty array when the filter is empty.\nAlso refactor the store.'
    toks = L.intent_tokens(['Expected: ["a"]', 'Received: []'], "import { listItems } from '../x';", {'listItems', 'other'})
    assert 'listitems' in toks and 'expected' not in toks
    ok_q = 'This PR makes listItems return an empty array when the filter is empty.'
    assert L.intent_block({'verdict': 'INTENDED', 'quote': ok_q}, prmd, toks), 'quote in pr.md that names the symbol'
    assert not L.intent_block({'verdict': 'INTENDED', 'quote': 'Also refactor the store.'}, prmd, toks), 'too short / no token'
    assert not L.intent_block({'verdict': 'INTENDED', 'quote': 'This PR makes listItems return null always and forever.'}, prmd, toks), 'not verbatim'
    assert not L.intent_block({'verdict': 'NOT_STATED', 'quote': ok_q}, prmd, toks)



def test_fix3_second_tier():
    mk = lambda iid, ln: {'iid': iid, 'file': 'a.ts', 'line': ln, 'score': 1, 'trigger': 't', 'wrong_outcome': 'w', 'expected': 'e',
                          'why': '', 'fix': 'f', 'impact_gen': 'user-facing', 'roles': ['GEN']}
    R = lambda why, fin='REPRODUCED', ok=False: {'final': fin, 'evidence_from': 'sonnet', 'sonnet': {
        'gate_ok': ok, 'gate_why': why, 'why': None, 'test_file': '/repo/t.test.ts', 'kind': 'regression'}}
    ns = {'final': 'NOT-REPRODUCED', 'evidence_from': 'sonnet', 'sonnet': {'why': 'no failure signature', 'kind': 'new_feature'}}
    bp = {'final': 'NOT-REPRODUCED', 'evidence_from': 'sonnet', 'sonnet': {'why': 'base did not pass', 'kind': 'regression'}}
    p2 = {'ideas': [mk('L', 100), mk('M', 200), mk('N', 300), mk('B', 400), mk('P', 10), mk('Q', 10), mk('S', 500)]}
    p3 = {'ideas': {'L': R(['test does not call changed code']), 'M': R(['test mocks a changed module']), 'N': ns, 'B': bp,
                    'P': R([], ok=True), 'Q': R(['test does not call changed code']), 'S': {'final': 'SETUP'}}}
    al, st = L.show(p2, p3, {})
    assert [a['iid'] for a in al] == ['P', 'L', 'N'], al   # proven first; Q merges with P (same line)
    assert st['L'] == st['N'] == 'SHOWN-U' and st['M'].startswith('GATE') and st['B'] == 'NOT-REPRODUCED' and st['S'] == 'SETUP'
    assert 'not fully proven' in al[1]['evidence'] and 'import check' in al[1]['evidence']
    assert L.untested_kind(bp) is None and L.untested_kind(ns) == 'nosig'



def test_fix4_runners_impact_tracer():
    assert L.script_cmd('docker/test-get-n8n.sh').startswith('cd /repo && bash ') and L.script_cmd('a/x.test.mjs').startswith('cd /repo && node --test')
    assert L.script_cmd('a/b.ts') is None and L.L3_TESTFILE.search('docker/test-get.sh') and not L.L3_TESTFILE.search('docker/get.sh')
    sh = lambda rc, body: L.l3_classify_script(rc, body + f'\nL3-SHELL-RC={rc}')
    assert sh(0, 'L3-PASS: a') == 'pass' and sh(1, 'L3-ASSERT: 1 / 2') == 'assertion' and sh(127, 'bash: x: command not found') == 'other_error'
    assert L.l3_classify_script(1, 'Tests 1 failed') is None, 'not a script run -> frozen rules'
    nd = 'not ok 1 - a\n  code: ERR_ASSERTION\n# pass 0\n# fail 1\nL3-NODE-RC=1'
    assert L.l3_classify_script(1, nd) == 'assertion' and L.l3_classify_script(1, 'SyntaxError\nL3-NODE-RC=1') == 'other_error'
    assert L.l3_tests_ran_ok('L3-PASS: a\nL3-SHELL-RC=0') and not L.l3_tests_ran_ok('L3-SHELL-RC=0')
    assert any(x.startswith('L3-ASSERT:') for x in L.l3_sig8('L3-ASSERT: 1 / 2\nL3-SHELL-RC=1'))
    it = lambda f: {'file': f, 'impact_gen': 'user-facing'}
    assert L.final_impact(it('.devcontainer/x.sh'))[0] == 'dev-tooling'
    assert L.final_impact(it('.devcontainer/x.sh'), None, True)[0] == 'build-env (test replayed)'
    assert L.final_impact(it('packages/workflow/tsconfig.build.cjs.json'), None, True)[0] in L.SHOW_IMPACT
    assert L.final_impact(it('packages/testing/playwright/composables/C.ts'), None, True)[0] == 'dev-tooling', 'test support stays hidden'
    assert L.final_impact(it('packages/cli/vitest.config.ts'), None, True)[0] == 'dev-tooling'
    f = L.test_facts('bash "$ROOT/docker/get-n8n.sh" --x', 'docker/test-get.sh', '/nonexistent', {'docker/get-n8n.sh'}, set(), {}, {})
    assert f['calls_changed'] and 'runs changed file' in f['calls_how']
    f = L.test_facts('grep -q curl docker/get-n8n.sh || exit 1', 'docker/test-get.sh', '/nonexistent', {'docker/get-n8n.sh'}, set(), {}, {})
    assert not f['calls_changed'], 'reading the script text is not running it'
    assert L.l3_harness_cmd('/nonexistent', 'packages/x/scripts/test-a.sh').startswith('cd /repo && bash'), 'shell first (H3)'
    assert '--test-reporter=tap' in L.script_cmd('a/x.test.mjs')
    for t in ('bash -x /repo/docker/get-n8n.sh', '  docker/get-n8n.sh --y', '. docker/get-n8n.sh'):
        assert L.test_facts(t, 'docker/test-get.sh', '/nonexistent', {'docker/get-n8n.sh'}, set(), {}, {})['calls_changed'], t
    assert sh(1, 'curl: command not found\nL3-ASSERT: a / b') == 'other_error', 'sandbox env error is not an assertion'


def test_fix4_import_does_not_patch_verifier():
    import subprocess as sp   # code rev L3: a fresh process, independent of test order
    code = ('import sys; sys.path.insert(0, "."); import fa_verify as FV, l3_run as L; '
            'print(FV.harness_cmd is L.l3_harness_cmd or FV.written_tests is L.l3_written_tests or FV.one_run is L.l3_one_run)')
    out = sp.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__))).stdout
    assert out.strip().endswith('False'), 'importing l3_run must not change the frozen verifier (judge_l3 imports l3_run): ' + out



def test_fix4_gap():
    rx = L.DECISION_RX
    assert rx.search('if (a) return b;') and rx.search('const x = y ?? 1;') and rx.search('return a ? b : c;')
    assert not rx.search('const x = foo(bar);') and not rx.search('return value;')
    assert '{points}' not in L.P.gap_prompt(['a.ts:1: if (x)']) and 'a.ts:1: if (x)' in L.P.gap_prompt(['a.ts:1: if (x)'])


def test_fix5_pairs_and_tier2_replay():
    mk = lambda iid, ln, f='a.ts': {'iid': iid, 'file': f, 'line': ln, 'score': 1, 'trigger': 't', 'wrong_outcome': 'w',
                                    'expected': 'e', 'why': '', 'fix': 'f', 'impact_gen': 'user-facing', 'roles': ['GEN']}
    T = lambda sig: {'final': 'REPRODUCED', 'evidence_from': 'sonnet', 'sonnet': {'gate_ok': True, 'gate_why': [],
                     'test_file': '/repo/t.test.ts', 'kind': 'regression', 'signature': sig}}
    p2 = {'ideas': [mk('A', 10), mk('B', 10), mk('C', 10), mk('D', 10)]}
    p3 = {'ideas': {'A': T(['AssertionError: x']), 'B': T(['AssertionError: y']), 'C': T(['AssertionError: z']), 'D': T([])}}
    assert [a['iid'] for a in L.show(p2, p3, {})[0]] == ['A'], 'no pair verdicts -> old same-line merge'
    assert len(L.dup_pairs(p2, p3)) == 3, 'D has no signature -> no pair'
    pairs = {L.pair_key(x, y): 'DIFFERENT' for x, y, *_ in L.dup_pairs(p2, p3)}
    al, st = L.show(p2, p3, {}, pairs)
    assert [a['iid'] for a in al] == ['A', 'B'] and st['C'] == st['D'] == 'MERGED-SHOWN', 'max 2 per line; no signature merges'
    pairs[L.pair_key(p2['ideas'][0], p2['ideas'][1])] = 'SAME'
    assert [a['iid'] for a in L.show(p2, p3, {}, pairs)[0]] == ['A', 'C']
    assert '{' not in L.P.dup_prompt(mk('A', 1), mk('B', 1), ['x'], ['y'])[:5] and 'REPORT 2' in L.P.dup_prompt(mk('A', 1), mk('B', 1), ['x'], ['y'])
    # T1: tier-2 link test with a regression replay on a build path -> build-env, shown only after an intent check that ran
    U = lambda kind, st: {'final': 'REPRODUCED', 'evidence_from': 'sonnet', 'intent': {'status': st}, 'sonnet': {
        'gate_ok': False, 'gate_why': ['test does not call changed code'], 'test_file': '/repo/t.test.ts', 'kind': kind}}
    q2 = {'ideas': [mk('X', 5, 'packages/workflow/tsconfig.build.cjs.json'), mk('Y', 9, 'packages/workflow/tsconfig.build.cjs.json'),
                    mk('Z', 20, 'packages/workflow/tsconfig.build.cjs.json')]}
    q3 = {'ideas': {'X': U('regression', 'RUN'), 'Y': U('new_feature', 'RUN'), 'Z': U('regression', 'NOT-RUN')}}
    al, st = L.show(q2, q3, {})
    assert [a['iid'] for a in al] == ['X'] and al[0]['impact'].startswith('build-env'), (al, st)
    assert 'dev-tooling' in st['Y'] and 'intent check did not run' in st['Z'], st


if __name__ == '__main__':
    n = 0
    for k, v in sorted(globals().items()):
        if k.startswith('test_') and callable(v):
            v()
            n += 1
            print('ok', k)
    print(f'{n} tests passed')
