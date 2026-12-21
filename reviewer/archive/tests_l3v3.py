"""Unit tests for l3.3 (l3v3.py, prompts_l3v3.py; DESIGN-L3V3.md section 8 as adjudicated). $0, no docker, no model,
no write in a stored run dir.
    python3 tests_l3v3.py
Run tests_l3.py and tests_l3v1.py too (own processes)."""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, threading
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
ROOT = os.path.dirname(HERE.rstrip('/')) + '/'
sys.path.insert(0, HERE)
os.environ.setdefault('FA_OUT_DIR', tempfile.mkdtemp(prefix='l3v3-fa-'))
import l3v3 as V3      # noqa: E402
import l3v1 as V1      # noqa: E402
import l3_run as L     # noqa: E402
import l3_dossier as DS   # noqa: E402
import prompts_l3v1 as P1   # noqa: E402
import prompts_l3v3 as P3   # noqa: E402

sha_f = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
V3.RETRY_SLEEP = 0
L.QGUARD['on'] = False


# ---------------- frozen files ----------------
def test_frozen_files_unchanged():
    fz = json.load(open(HERE + 'review/L3-FREEZE.json'))['sha256']
    assert not [f for f, h in fz.items() if sha_f(HERE + f) != h], 'frozen l3 files changed'
    v1 = json.load(open(HERE + 'newset2-run-v1/FREEZE.json'))['sha256']
    bad = [f for f, h in v1.items() if os.path.exists(HERE + f) and sha_f(HERE + f) != h]
    assert not bad, f'l3.1 frozen files changed: {bad}'
    n3 = json.load(open(ROOT + 'newset3/FREEZE.json'))['files']   # only the mas-exec entries (newset3 data is not read)
    bad = [f for f, h in n3.items() if f.startswith('mas-exec/') and sha_f(ROOT + f) != (h if isinstance(h, str) else h.get('sha256'))]
    assert not bad, f'newset3/FREEZE.json files changed: {bad}'
    for l in open(HERE + 'idea-check/FREEZE.sha256'):
        p = l.split()
        if len(p) == 2:
            assert sha_f(HERE + p[1]) == p[0], f'{p[1]} differs from idea-check/FREEZE.sha256'
    st = json.load(open(HERE + 'review/STEP5-HASHES.json'))['state']['files']
    assert sha_f(HERE + 'sandbox.py') == st['mas-exec/sandbox.py'], 'sandbox.py must stay equal to STEP5-HASHES.json'


def test_switch_installed():
    assert L.P is P1 and L.VERSION == 'l3.1', 'l3.3 does not change the l3.1 prompt module'
    assert L.stage_p0 is V3.stage_p0 and L.stage_p5 is V3.stage_p5 and L.run_many is V3.run_many
    assert V3._orig['stage_p0'] is V1.stage_p0 and V3._orig['stage_p5'] is V1.stage_p5
    for n in ('show', 'gen_jobs', 'norm_idea', 'stage_p1', 'stage_p2', 'test_gate', 'final_impact', 'test_facts'):
        assert getattr(L, n) is getattr(V1, n), n
    for n in ('call', 'call_checked', 'prove_one', 'stage_p3', 'stage_p4', 'same_root', 'quota_mid', 'agent_spent'):
        assert getattr(L, n).__module__ == 'l3_run', n
    assert L.CAP_PR == 13.0 and L.GEN_PHASE_CAP == 7.0 and L.USD['gen_opus'] == 1.6


ARM_PROBE = r'''
import json, sys, os
sys.path.insert(0, %r)
if %r:
    import l3v3 as V3
    V3.configure(explorer=False)
import l3v1 as V, l3_run as L, prompts_l3v1 as P1
run = %r + 'newset-run/out-l3-newset'
print(json.dumps({'prompt_sha': L.sha(P1.all_texts())[:12], 'P': L.P.__name__, 'cap': [L.CAP_PR, L.GEN_PHASE_CAP],
                  'plan': V.plan(run), 'usd': L.USD}, sort_keys=True))
'''


def test_arm_a_same_prompt_sha_and_job_plan():
    env = dict(os.environ, FA_OUT_DIR=os.environ['FA_OUT_DIR'])
    out = [subprocess.run([sys.executable, '-c', ARM_PROBE % (HERE, imp, HERE)], capture_output=True, text=True, env=env,
                          cwd=HERE, timeout=600) for imp in (False, True)]
    for o in out:
        assert o.returncode == 0, o.stderr[-800:]
    a, b = (json.loads(o.stdout.strip().splitlines()[-1]) for o in out)
    assert a == b, 'arm A via l3v3 import = l3.1 (prompt_sha, job plan, caps, budgets)'
    assert a['P'] == 'prompts_l3v1' and len(a['plan']) > 20


# ---------------- per-call tool list ----------------
def test_tool_list_per_call():
    SB = L.SB
    assert isinstance(SB.ALLOWED_TOOLS, V3.ToolList) and tuple(SB.ALLOWED_TOOLS) == ('Read', 'Grep', 'Glob', 'Bash', 'Write')
    assert ','.join(SB.ALLOWED_TOOLS) == 'Read,Grep,Glob,Bash,Write', 'default list unchanged'
    calls = [{'name': 'Bash', 'input': {'command': 'ls'}}, {'name': 'Read', 'input': {'file_path': '/repo/a.ts'}}]
    final = {'modelUsage': {'claude-opus-5-5': {}}}
    assert SB.audit(calls, [], final) == [], 'default audit: Bash allowed'
    assert V3.audit_tools(calls, [], final, tools=V3.EXPLORER_TOOLS) == ['tool:Bash'], 'per-call audit list'
    seen = {}

    def fake_run_agent(*a, **kw):
        seen['cli'] = ','.join(SB.ALLOWED_TOOLS)
        seen['audit'] = SB.audit(calls, [], final)
        other = {}
        t = threading.Thread(target=lambda: other.update(cli=','.join(SB.ALLOWED_TOOLS)))
        t.start(); t.join()
        seen['other_thread'] = other['cli']
        return {}
    old = SB.run_agent
    SB.run_agent = fake_run_agent
    try:
        V3.run_agent_tools('1', 'EXPLORER', 's', 'p', tools=V3.EXPLORER_TOOLS)
    finally:
        SB.run_agent = old
    assert seen == {'cli': 'Read,Grep,Glob', 'audit': ['tool:Bash'], 'other_thread': 'Read,Grep,Glob,Bash,Write'}, seen
    assert ','.join(SB.ALLOWED_TOOLS) == 'Read,Grep,Glob,Bash,Write', 'override removed after the call'
    src = open(HERE + 'sandbox.py').read()
    assert "'--tools', ','.join(ALLOWED_TOOLS)" in src and 'if name not in ALLOWED_TOOLS:' in src, \
        'run_agent and audit read the global list (the per-call view reaches both)'
    assert V3.EXPLORER_TOOLS == ('Read', 'Grep', 'Glob')


# ---------------- fixture: one PR dir and its trees ----------------
SVC = """export function loadItems(limit: number) {
  const all = fetchAllItems(store);
  return all.slice(0, limit);
}
"""
SVC_BASE = """export function loadItems(limit: number) {
  const all = fetchAllItems(store);
  return all;
}
export function legacyCount(items: Item[]) {
  return items.length;
}
"""
CALLER = """import { loadItems } from '../../a/src/svc';
export const firstItem = () => loadItems(10)[0];
export const lastItem = () => loadItems(10).at(-1);
"""
TYPES = """export interface ItemShape {
  id: string;
  label?: string;
}
"""
DIFF = """diff --git a/packages/a/src/svc.ts b/packages/a/src/svc.ts
--- a/packages/a/src/svc.ts
+++ b/packages/a/src/svc.ts
@@ -1,7 +1,4 @@
 export function loadItems(limit: number) {
   const all = fetchAllItems(store);
-  return all;
-}
-export function legacyCount(items: Item[]) {
-  return items.length;
+  return all.slice(0, limit);
 }
"""
MD = """# PR dossier 1: t

Computed by code (no model). Files 1.

## Surfaces (risk order)

## Changed symbols and readers outside the diff
- `loadItems` (exported function, packages/a/src/svc.ts:1): 1 reader files
  - packages/b/src/caller.ts

## Deleted lines (3; 0 moved lines skipped)

## PR's own tests
- none

Caps hit: none. Errors: none. Time 0.5 s.
"""


def sym(name, kind='function', file='packages/a/src/svc.ts', line=1, exported=True, removed=False, readers=(), ci=False):
    return {'name': name, 'kind': kind, 'file': file, 'line': line, 'exported': exported, 'removed': removed,
            'component_internal': ci, 'readers': list(readers), 'n_readers_outside_diff': len(readers)}


DOSSIER = {'pr': '1', 'files': [{'file': 'packages/a/src/svc.ts', 'test': False, 'status': 'M', 'reviewable': True},
                                {'file': 'packages/a/src/svc.test.ts', 'test': True, 'status': 'M', 'reviewable': True}],
           'changed_symbols': [sym('loadItems', readers=['packages/b/src/caller.ts']),
                               sym('legacyCount', line=4, removed=True)],
           'routes_changed': [], 'pr_tests': [{'file': 'packages/a/src/svc.test.ts', 'status': 'M'}]}


def make_pr(tmp, md=MD, dossier=DOSSIER):
    trees = {'repo': f'{tmp}/repo', 'base': f'{tmp}/base'}
    files = {'repo/packages/a/src/svc.ts': SVC, 'repo/packages/b/src/caller.ts': CALLER, 'repo/packages/b/src/types.ts': TYPES,
             'repo/packages/a/src/x.ee.ts': 'export const secretValue = computeLicense(1);\n',
             'repo/AGENTS.md': '# rules\nexport function loadItems is documented here\n',
             'repo/packages/a/src/svc.test.ts': "expect(loadItems(2)).toHaveLength(2);\n",
             'base/packages/a/src/svc.ts': SVC_BASE}
    for p, t in files.items():
        os.makedirs(os.path.dirname(f'{tmp}/{p}'), exist_ok=True)
        open(f'{tmp}/{p}', 'w').write(t)
    d = f'{tmp}/run/out-l3-x/1'
    os.makedirs(f'{d}/dossier')
    os.makedirs(f'{d}/pub/hunks')
    open(f'{d}/dossier/1.md', 'w').write(md)
    json.dump(dossier, open(f'{d}/dossier/1.json', 'w'))
    shutil.copy(f'{d}/dossier/1.md', f'{d}/pub/dossier.md')
    open(f'{d}/pub/diff.patch', 'w').write(DIFF)
    open(f'{d}/pub/pr.md', 'w').write('# PR #1: t\n')
    open(f'{d}/pub/hunks/index.tsv', 'w').write('x\n')
    json.dump({'pr': '1', 'jobs': [], 'v1': {'version': 'l3.1'}}, open(f'{d}/p0.json', 'w'))
    return d, trees


def good_json(**extra):
    t1 = {'target': 'loadItems', 'file': 'packages/a/src/svc.ts', 'line': 1, 'added': False,
          'callers': [{'at': '/repo/packages/b/src/caller.ts:2', 'quote': 'export const firstItem = () => loadItems(10)[0];',
                       'passes': 'limit 10', 'relies_on': 'a non-empty array; index 0'}],
          'callees': [{'name': 'fetchAllItems', 'at': '/repo/packages/a/src/svc.ts:2', 'quote': 'const all = fetchAllItems(store);',
                       'requires': 'a store', 'promises': 'an array'}],
          'contracts': [{'at': '/repo/packages/b/src/types.ts:1', 'quote': 'export interface ItemShape {', 'defines': 'item shape'}],
          'tests': [{'at': '/repo/packages/b/src/caller.ts:3', 'quote': 'export const lastItem = () => loadItems(10).at(-1);',
                     'asserts': 'last item', 'covers_changed_branch': 'maybe'}],
          'same_name': [], 'other_side': [],
          'differences': [{'a': '/repo/packages/b/src/caller.ts:2', 'b': '/repo/packages/b/src/types.ts:1', 'what': 'shape vs index'},
                          {'a': '/repo/packages/b/src/nowhere.ts:9', 'b': '/repo/packages/b/src/types.ts:1', 'what': 'x'}],
          'not_found': ['Q5', 'Q6 none']}
    t2 = {'target': 'legacyCount', 'file': 'packages/a/src/svc.ts', 'line': 4,
          'callers': [{'at': '/base/packages/a/src/svc.ts:2', 'quote': 'const all = fetchAllItems(store);',
                       'passes': 'items', 'relies_on': 'count'}],
          'contracts': [{'at': '/base/packages/a/src/svc.ts:4', 'quote': 'export function legacyCount(items: Item[]) {',
                         'defines': 'deleted lines: the diff shows them'}]}
    js = {'targets': [t1, t2], 'added_targets': []}
    js.update(extra)
    return json.dumps(js)


def fake_result(output='', **kw):
    r = {'output': output, 'is_error': False, 'subtype': 'success', 'infra_fail': False, 'quota': False, 'timed_out': False,
         'calls': [{'name': 'Read', 'input': {'file_path': '/repo/packages/b/src/caller.ts'}}], 'audit': [],
         'models': ['claude-opus-5-5'], 'usage': {'usd': 0.9, 'turns': 20, 'secs': 300}, 'transcript': '/x/t-1700000000.jsonl',
         'ip': None, 'stderr': ''}
    r.update(kw)
    return r


class Fake:
    def __init__(self, *results):
        self.results, self.n, self.kw = list(results), 0, []

    def __call__(self, *a, **kw):
        self.kw.append(kw)
        r = self.results[min(self.n, len(self.results) - 1)]
        self.n += 1
        return dict(r)


def run_p0b(d, trees, fake, p0=None):
    old_ra, old_tr = V3.run_agent_tools, V3.trees_of
    V3.run_agent_tools, V3.trees_of = fake, (lambda pr: trees)
    L.GO['on'] = True
    try:
        return V3.stage_p0b('1', d, p0 if p0 is not None else L.jload(f'{d}/p0.json'))
    finally:
        V3.run_agent_tools, V3.trees_of = old_ra, old_tr
        L.GO['on'] = False


# ---------------- targets ----------------
def test_target_selection():
    syms = [sym(f'f{i}', readers=['r'] * i) for i in range(6)]
    syms += [sym('gone', removed=True, exported=False, file='packages/a/src/old.ts', line=7, readers=['x.ts']),
             sym('helper', kind='method', exported=False, readers=['a', 'b', 'c', 'd', 'e', 'f', 'g']),
             sym('inTest', file='packages/a/src/a.test.ts'), sym('lic', file='packages/a/src/a.ee.ts'),
             sym('local', kind='const', file='packages/a/src/C.vue', exported=False, ci=True),
             sym('fieldA', kind='field'), sym('evt', kind='event'), sym('key.a', kind='i18n-key')]
    dos = {'changed_symbols': syms, 'routes_changed': ['GET /items']}
    ts = V3.select_targets(dos)
    names = [t['name'] for t in ts]
    assert names[:4] == ['gone', 'f5', 'f4', 'f3'], names   # removed > exported > readers outside the diff
    assert names[4:] == ['fieldA', 'evt'] and len(ts) == 6
    ts = V3.select_targets({'changed_symbols': syms[:2] + syms[6:8], 'routes_changed': []})
    assert [t['name'] for t in ts][:4] == ['gone', 'f1', 'f0', 'helper'], 'non-exported methods are targets'
    assert not {'inTest', 'lic', 'local'} & set(names), 'no test file, no *.ee.*, no component_internal'
    assert ts[0]['tree'] == 'base' and '/base/packages/a/src/old.ts:7 (removed)' in V3.target_line(1, ts[0])
    # free name places go to symbols; free symbol places go to names
    ts = V3.select_targets({'changed_symbols': [sym(f'f{i}') for i in range(8)], 'routes_changed': []})
    assert len(ts) == 6 and all(t['kind'] == 'function' for t in ts)
    ts = V3.select_targets({'changed_symbols': [sym('f0'), sym('fa', kind='field'), sym('fb', kind='field'), sym('fc', kind='field')],
                            'routes_changed': ['POST /x', 'GET /y']})
    assert [t['name'] for t in ts] == ['f0', 'fa', 'fb', 'fc', 'POST /x', 'GET /y']
    # a name that is already a symbol target is not taken two times
    ts = V3.select_targets({'changed_symbols': [sym('same'), sym('same2', kind='field')], 'routes_changed': []})
    assert len(ts) == 2
    assert V3.select_targets({'changed_symbols': [], 'routes_changed': []}) == []
    # route place from the diff; readers max 4, no *.ee.*
    d = 'diff --git a/p/src/r.ts b/p/src/r.ts\n--- a/p/src/r.ts\n+++ b/p/src/r.ts\n@@ -1,1 +1,2 @@\n x\n+router.get("/items", h);\n'
    ts = V3.select_targets({'changed_symbols': [sym('r', readers=['a', 'b', 'c.ee.ts', 'd', 'e', 'f'])], 'routes_changed': ['GET /items']}, d)
    assert ts[1]['file'] == 'p/src/r.ts' and ts[1]['line'] == 2 and ts[0]['readers'] == ['a', 'b', 'd', 'e']


def test_target_count_report_on_stored_dossiers():
    rep = V3.target_report()
    assert {'l3-dossier', 'set1', 'set2'} <= set(rep), rep.keys()
    for g, r in rep.items():
        assert r['n_prs'] > 0 and max(r['hist']) <= V3.MAX_TARGETS
        print(f"  target count {g}: {r['n_prs']} PRs, NO-TARGETS {r['n_no_targets']} {r['no_targets']}, hist {r['hist']}, mean {r['mean']}")
    assert rep['set1']['n_prs'] >= 50 and rep['set2']['n_prs'] >= 20
    print('  smoke pick (set 1):', V3.smoke_pick(rep))


# ---------------- code check ----------------
def test_code_check_rules():
    tmp = tempfile.mkdtemp(prefix='l3v3cc-')
    d, trees = make_pr(tmp)
    targets = V3.select_targets(DOSSIER, DIFF)
    js = json.loads(good_json())
    t1 = js['targets'][0]
    t1['same_name'] = [
        {'at': '/repo/packages/b/src/caller.ts:9', 'quote': 'export const firstItem = () => loadItems(10)[0];', 'agrees': 'yes', 'note': ''},  # +-3 miss
        {'at': '/repo/packages/a/src/x.ee.ts:1', 'quote': 'export const secretValue = computeLicense(1);', 'agrees': 'no', 'note': ''},
        {'at': '/repo/AGENTS.md:2', 'quote': 'export function loadItems is documented here', 'agrees': 'no', 'note': ''},
        {'at': '/repo/packages/a/src/svc.test.ts:1', 'quote': 'expect(loadItems(2)).toHaveLength(2);', 'agrees': 'no', 'note': ''},
        {'at': '/repo/packages/a/src/svc.ts:3', 'quote': 'return all.slice(0, limit);', 'agrees': 'no', 'note': ''},   # diff rule
        {'at': '/repo/packages/b/src/caller.ts:2', 'quote': '(10)[0];', 'agrees': 'no', 'note': ''},   # under 12 characters
        {'at': '/repo/packages/b/src/types.ts:3', 'quote': '  label?: string;\n}', 'agrees': 'no', 'note': 'x'},
        {'at': 'packages/b/src/types.ts', 'quote': 'export interface ItemShape {', 'agrees': 'no', 'note': ''}]   # no line
    t1['other_side'] = [{'boundary': 'b', 'at': '/repo/packages/a/src/svc.ts:3', 'quote': 'return all.slice(0, limit);', 'expects': 'x'}]
    t1['callers'] *= 4   # list cap 3
    t1['callers'][0] = dict(t1['callers'][0], passes='a wrong value ' + 'p' * 400)
    chk = V3.check_brief(js, targets, DOSSIER, DIFF, trees)
    dr = chk['dropped']
    assert dr == {'quote': 1, 'quote no identifier': 1, 'path ee': 1, 'path guidance': 1, 'path pr test': 1, 'diff': 2,
                  'no at': 1, 'list cap': 1, 'difference': 1}, dr   # diff 2: an added /repo line and a deleted /base line
    b1 = chk['blocks'][0]
    kinds = [e['q'] for e in b1['entries']]
    assert kinds.count('callers') == 3 and 'other_side' in kinds, 'diff rule does not apply to other-side entries'
    assert [e for e in b1['entries'] if e['q'] == 'same_name'][0]['at'] == '/repo/packages/b/src/types.ts:3'
    c = b1['entries'][0]
    assert len(c['passes']) == V3.TEXT_MAX and c['at'] == '/repo/packages/b/src/caller.ts:2'
    assert [e for e in b1['entries'] if e['q'] == 'tests'][0]['covers_changed_branch'] == 'unknown'
    assert len(b1['differences']) == 1 and b1['not_found'] == ['Q5', 'Q6']
    assert [e['at'] for e in chk['blocks'][1]['entries']] == ['/base/packages/a/src/svc.ts:2'], 'removed symbol quoted in /base'
    assert chk['verdict_words'] == 1, 'counted, not removed'
    assert V3._quote('a\nb\nc\nd') == 'a\nb\nc' and len(V3._quote('x' * 500)) == V3.QUOTE_CHARS
    assert not V3.IDENT.search('{ }); ] ;') and V3.IDENT.search('items.length')
    # identifier rule: a quote with no identifier is dropped even if it matches
    js2 = {'targets': [{'target': 'loadItems', 'callers': [{'at': '/repo/packages/a/src/svc.ts:4', 'quote': '}' * 1}]}]}
    assert V3.check_brief(js2, targets, DOSSIER, DIFF, trees)['dropped'] == {'quote no identifier': 1}
    # added targets: flag, cap 2, reason line
    add = lambda n: {'target': n, 'added': True, 'file': '/repo/packages/b/src/caller.ts', 'line': 2,
                     'callers': [{'at': '/repo/packages/b/src/caller.ts:2', 'quote': 'export const firstItem = () => loadItems(10)[0];'}]}
    js3 = {'targets': [add('A1'), add('A2'), add('A3'), dict(add('A4'), added=False)], 'added_targets': [{'target': 'A1', 'reason': 'r1'}]}
    chk3 = V3.check_brief(js3, targets, DOSSIER, DIFF, trees)
    assert [b['target']['name'] for b in chk3['blocks']] == ['A1', 'A2'] and chk3['dropped']['added over cap'] == 2
    assert chk3['blocks'][0]['target']['reason'] == 'r1' and '(added: r1, packages/b/src/caller.ts:2)' in V3.render(chk3['blocks'])


def test_render_and_size_cap_cut_order():
    tmp = tempfile.mkdtemp(prefix='l3v3cap-')
    d, trees = make_pr(tmp)
    targets = V3.select_targets(DOSSIER, DIFF)
    chk = V3.check_brief(json.loads(good_json()), targets, DOSSIER, DIFF, trees)
    sec = V3.render(chk['blocks'])
    assert sec.startswith(P3.BRIEF_HEAD + '\n' + P3.BRIEF_NOTE) and 'descriptions are the agent' in sec
    assert '### `loadItems` (function, packages/a/src/svc.ts:1)' in sec
    assert '- caller /repo/packages/b/src/caller.ts:2: passes limit 10; relies on a non-empty array; index 0\n  > export const firstItem' in sec
    assert '- callee fetchAllItems /repo/packages/a/src/svc.ts:2: requires a store; promises an array\n  > ' in sec
    assert '- contract /repo/packages/b/src/types.ts:1: item shape\n  > export interface ItemShape {' in sec
    assert '- test /repo/packages/b/src/caller.ts:3: asserts last item; covers changed branch: unknown\n- difference' in sec
    assert '- not found: Q5, Q6' in sec and '\n\n## ' not in sec
    # cut order: last target first, differences last
    blocks = json.loads(json.dumps(chk['blocks']))
    full = V3.render(blocks)
    cut, caps = V3.cap_section(blocks, max_bytes=len(full.encode()) - 10)
    assert caps == ['legacyCount: callers /base/packages/a/src/svc.ts:2'] and '`legacyCount`' not in cut
    # room for the first loadItems entry only: its other entries go (from the end), the difference stays
    blocks = json.loads(json.dumps(chk['blocks']))
    keep1 = json.loads(json.dumps(chk['blocks'][:1]))
    keep1[0]['entries'] = keep1[0]['entries'][:1]
    cut, caps = V3.cap_section(blocks, max_bytes=len(V3.render(keep1).encode()))
    n_entries = sum(len(b['entries']) for b in chk['blocks'])
    assert len(caps) == n_entries - 1 and caps[0].startswith('legacyCount:') and caps[1].startswith('loadItems: tests')
    assert cut == V3.render(keep1) and '- difference: ' in cut, 'differences are cut last'
    blocks = json.loads(json.dumps(chk['blocks']))
    cut, caps = V3.cap_section(blocks, max_bytes=len(V3.render([])) + 10)
    assert cut == V3.render([]) and len(caps) == n_entries, 'a block with no entry is not rendered'
    # 8 KB / 160 lines cap on a large brief
    big = [{'target': {'name': f'T{i}', 'kind': 'function', 'file': 'f.ts', 'line': i},
            'entries': [{'q': 'callers', 'at': f'/repo/f.ts:{j}', 'quote': 'x' * 200 + '\nyy\nzz', 'passes': 'p' * 200,
                         'relies_on': 'r' * 200} for j in range(3)], 'differences': [], 'not_found': []} for i in range(6)]
    sec, caps = V3.cap_section(big)
    assert V3.fits(sec) and caps and caps[0].startswith('T5:') and '`T0`' in sec


def test_insert_place_strip_and_stored_dossier():
    md = open(HERE + 'l3-dossier/33045.md').read()
    sec = P3.BRIEF_HEAD + '\n' + P3.BRIEF_NOTE + '\n\n### `x` (function, a.ts:1)\n- test /repo/a.ts:1: asserts y; covers changed branch: no'
    out = V3.insert_brief(md, sec)
    assert V3.strip_brief(out) == md and V3.brief_of(out) == sec
    a, b = md.splitlines(), out.splitlines()
    assert len(b) == len(a) + len(sec.splitlines()) + 1, 'only the section and one blank line are added'
    i = b.index(V3.SYM_HEAD)
    j = b.index(P3.BRIEF_HEAD)
    nxt = next(k for k in range(i + 1, len(b)) if b[k].startswith('## '))
    assert nxt == j, 'directly after the changed-symbols section'
    assert b[j + len(sec.splitlines()) + 1].startswith('## Deleted lines'), 'next l3.1 section follows'
    assert V3.strip_brief(md) == md and V3.brief_of(md) is None
    # fallback: no symbols header -> at the end, still reversible
    assert V3.strip_brief(V3.insert_brief('# x\nabc\n', sec)) == '# x\nabc\n'


# ---------------- P0b end to end with a fake explorer ----------------
def test_ok_brief_insert_idempotent_one_call():
    tmp = tempfile.mkdtemp(prefix='l3v3ok-')
    d, trees = make_pr(tmp)
    fake = Fake(fake_result(good_json()))
    p0 = run_p0b(d, trees, fake)
    md1 = open(f'{d}/pub/dossier.md', 'rb').read()
    pristine = open(f'{d}/dossier/1.md', 'rb').read()
    assert p0['v3']['explorer_state'] == 'OK' and md1 != pristine
    assert V3.strip_brief(md1.decode()).encode() == pristine, 'only the new section is added'
    assert fake.kw[0]['tools'] == ('Read', 'Grep', 'Glob') and fake.kw[0]['timeout'] == 900 and fake.kw[0]['budget'] == 1.6
    assert fake.kw[0]['max_turns'] == 40 and fake.kw[0]['effort'] == 'high' and fake.kw[0]['model'] == 'claude-opus-5-5'
    p0b = run_p0b(d, trees, fake)   # repeat (resume): no second call, same bytes
    assert fake.n == 1 and open(f'{d}/pub/dossier.md', 'rb').read() == md1
    assert json.load(open(f'{d}/p0.json'))['v3']['brief_sha'] == p0['v3']['brief_sha'] == V3.brief_sha(V3.brief_of(md1.decode()))
    assert p0b['v3'] == p0['v3'] and p0['v3']['prompt_sha'] == L.sha(P3.all_texts())[:12]
    assert not os.path.exists(f'{d}/agents'), 'explorer record not in agents/'
    assert os.path.exists(f'{d}/explorer/EXPLORER.json') and L.agent_spent(d) == 0
    # summary fields (l3.1 P5 replaced by a stub)
    old = V3._orig['stage_p5']
    V3._orig['stage_p5'] = lambda *a: {'pr': '1', 'usd': 7.5}
    V3.configure(explorer=True, roots=[os.path.dirname(d)])
    try:
        s = V3.stage_p5('1', d, json.load(open(f'{d}/p0.json')), {}, {}, {}, {}, 0)
    finally:
        V3._orig['stage_p5'] = old
        V3.configure()
    assert s['brief_sha'] == p0['v3']['brief_sha'] and s['usd_explorer'] == 0.9 and s['usd_total'] == 8.4
    assert s['explorer_state'] == 'OK' and json.load(open(f'{d}/summary.json'))['usd_total'] == 8.4
    assert s['v3']['prompt_sha'] and s['v3']['code_sha'] == V3.code_sha() and s['v3']['n_kept'] >= 5
    # a changed pub/dossier.md brief stops P5
    open(f'{d}/pub/dossier.md', 'wb').write(pristine)
    V3._orig['stage_p5'] = lambda *a: {'pr': '1', 'usd': 7.5}
    try:
        V3.stage_p5('1', d, json.load(open(f'{d}/p0.json')), {}, {}, {}, {}, 0)
        raise AssertionError('brief_sha mismatch must stop')
    except SystemExit:
        pass
    finally:
        V3._orig['stage_p5'] = old


def test_failure_states_byte_identical():
    big = json.dumps({'targets': [{'target': 'loadItems', 'callers': [{'at': '/repo/x.ts:1', 'quote': 'nothing here at all'}]}]})
    cases = {
        'TIMEOUT': fake_result(good_json(), timed_out=True, usage={'usd': 1.6, 'turns': None, 'secs': 900}),
        'BUDGET': fake_result('', subtype='error_max_budget_usd', is_error=True),
        'TURNS': fake_result('', subtype='error_max_turns', is_error=True),
        'INFRA': fake_result('', is_error=True, infra_fail=True, calls=[], usage={'usd': 0, 'turns': 0, 'secs': 1}),
        'VOID': fake_result(good_json(), audit=['tool:Bash']),
        'VOID-guidance': fake_result(good_json(), calls=[{'name': 'Read', 'input': {'file_path': '/repo/AGENTS.md'}}]),
        'VOID-ee': fake_result(good_json(), calls=[{'name': 'Grep', 'input': {'pattern': 'x', 'path': 'packages/a/src/x.ee.ts'}}]),
        'VOID-skills': fake_result(good_json(), calls=[{'name': 'Glob', 'input': {'pattern': '*', 'path': '/repo/.claude/skills'}}]),
        'PARSE': fake_result('I could not finish.'),
        'EMPTY': fake_result(big),
    }
    for name, res in cases.items():
        tmp = tempfile.mkdtemp(prefix='l3v3f-')
        d, trees = make_pr(tmp)
        arm_a = open(f'{d}/pub/dossier.md', 'rb').read()   # = arm A (copy of the pristine dossier)
        fake = Fake(res)
        p0 = run_p0b(d, trees, fake)
        st = p0['v3']['explorer_state']
        assert st == name.split('-')[0], (name, st)
        assert open(f'{d}/pub/dossier.md', 'rb').read() == arm_a, f'{name}: dossier.md must equal arm A'
        assert p0['v3']['brief_sha'] == 'none'
        n = fake.n
        run_p0b(d, trees, fake)
        assert fake.n == n and open(f'{d}/pub/dossier.md', 'rb').read() == arm_a, f'{name}: resume makes no call'
        assert fake.n == (3 if name == 'INFRA' else 1), (name, fake.n)
    # NO-TARGETS: no call, $0
    tmp = tempfile.mkdtemp(prefix='l3v3nt-')
    d, trees = make_pr(tmp, dossier={**DOSSIER, 'changed_symbols': [sym('t', file='a.test.ts')]})
    arm_a = open(f'{d}/pub/dossier.md', 'rb').read()
    fake = Fake(fake_result(good_json()))
    p0 = run_p0b(d, trees, fake)
    assert p0['v3']['explorer_state'] == 'NO-TARGETS' and fake.n == 0 and open(f'{d}/pub/dossier.md', 'rb').read() == arm_a
    # a stale brief in pub/dossier.md is rebuilt from the pristine copy
    open(f'{d}/pub/dossier.md', 'a').write('\n\n' + P3.BRIEF_HEAD + '\nold\n')
    run_p0b(d, trees, fake)
    assert open(f'{d}/pub/dossier.md', 'rb').read() == arm_a


def test_quota_stops_pr_and_caches_nothing():
    tmp = tempfile.mkdtemp(prefix='l3v3q-')
    d, trees = make_pr(tmp)
    arm_a = open(f'{d}/pub/dossier.md', 'rb').read()
    fake = Fake(fake_result('', is_error=True, infra_fail=True, quota=True, calls=[], usage={'usd': 0, 'turns': 0, 'secs': 1}))
    try:
        run_p0b(d, trees, fake)
        raise AssertionError('quota must stop the PR')
    except RuntimeError as e:
        assert 'quota' in str(e)
    finally:
        L.R.QUOTA_STOP.clear()
    assert fake.n == 1 and not os.path.exists(f'{d}/explorer/EXPLORER.json') and not os.path.exists(f'{d}/explorer/brief.json')
    assert open(f'{d}/pub/dossier.md', 'rb').read() == arm_a and len(os.listdir(f'{d}/explorer')) == 1   # the .failed spend file


def test_cache_input_change_and_brief_sha_check():
    tmp = tempfile.mkdtemp(prefix='l3v3c-')
    d, trees = make_pr(tmp)
    fake = Fake(fake_result(good_json()))
    run_p0b(d, trees, fake)
    dos = json.load(open(f'{d}/dossier/1.json'))
    dos['changed_symbols'].append(sym('another', readers=['a', 'b', 'c']))
    json.dump(dos, open(f'{d}/dossier/1.json', 'w'))
    try:
        run_p0b(d, trees, fake)
        raise AssertionError('another input must stop')
    except SystemExit as e:
        assert 'another input' in str(e)
    json.dump(DOSSIER, open(f'{d}/dossier/1.json', 'w'))
    p0 = json.load(open(f'{d}/p0.json'))
    p0['v3']['brief_sha'] = 'deadbeef0000'
    try:
        run_p0b(d, trees, fake, p0)
        raise AssertionError('brief_sha change must stop')
    except SystemExit as e:
        assert 'brief_sha' in str(e)
    assert fake.n == 1
    try:   # no --go and no cache: NeedGo (no call)
        V3.stage_p0b('1', make_pr(tempfile.mkdtemp(prefix='l3v3g-'))[0], {'pr': '1'}, trees)
        raise AssertionError('NeedGo')
    except L.NeedGo:
        pass


def test_arm_flag_and_stage_p0_wrapper():
    tmp = tempfile.mkdtemp(prefix='l3v3arm-')
    d, trees = make_pr(tmp)
    arm_a = open(f'{d}/pub/dossier.md', 'rb').read()
    p0_bytes = open(f'{d}/p0.json', 'rb').read()
    fake = Fake(fake_result(good_json()))
    old = V3._orig['stage_p0'], V3.run_agent_tools, V3.trees_of
    V3._orig['stage_p0'] = lambda pr, dd: L.jload(f'{dd}/p0.json')
    V3.run_agent_tools, V3.trees_of = fake, (lambda pr: trees)
    L.GO['on'] = True
    try:
        V3.configure(explorer=False)
        res = L.stage_p0('1', d)
        assert 'v3' not in res and fake.n == 0 and open(f'{d}/pub/dossier.md', 'rb').read() == arm_a
        assert open(f'{d}/p0.json', 'rb').read() == p0_bytes and not os.path.exists(f'{d}/explorer'), 'arm off: no file changes'
        V3.configure(explorer=True, roots=[tmp + '/other'])
        assert 'v3' not in L.stage_p0('1', d) and fake.n == 0, 'P0b only in the arm-B run dir'
        V3.configure(explorer=True, roots=[os.path.dirname(d)])
        assert L.stage_p0('1', d)['v3']['explorer_state'] == 'OK' and fake.n == 1
    finally:
        V3._orig['stage_p0'], V3.run_agent_tools, V3.trees_of = old
        L.GO['on'] = False
        V3.configure()


def test_shared_p0_copy():
    tmp = tempfile.mkdtemp(prefix='l3v3sh-')
    a, trees = make_pr(tmp)
    os.makedirs(f'{a}/s0')
    open(f'{a}/s0/x.log', 'w').write('s0')
    json.dump({'ok': 1}, open(f'{a}/s0.json', 'w'))
    b = os.path.dirname(os.path.dirname(a)) + '/out-l3-y/1'
    V3.share_p0(a, b)
    run_p0b(b, trees, Fake(fake_result(good_json())))
    fa = {os.path.relpath(p, a): sha_f(p) for p in __import__('glob').glob(f'{a}/pub/**', recursive=True) if os.path.isfile(p)}
    fb = {os.path.relpath(p, b): sha_f(p) for p in __import__('glob').glob(f'{b}/pub/**', recursive=True) if os.path.isfile(p)}
    assert set(fa) == set(fb) and [k for k in fa if fa[k] != fb[k]] == ['pub/dossier.md']
    A_md, B_md = open(f'{a}/pub/dossier.md').read(), open(f'{b}/pub/dossier.md').read()
    assert V3.strip_brief(B_md) == A_md and P3.BRIEF_HEAD in B_md
    assert open(f'{b}/s0/x.log').read() == 's0' and json.load(open(f'{b}/s0.json')) == {'ok': 1}


# ---------------- cost accounting ----------------
def test_cost_accounting_and_start_gate():
    tmp = tempfile.mkdtemp(prefix='l3v3cost-')
    d, trees = make_pr(tmp)
    infra = fake_result('', is_error=True, infra_fail=True, calls=[], usage={'usd': 0.05, 'turns': 1, 'secs': 1})
    fake = Fake(infra, fake_result(good_json(), usage={'usd': 1.1, 'turns': 25, 'secs': 400}))
    run_p0b(d, trees, fake)
    assert fake.n == 2 and len([f for f in os.listdir(f'{d}/explorer') if '.failed' in f]) == 1
    assert round(V3.explorer_spent(d), 2) == 1.15, 'usd_explorer counts all explorer files, also .failed'
    assert L.agent_spent(d) == 0, 'agent_spent (CAP_PR) does not see the explorer'
    os.makedirs(f'{d}/agents')
    json.dump({'usage': {'usd': 2.0}}, open(f'{d}/agents/GEN.json', 'w'))
    old = (L.out_dir, L.total_spent, L.GO['on'], L.TOTAL_CAP, L.safe_review, L.quota_gate)
    root = os.path.dirname(os.path.dirname(d)) + '/'
    L.out_dir = lambda t: root + f'out-l3-{t}/'
    L.total_spent = lambda: round(sum(L.agent_spent(x.rstrip('/'), True) for x in __import__('glob').glob(root + 'out-l3-*/*/')), 2)
    started = []
    L.safe_review = lambda pr, tag, fs: started.append(pr)
    L.quota_gate = lambda: True
    try:
        V3.configure(explorer=True, roots=[root + 'out-l3-x'])
        assert V3.explorer_total('x') == 1.15 and V3.total_v3('x') == 3.15
        assert round(V3.start_need(0, 'x'), 6) == 15.6 and round(V3.start_need(2, 'x'), 6) == round(3 * 15.6, 6)
        L.GO['on'] = True
        L.TOTAL_CAP = 3.15 + 15.6 - 0.01   # one PR does not fit only because of the explorer reservation
        V3.run_many(['1'], 'x', None, 1)
        assert started == [], 'start gate counts the explorer'
        L.TOTAL_CAP = 3.15 + 15.6 + 0.01
        V3.run_many(['1'], 'x', None, 1)
        assert started == ['1']
        V3.configure(explorer=False)
        assert round(V3.start_need(0, 'x'), 6) == 14.0, 'arm off: the l3 gate'
    finally:
        L.out_dir, L.total_spent, L.GO['on'], L.TOTAL_CAP, L.safe_review, L.quota_gate = old
        V3.configure()


def test_explorer_record_fields():
    tmp = tempfile.mkdtemp(prefix='l3v3rec-')
    d, trees = make_pr(tmp)
    run_p0b(d, trees, Fake(fake_result(good_json())))
    r = json.load(open(f'{d}/explorer/EXPLORER.json'))
    assert r['tools'] == ['Read', 'Grep', 'Glob'] and r['stage'] == 'P0b' and r['budget'] == 1.6 and r['in_sha']
    assert r['void']['real'] is False and r['model'] == 'claude-opus-5-5'
    b = json.load(open(f'{d}/explorer/brief.json'))
    assert b['state'] == 'OK' and b['in_sha'] == r['in_sha'] and b['brief_sha'] == V3.brief_sha(b['section'])
    assert b['n_quote_ok'] <= b['n_checked'] and set(b['dropped']) <= {'quote', 'difference', 'diff', 'list cap', 'no at',
                                                                      'path ee', 'path guidance', 'path pr test', 'format'}


def test_read_scan_and_leak_guard():
    calls = lambda *xs: [{'name': n, 'input': i} for n, i in xs]
    assert V3.read_scan(calls(('Read', {'file_path': '/repo/packages/a/src/x.ts'}), ('Grep', {'pattern': 'x', 'path': '/base/AGENTS.md'}),
                              ('Read', {'file_path': '/pr/dossier.md'}))) == [], '/base guidance is the dossier rule; /pr is fine'
    assert V3.read_scan(calls(('Grep', {'pattern': 'x', 'glob': '!**/*.ee.*'}))) == [], 'an exclusion glob is not a read'
    for c in (('Read', {'file_path': '/repo/packages/cli/AGENTS.md'}), ('Read', {'file_path': 'CLAUDE.md'}),
              ('Read', {'file_path': '/repo/cubic.yaml'}), ('Read', {'file_path': '/repo/.github/copilot-instructions.md'}),
              ('Glob', {'pattern': '*', 'path': '/repo/.agents'}), ('Read', {'file_path': '/repo/.cursor/rules/a.mdc'}),
              ('Read', {'file_path': '/base/packages/a/b.ee.ts'}), ('Grep', {'pattern': 'x', 'glob': '*.ee.*'})):
        assert V3.read_scan(calls(c)), c
    src = open(HERE + 'l3_dossier.py').read()
    for g in V3.GUIDE_NAMES + V3.GUIDE_ROOT + V3.GUIDE_DIRS:
        assert f"'{g}" in src, f'{g}: not in the dossier guidance list'
    tmp = tempfile.mkdtemp(prefix='l3v3git-')
    old = V3.trees_of
    V3.trees_of = lambda pr: {'repo': f'{tmp}/{pr}/repo', 'base': f'{tmp}/{pr}/base'}
    try:
        for pr in ('a', 'b'):
            os.makedirs(f'{tmp}/{pr}/repo'); os.makedirs(f'{tmp}/{pr}/base')
        os.makedirs(f'{tmp}/b/base/.git')
        assert V3.git_leak(['a', 'b']) == ['b']
    finally:
        V3.trees_of = old


# ---------------- turn cap ----------------
def test_turn_cap_enforced():
    """The explorer turn cap reaches the CLI: explorer_call passes max_turns = 40 to run_agent, and sandbox.run_agent puts
    it into '--max-turns'. The CLI counts model rounds; rounds_of counts them from a transcript. A stop at the cap with no
    JSON is state TURNS."""
    tmp = tempfile.mkdtemp(prefix='l3v3turn-')
    d, trees = make_pr(tmp)
    fake = Fake(fake_result(good_json()))
    run_p0b(d, trees, fake)
    assert fake.n == 1 and fake.kw[0]['max_turns'] == V3.EXPLORER_TURNS == 40, fake.kw
    assert fake.kw[0]['timeout'] == 900 and fake.kw[0]['budget'] == 1.6 and fake.kw[0]['tools'] == V3.EXPLORER_TOOLS
    assert V3.EXPLORER_STOP_TURN == 30 and 'Max 40 turns in total. After 30 turns' in \
        P3.explorer_prompt('x', V3.MAX_ADDED, V3.EXPLORER_TURNS, V3.EXPLORER_STOP_TURN)
    src = open(HERE + 'sandbox.py').read()
    assert "'--max-turns', str(max_turns)" in src, 'run_agent passes the cap to the CLI'
    tp = f'{tmp}/t.jsonl'
    ev = [{'type': 'system'}, {'type': 'assistant', 'message': {'id': 'm1', 'content': [{'type': 'tool_use'}]}},
          {'type': 'assistant', 'message': {'id': 'm1', 'content': [{'type': 'tool_use'}]}}, {'type': 'user'},
          {'type': 'assistant', 'message': {'id': 'm2', 'content': [{'type': 'text'}]}}, {'type': 'result', 'num_turns': 4}]
    open(tp, 'w').write('\n'.join(json.dumps(e) for e in ev) + '\nnot json\n')
    assert V3.rounds_of(tp) == 2, 'two parallel tool calls in one message = one round'
    assert V3.rounds_of(f'{tmp}/missing.jsonl') is None
    assert V3.state_of({'subtype': 'error_max_turns'}, None) == 'TURNS'
    assert V3.state_of({'subtype': 'error_max_budget_usd'}, None) == 'BUDGET'


# ---------------- prompt ----------------
def test_prompt_format():
    ts = V3.select_targets(DOSSIER, DIFF)
    p = P3.explorer_prompt(V3.targets_text(ts), V3.MAX_ADDED, V3.EXPLORER_TURNS, V3.EXPLORER_STOP_TURN)
    assert p.startswith('TARGETS\nT1 `legacyCount` (function, exported, removed) at /base/packages/a/src/svc.ts:4 (removed); ')
    assert '\nT2 `loadItems` (function, exported) at /repo/packages/a/src/svc.ts:1; reader files outside the diff (start ' \
           'points): packages/b/src/caller.ts\n' in p
    assert 'Max 40 turns in total. After 30 turns' in p and 'max 2 targets of your own' in p
    tmpl = p[p.index('{"targets": [{'):]
    assert '{{' not in p and '{targets}' not in p and tmpl.endswith('"reason": ""}]}')
    for q in ('Q1 CALLERS', 'Q2 CALLEES', 'Q3 CONTRACT', 'Q4 TESTS', 'Q5 SAME NAME', 'Q6 OTHER SIDE', 'DIFFERENCES'):
        assert q in p
    assert 'node_modules only for Q2' in P3.EXPLORER_PROMPT and 'Do not read *.ee.* files' in P3.EXPLORER_SYS
    assert 'Read, Grep, Glob only' in P3.EXPLORER_SYS and 'AGENTS.md, CLAUDE.md, cubic.yaml' in P3.EXPLORER_SYS


def set_titles():
    """PR titles of set 1 and set 2, read at test time from the set files and the stored dossiers (no copy in a source)."""
    titles = []
    for setf, root in (('newset-run/newset-set.json', 'newset-run/out-l3-newset/'),
                       ('newset2-run-v1/newset-set.json', 'newset2-run-v1/out-l3-newset/')):
        s = json.load(open(HERE + setf))
        for pr in s['bugs']:
            dj = L.jload(f'{HERE}{root}{pr}/dossier/{pr}.json') or {}
            titles.append(dj.get('title') or '')
    return [t for t in titles if t]


TOKEN = re.compile(r'\b(?:[a-z]+[A-Z]\w*|[A-Z][a-z0-9]+[A-Z]\w*|[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+)\b')
HARNESS_FILES = {'pr.md', 'dossier.md', 'diff.patch', 'AGENTS.md', 'CLAUDE.md', 'cubic.yaml', 'index.tsv'}


def test_overfit_token_lint():
    text = P3.all_texts()
    titles = set_titles()
    assert len(titles) >= 60, len(titles)
    assert not re.search(r'\d{4,}', text), 'no digit run of 4 or more'
    fnames = set(re.findall(r'[\w.-]+\.(?:ts|tsx|js|vue|json|mdx?|ya?ml|py|tsv|patch)\b', text))
    assert fnames <= HARNESS_FILES, f'file names in the prompt: {fnames - HARNESS_FILES}'
    toks = {t.lower() for ti in titles for t in TOKEN.findall(ti) if len(t) >= 6}
    assert len(toks) >= 5, 'title tokens found (the lint reads real titles)'
    low = text.lower()
    hit = sorted(t for t in toks if re.search(r'(?<![\w-])' + re.escape(t) + r'(?![\w-])', low))
    assert not hit, f'prompt has distinctive set-1/set-2 title tokens: {hit}'
    import tests_l3v1 as T1   # the l3.1 list of seen-fix phrases
    assert not [p for p in T1.SEEN_PHRASES if p.lower() in low], [p for p in T1.SEEN_PHRASES if p.lower() in low]


if __name__ == '__main__':
    n = 0
    for k, v in sorted(globals().items()):
        if k.startswith('test_') and callable(v):
            v()
            n += 1
            print('ok', k, flush=True)
    print(f'{n} tests passed')
