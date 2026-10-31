#!/usr/bin/env python3
"""l3 step 2: PR dossier (code only, no model calls). L3-PLAN-DRAFT.md revision 2, L3-IMPROVE-practitioner.md 2.2 / 4.2.

Input per PR: the PR's own diff (pub/diff.patch from the step-5 S0 output), pr.md, /repo tree (merged PR) and /base tree.
Output: <out>/<pr>.json and <out>/<pr>.md.

Rules:
- Guidance files (AGENTS.md, CLAUDE.md, .agents/**, cubic.yaml) come ONLY from the /base tree (leakage rule K5).
- No fix information is read here. The coverage check is in l3_dossier_check.py and never feeds back.
- Every list has a cap. When a cap cuts a list, the dossier says so in 'caps_hit'.

Usage: l3_dossier.py <pr> [--repo DIR --base DIR --diff FILE --prmd FILE] [--out DIR]
       l3_dossier.py --all   (33 step-5 PRs + mutants that have trees)
"""
import argparse, json, os, re, subprocess, sys, time
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
MX = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/ci-work/mx/'
OUT = HERE + 'l3-dossier/'
PUB_DIRS = [HERE + 'out-step5-l2a/', HERE + 'out-detect-l2a-mutants/']
MUTANTS = ['m33568h4', 'm33696h55']

CAP = {'files': 80, 'symbols': 40, 'search_terms': 60, 'readers_per_symbol': 8, 'reader_files_max': 150,
       'deleted': 60, 'tests': 12, 'test_names': 15, 'nearest': 30, 'guidance': 20, 'packaging': 20, 'untested': 25,
       'surface_evidence': 4}
NOREVIEW = re.compile(r'(^docs/|pnpm-lock\.yaml|package-lock\.json|yarn\.lock|__snapshots__/|\.snap$|CHANGELOG\.md$|'
                      r'\.(png|jpg|jpeg|gif|svg|ico|woff2?|ttf|pdf|zip)$)')
TESTFILE = re.compile(r'(\.test\.|\.spec\.|__tests__/|/test/|/tests/|__fixtures__/|\.fixtures?\.|test-utils|/mocks?/|__mocks__/)')
CODEFILE = re.compile(r'\.(ts|tsx|js|mjs|cjs|vue)$')
RG_GLOBS = ['-g', '*.{ts,tsx,js,mjs,cjs,vue}', '-g', '!**/node_modules/**', '-g', '!**/dist/**', '-g', '!**/*.d.ts',
            '-g', '!**/__snapshots__/**']

# ---------- surface router (general classes; path rules + content rules on changed lines) ----------
# risk order from L3-IMPROVE-practitioner 4.2, then the remaining surfaces
SURFACES = [
    ('scope', r'^packages/@n8n/permissions/|/roles?/|role\.(service|entity)|/license/|license\.ts$|\.scopes?\.ts$',
     r'@(Project|Global)Scope\(|hasScope\(|hasGlobalScope|\bscopes?\b\s*[:=]|isLicensed\(|isFeatureEnabled|LICENSE_FEATURES|'
     r'@Licensed\(|checkAccess|userHasScopes|ownership|sharedWorkflow|SharedCredentials|@RequireScope'),
    ('migration', r'/migrations/|^packages/@n8n/db/|/entities/|\.entity\.ts$|/repositories/|\.repository\.ts$|/databases?/',
     r'MigrationContext|queryRunner|\b(addColumn|dropColumn|createTable|createIndex)\b|@(Entity|Column|ManyToOne|OneToMany|Index)\(|'
     r'\.createQueryBuilder\(|\bgetRepository\('),
    ('node-version', r'^packages/nodes-base/nodes/|^packages/@n8n/nodes-langchain/nodes/|\.node\.ts$|/credentials/.*\.credentials\.ts$',
     r'\btypeVersion\b|\bdefaultVersion\b|\bversion\s*:\s*\[?\s*\d|displayOptions|@version|nodeVersion|INodeTypeDescription|'
     r'NodeVersionedType|VersionedNodeType'),
    ('dto', r'^packages/@n8n/api-types/|\.dto\.ts$|/dto/|push-message|/push/|/pubsub/|settings\.ts$|/schemas?/',
     r'\bz\.(object|string|number|boolean|enum|array|union|literal|optional)\b|Z\.class|extends Z\.|\bPushMessage\b|'
     r'PushPayload|FrontendSettings|\bDto\b'),
    ('backend-api', r'^packages/cli/src/.*(controller|\.controller\.ts)|/controllers?/|^packages/cli/src/public-api/|/routes?/',
     r'@(Get|Post|Put|Patch|Delete|RestController|Body|Query|Param)\(|\breq\.(body|query|params)\b|res\.(json|status|send)\('),
    ('run-mode', r'/scaling/|/pubsub/|multi-main|/worker|webhook-server|/binary-data/|/task-runners?/',
     r'\bisLeader\b|instanceType|@OnLeader(Takeover|Stepdown)|@OnPubSubEvent|publishCommand\(|\bworker\b|isMultiMain|'
     r'BinaryDataService|binaryDataMode|\bqueue\b|Bull\b|jobId|executionsMode'),
    ('expression', r'^packages/@n8n/expression-runtime/|^packages/@n8n/tournament/|^packages/@n8n/task-runner|'
     r'^packages/workflow/src/(expression|Expression|extensions/)|/sandbox|/code/|^packages/nodes-base/nodes/Code/',
     r'\bExpression\b|evaluateExpression|resolveParameter|\$evaluate|\bsandbox\b|vm2|isolated-vm|\bTournament\b|'
     r'extendTransform|\$json|\$node\[|getParameterValue|resolveSimpleParameterValue'),
    ('fe-state', r'^packages/frontend/.*\.vue$|^packages/frontend/.*/stores?/|^packages/frontend/.*/composables/|\.store\.ts$',
     r'defineStore\(|\bref\(|\bcomputed\(|\bwatch\(|storeToRefs|onMounted|onBeforeUnmount|\.value\b|useRoute\('),
    ('frontend', r'^packages/frontend/', None),
    ('execution-engine', r'^packages/core/src/execution-engine/|^packages/workflow/src/|/executions?/|WorkflowExecute|'
     r'workflow-runner|active-workflow', r'\brunData\b|pairedItem|executionStatus|\bWorkflowExecute\b|executeNode|NodeOperationError'),
    ('packaging', r'(^|/)package\.json$|^docker/|Dockerfile|\.npmrc$|pnpm-workspace\.yaml$|turbo\.json$|tsconfig.*\.json$',
     None),   # content signal comes from the packaging check (section 8), added below
    ('config', r'^packages/@n8n/config/|/config/|\.env', r'@Env\(|process\.env\.|@Config\b|N8N_[A-Z_]+'),
]
RULE_HINTS = {  # surface -> words that match a guidance file name/head in /base
    'scope': ['auth', 'access', 'permission', 'scope', 'licen', 'security', 'role'],
    'migration': ['migration', 'database', 'db-', 'data-safety', 'entity', 'sql'],
    'node-version': ['node', 'version', 'community'],
    'dto': ['api', 'dto', 'contract', 'schema'],
    'backend-api': ['api', 'controller', 'backend', 'cli', 'rest'],
    'run-mode': ['scaling', 'worker', 'queue', 'multi-main', 'pubsub'],
    'expression': ['sandbox', 'expression', 'code', 'runner'],
    'fe-state': ['vue', 'frontend', 'store', 'component', 'editor'],
    'frontend': ['vue', 'frontend', 'design-system', 'editor'],
    'execution-engine': ['execution', 'engine', 'workflow'],
    'packaging': ['package', 'docker', 'dependenc', 'build'],
    'config': ['config', 'env'],
}

SKILL_HINTS = {'scope': ['auth', 'permission', 'scope', 'licen', 'security'], 'migration': ['migration', 'database'],
               'node-version': ['node-version', 'versioning'], 'dto': ['api-types', 'dto'], 'run-mode': ['scaling', 'multi-main'],
               'expression': ['sandbox', 'expression'], 'fe-state': ['vue', 'frontend', 'pinia'], 'frontend': ['vue', 'frontend']}
DECL = [  # (kind, regex) on one line; group 'n' = name
    ('function', r'^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(?P<n>[A-Za-z_$][\w$]*)'),
    ('class', r'^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+(?P<n>[A-Za-z_$][\w$]*)'),
    ('type', r'^\s*(?:export\s+)?(?:declare\s+)?type\s+(?P<n>[A-Za-z_$][\w$]*)\b[^=]*='),
    ('interface', r'^\s*(?:export\s+)?(?:declare\s+)?interface\s+(?P<n>[A-Za-z_$][\w$]*)'),
    ('enum', r'^\s*(?:export\s+)?(?:const\s+)?enum\s+(?P<n>[A-Za-z_$][\w$]*)'),
    ('const', r'^\s*(?:export\s+)?(?:const|let|var)\s+(?P<n>[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*'),
    ('method', r'^\s*(?:(?:public|private|protected|static|readonly|override|async|get|set)\s+)*(?P<n>[A-Za-z_$][\w$]*)\s*'
               r'(?:<[^>()]*>)?\s*\([^;]*\)\s*(?::\s*[^=;{]+)?\{\s*$'),
    ('method', r'^\s*(?:(?:public|private|protected|static|readonly|override)\s+)*(?:async\s+)?(?P<n>[A-Za-z_$][\w$]*)\s*'
               r'(?::\s*[^=]+)?=\s*(?:async\s*)?\([^)]*\)?\s*(?::\s*[^=]+)?=>'),
    ('method', r'^(?:\t|  |    )(?![ \t])(?:(?:public|private|protected|static|readonly|override|async)\s+)*(?P<n>[A-Za-z_$][\w$]*)'
               r'\s*(?:<[^>()]*>)?\(\s*(?:[\w$]+\??\s*:[^)]*)?$'),
]
DECL = [(k, re.compile(r)) for k, r in DECL]
KEYWORDS = set('if for while switch return function new await async typeof catch then constructor super this else do try '
               'import export from default case break continue throw delete void in of instanceof yield get set static '
               'describe it test expect beforeEach afterEach beforeAll afterAll'.split())
COMMON = set('name type id value data options key items item result error params config node nodes value values index '
             'string number boolean object array label title description default required props state context input output '
             'execute run init start stop get set update create delete list find filter map test main parameters body '
             'query path url method status message text response request headers mode version settings user'.split())
FIELD_FILE = re.compile(r'(api-types|/dto/|\.dto\.ts$|/types?/|\.types?\.ts$|interfaces?\.ts$|/schemas?/|\.schema\.ts$|'
                        r'\.entity\.ts$|/entities/|push|pubsub|settings)')
FIELD = re.compile(r'^\s*(?:readonly\s+)?[\'"]?(?P<n>[A-Za-z_$][\w$]*)[\'"]?\s*(?P<opt>\?)?\s*:\s*(?P<t>[^,;]+)')
EVENT = [re.compile(r) for r in (
    r'\b(?:emit|on|once|off|addListener|subscribe|broadcast|sendToUsers|send|publish)\(\s*[\'"](?P<n>[\w:.\-]{3,})[\'"]',
    r'@OnPubSubEvent\(\s*[\'"](?P<n>[\w:.\-]+)[\'"]', r'\bcommand\s*:\s*[\'"](?P<n>[\w:.\-]{3,})[\'"]',
    r'\beventName\s*:\s*[\'"](?P<n>[\w:.\-]{3,})[\'"]')]
PUSH_TYPE = re.compile(r'\btype\s*:\s*[\'"](?P<n>[a-z][\w:.\-]{3,})[\'"]')
PUSH_FILE = re.compile(r'push|pubsub|event|message|relay|telemetry', re.I)
NODE_PROP_TYPES = set('string number boolean options multiOptions collection fixedCollection json color dateTime hidden notice '
                      'resourceLocator resourceMapper credentialsSelect filter assignmentCollection curlImport workflowSelector '
                      'button icon callout credentials list id url object array main'.split())
DEV_OK = re.compile(r'(\.config(\.\w+)?\.[mc]?[jt]s$|(^|/)scripts?/|^packages/testing/|(^|/)(eslint|vite|vitest|jest|playwright)[\w.-]*\.[mc]?[jt]s$)')
NODE_FILE = re.compile(r'\.node\.ts$|/nodes/.*(Description|description|properties|fields?|\.options)\w*\.ts$|/nodes/.*/v\d+/')
NODE_PARAM = re.compile(r'^\s*name\s*:\s*[\'"](?P<n>[A-Za-z_$][\w$]{2,})[\'"]')
ROUTE = re.compile(r'@(Get|Post|Put|Patch|Delete)\(\s*[\'"`]([^\'"`]+)[\'"`]')
RISK = [('guard', r'^\s*(if|else if)\b|\?\s|&&|\|\|'), ('optional', r'\?\.|\?\?'), ('await', r'\bawait\b'),
        ('catch', r'\bcatch\b|\.catch\('), ('finally', r'\bfinally\b'), ('throw', r'\bthrow\b'), ('return', r'\breturn\b'),
        ('default', r'=\s*[^=>]|\bdefault\s*:|\?\?=|\|\|='), ('decorator', r'^\s*@\w+'), ('filter', r'\.(filter|some|every|find)\('),
        ('access', r'scope|permission|licen|isOwner|role|auth|sharing|canAccess'), ('transaction', r'transaction|\block\b|commit')]
RISK = [(k, re.compile(r, re.I if k == 'access' else 0)) for k, r in RISK]
TRIVIAL = re.compile(r'^\s*([{}()\[\];,]*|//.*|/?\*.*|\*/|import\s.*|export\s*\{[^}]*\}\s*(from.*)?;?|\}\s*from\s.*)\s*$')
IMPORT = re.compile(r'''(?:^\s*import\s+(?P<ty>type\s+)?(?:[^'"]*?\sfrom\s+)?|^\s*export\s+(?:type\s+)?[^'"]*?\sfrom\s+|'''
                    r'''\brequire\(\s*|\bimport\(\s*)['"](?P<m>[^'"]+)['"]''', re.M)
try:
    BUILTINS = set(subprocess.run(['node', '-e', "console.log(require('module').builtinModules.join(' '))"], capture_output=True,
                                  text=True, timeout=10).stdout.split())
except Exception:
    BUILTINS = set()
BUILTINS |= set('fs path os url util crypto http https stream events child_process zlib assert buffer net tls dns '
                'querystring readline timers worker_threads perf_hooks process vm module async_hooks string_decoder'.split())


def rg(args, cwd, timeout=60):
    r = subprocess.run(['rg', '--no-require-git', *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return r.stdout


def read(p, limit=3_000_000):
    try:
        if os.path.getsize(p) > limit:
            return None
        return open(p, encoding='utf-8', errors='replace').read()
    except OSError:
        return None


# ---------- diff ----------
def parse_diff(text):
    """-> list of {file, old, status, hunks:[{head, ctx, plus:[(newline, text)], minus:[(oldline, text)]}]}"""
    files, cur, h = [], None, None
    on = nn = 0
    for line in text.splitlines():
        if line.startswith('diff --git '):
            m = re.match(r'diff --git a/(.*) b/(.*)$', line)
            cur = {'file': m.group(2), 'old': m.group(1), 'status': 'M', 'hunks': [], 'binary': False}
            files.append(cur)
            h = None
            continue
        if cur is None:
            continue
        if h is None or not line[:1] in ' +-\\' or line.startswith('@@'):
            if line.startswith('new file mode'):
                cur['status'] = 'A'
            elif line.startswith('deleted file mode'):
                cur['status'] = 'D'
            elif line.startswith('Binary files'):
                cur['binary'] = True
            elif line.startswith('@@'):
                m = re.match(r'@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@ ?(.*)', line)
                on, nn = int(m.group(1)), int(m.group(2))
                h = {'head': line[:120], 'ctx': m.group(3), 'plus': [], 'minus': []}
                cur['hunks'].append(h)
            continue
        if line.startswith('+'):
            h['plus'].append((nn, line[1:])); nn += 1
        elif line.startswith('-'):
            h['minus'].append((on, line[1:])); on += 1
        elif line.startswith(' '):
            on += 1; nn += 1
    return files


def pkg_dir(tree, f, cache):
    d = os.path.dirname(f)
    while d:
        if d in cache:
            return cache[d]
        if os.path.exists(f'{tree}/{d}/package.json'):
            cache[d] = d
            return d
        d = os.path.dirname(d)
    return ''


def enclosing(lines, idx):
    """name and kind of the nearest declaration at or above 0-based line idx (indent-aware, max 400 lines up)"""
    ind = None
    for i in range(idx, max(-1, idx - 400), -1):
        s = lines[i]
        if not s.strip():
            continue
        cur = len(s) - len(s.lstrip())
        for k, rx in DECL:
            m = rx.match(s)
            if m and m.group('n') not in KEYWORDS:
                if k == 'const' and cur > 0:
                    break   # local variable, not a symbol with readers; look further up
                if ind is None or cur <= ind or i == idx:
                    return m.group('n'), k, i + 1
        if ind is None or cur < ind:
            ind = cur
    return None, None, None


def exported(line):
    return bool(re.match(r'^\s*export\b', line))


# ---------- main builder ----------
def build(pr, repo, base, diff_path, prmd_path):
    t0 = time.time()
    caps, errors = [], []
    title = ''
    pm = read(prmd_path) if prmd_path else None
    if pm:
        title = pm.splitlines()[0].lstrip('# ').strip()[:200]
    files = parse_diff(read(diff_path) or '')
    allnames = [f['file'] for f in files]
    review = [f for f in files if not NOREVIEW.search(f['file']) and not f['binary']]
    changed_set = set(allnames) | {f['old'] for f in files}
    pcache = {}
    srcs = [f for f in review if CODEFILE.search(f['file']) and not TESTFILE.search(f['file'])]
    tests = [f for f in review if CODEFILE.search(f['file']) and TESTFILE.search(f['file'])]

    # 1. surface router
    surf = []
    for name, prx, crx in SURFACES:
        ev = []
        for f in review:
            if re.search(prx, f['file']):
                ev.append(f"path {f['file']}")
            elif crx and not TESTFILE.search(f['file']):
                for h in f['hunks']:
                    hit = next((t for _, t in h['plus'] + h['minus'] if re.search(crx, t)), None)
                    if hit:
                        ev.append(f"code {f['file']}: {hit.strip()[:90]}")
                        break
        if ev:
            src_ev = [e for e in ev if not TESTFILE.search(e)]
            surf.append({'surface': name, 'n_files': len(ev), 'source_files': len(src_ev),
                         'evidence': (src_ev or ev)[:CAP['surface_evidence']]})
    # sources only in tests -> weak signal; keep but mark
    for s in surf:
        s['strength'] = 'strong' if s['source_files'] else 'tests-only'

    # 2. changed symbols
    syms = {}   # name -> {kind, file, line, how, exported}

    def add_sym(n, kind, f, line, how, exp=False):
        if not n or n in KEYWORDS or len(n) < 3:
            return
        s = syms.setdefault(n, {'name': n, 'kind': kind, 'file': f, 'line': line, 'how': set(), 'exported': exp})
        s['how'].add(how)
        s['exported'] = s['exported'] or exp

    routes, events = set(), set()
    for f in srcs:
        fn = f['file']
        new_lines = (read(f'{repo}/{fn}') or '').splitlines() if f['status'] != 'D' else []
        old_lines = (read(f'{base}/{f["old"]}') or '').splitlines() if f['status'] != 'A' else []
        is_field_file = bool(FIELD_FILE.search(fn))
        is_node_file = bool(NODE_FILE.search(fn))
        for h in f['hunks']:
            plus_txt = {t.strip() for _, t in h['plus']}
            minus_txt = {t.strip() for _, t in h['minus']}
            for side, rows, lines in (('added', h['plus'], new_lines), ('deleted', h['minus'], old_lines)):
                other = minus_txt if side == 'added' else plus_txt
                for ln, t in rows:
                    for k, rx in DECL:
                        m = rx.match(t)
                        if m and m.group('n') not in KEYWORDS:
                            if k != 'const' or not t[:1].isspace():
                                add_sym(m.group('n'), k, fn, ln, f'declared on {side} line', exported(t))
                            break
                    enc = enclosing(lines, ln - 1) if lines and 0 < ln <= len(lines) and t.strip() and not TRIVIAL.match(t) else (None,) * 3
                    if (is_field_file or enc[1] in ('interface', 'type')) and t.strip() not in other:
                        m = FIELD.match(t)
                        if m and not t.strip().startswith(('return', 'case', '//', '*')) and m.group('n') not in KEYWORDS:
                            add_sym(m.group('n'), 'field', fn, ln, f'field on {side} line')
                    for rx in EVENT:
                        for m in rx.finditer(t):
                            events.add(m.group('n'))
                            add_sym(m.group('n'), 'event', fn, ln, f'event on {side} line')
                    if PUSH_FILE.search(fn):
                        for m in PUSH_TYPE.finditer(t):
                            if m.group('n') not in NODE_PROP_TYPES:
                                events.add(m.group('n'))
                                add_sym(m.group('n'), 'event', fn, ln, f'event on {side} line')
                    for m in ROUTE.finditer(t):
                        routes.add(f'{m.group(1).upper()} {m.group(2)}')
                    n, k, dl = enc
                    if n:
                        add_sym(n, k, fn, dl, f'encloses {side} line', exported(lines[dl - 1]))
                    if is_node_file and t.strip() not in other:
                        for m in NODE_PARAM.finditer(t):
                            add_sym(m.group('n'), 'node-param', fn, ln, f'node parameter on {side} line')
    for f in review:   # i18n keys added/removed in locale files; readers = code that uses the key
        if not re.search(r'/locales?/[\w-]+\.json$', f['file']):
            continue
        for h in f['hunks']:
            pk = {m.group(1) for _, t in h['plus'] for m in [re.match(r'^\s*"([\w.\-]+)"\s*:', t)] if m}
            mk = {m.group(1) for _, t in h['minus'] for m in [re.match(r'^\s*"([\w.\-]+)"\s*:', t)] if m}
            for side, rows, other in (('added', h['plus'], mk), ('deleted', h['minus'], pk)):
                for ln, t in rows:
                    m = re.match(r'^\s*"([\w.\-]+)"\s*:', t)
                    if m and m.group(1) not in other:
                        add_sym(m.group(1), 'i18n-key', f['file'], ln, f'i18n key on {side} line')
                    elif m and side == 'added':
                        add_sym(m.group(1), 'i18n-key', f['file'], ln, 'i18n value changed')
    # deleted exported declarations that are not declared again anywhere in the diff
    all_plus = '\n'.join(t for f in review for h in f['hunks'] for _, t in h['plus'])
    for s in syms.values():
        dl = any(h.endswith('on deleted line') and not h.startswith('encloses') for h in s['how'])
        al = any(h.endswith('on added line') and not h.startswith('encloses') for h in s['how'])
        s['removed'] = dl and not al and not re.search(rf'(?<![\w$.\-]){re.escape(s["name"])}(?![\w$\-])', all_plus)
    # order: exported/removed/declared first, then fields/events, then enclosing
    for sy in syms.values():
        sy['component_internal'] = sy['file'].endswith('.vue') and sy['kind'] in ('const', 'function') and not sy['exported']
    def prio(s):
        return (s['component_internal'], not s['removed'], not s['exported'], s['kind'] in ('field', 'node-param', 'event', 'i18n-key'), not any(h.startswith('declared') for h in s['how']),
                s['file'], s['line'] or 0)
    sym_list = sorted(syms.values(), key=prio)
    if len(sym_list) > CAP['symbols']:
        caps.append(f"symbols: {len(sym_list)} -> {CAP['symbols']}")
        sym_list = sym_list[:CAP['symbols']]

    # 3. readers across all packages (one rg pass)
    terms = [s['name'] for s in sym_list if s['kind'] not in ('event', 'node-param') and not s['component_internal'] and s['name'] not in COMMON and len(s['name']) >= 4
             and re.fullmatch(r'[A-Za-z_$][\w$]*', s['name'])]
    ev_terms = [s['name'] for s in sym_list if s['kind'] in ('event', 'i18n-key')]
    terms = list(dict.fromkeys(terms))[:CAP['search_terms']]
    for sy in sym_list:   # owner class of a method: readers must also name the class (cuts same-name methods elsewhere)
        if sy['kind'] != 'method':
            continue
        for tr in (repo, base):
            ls = (read(f'{tr}/{sy["file"]}') or '').splitlines()
            if sy['line'] and sy['line'] <= len(ls) and sy['name'] in ls[sy['line'] - 1]:
                ind = len(ls[sy['line'] - 1]) - len(ls[sy['line'] - 1].lstrip())
                for i in range(sy['line'] - 2, -1, -1):
                    m = re.match(r'^(\s*)(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)', ls[i])
                    if m and len(m.group(1)) < ind:
                        sy['owner'] = m.group(2)
                        break
                break
        if sy.get('owner') and sy['owner'] not in terms:
            terms.append(sy['owner'])
    hits = defaultdict(lambda: defaultdict(int))   # term -> file -> count
    if terms:
        args = ['-o', '-w', '--no-heading', '-n', *RG_GLOBS]
        for t in terms:
            args += ['-e', re.escape(t)]
        out = rg(args + ['.'], repo, timeout=90)
        for l in out.splitlines():
            p = l.split(':')
            if len(p) >= 3:
                hits[p[-1]][p[0][2:] if p[0].startswith('./') else p[0]] += 1
    for t in ev_terms:
        out = rg(['-l', '-F', *RG_GLOBS, '-e', f"'{t}'", '-e', f'"{t}"', '.'], repo, timeout=60)
        for l in out.splitlines():
            hits[t][l[2:] if l.startswith('./') else l] += 1
    np_hits = {}
    for s in sym_list:   # node parameters: readers inside the node's own folder (getNodeParameter, fixtures, tests)
        if s['kind'] == 'node-param' and s['name'] not in COMMON:
            m = re.match(r'(.*?/nodes/[^/]+(?:/[^/]+)?)/', s['file'])
            ndir = m.group(1) if m else os.path.dirname(s['file'])
            ndir = re.sub(r'/(v\d+|actions|descriptions?|methods|test)$', '', ndir)
            out = rg(['-l', '-F', '-g', '!**/node_modules/**', '-e', f"'{s['name']}'", '-e', f'"{s["name"]}"', ndir], repo, timeout=30)
            np_hits[s['name']] = {l: 1 for l in out.splitlines()}
            s['reader_scope'] = ndir
    for s in sym_list:
        if s['kind'] == 'node-param':
            fs = np_hits.get(s['name'])
        else:
            fs = hits.get(s['name'], {}) if (s['name'] in terms or s['name'] in ev_terms) else None
        s['how'] = sorted(s['how'])
        if fs is None:
            s['readers'] = None
            s['reader_note'] = ('not searched (component-internal name in a .vue file)' if s['component_internal']
                                else 'not searched (common word or short name)')
            continue
        if s.get('owner') and s['name'] in terms:
            own_files = hits.get(s['owner'], {})
            fs = {f: c for f, c in fs.items() if f in own_files}
            s['reader_filter'] = f"file also names class {s['owner']}"
        outside = {f: c for f, c in fs.items() if f not in changed_set}
        s['n_files_all'] = len(fs)
        s['n_readers_outside_diff'] = len(outside)
        s['n_test_readers_outside_diff'] = sum(1 for f in outside if TESTFILE.search(f))
        s['any_test_mentions'] = any(TESTFILE.search(f) for f in fs)
        if len(outside) > CAP['reader_files_max']:
            s['readers'] = None
            s['reader_note'] = f'too common: {len(outside)} files outside the diff, not listed'
            caps.append(f"readers of {s['name']}: {len(outside)} files, not listed")
            continue
        pk = defaultdict(int)
        for f in outside:
            pk[pkg_dir(repo, f, pcache) or '(root)'] += 1
        s['reader_packages'] = dict(sorted(pk.items(), key=lambda x: -x[1]))
        own_pkg = pkg_dir(repo, s['file'], pcache)
        s['cross_package'] = sorted(p for p in pk if p != own_pkg)
        rs = sorted(outside, key=lambda f: (bool(TESTFILE.search(f)), pkg_dir(repo, f, pcache) == own_pkg, f))
        if len(rs) > CAP['readers_per_symbol']:
            caps.append(f"readers of {s['name']}: {len(rs)} -> {CAP['readers_per_symbol']}")
        s['readers'] = rs[:CAP['readers_per_symbol']]

    # 4. deleted lines
    deleted = []
    n_moved = 0
    for f in review:
        if not CODEFILE.search(f['file']) and not f['file'].endswith(('.json', '.yaml', '.yml', '.sql')):
            continue
        plus_all = {t.strip() for h in f['hunks'] for _, t in h['plus']}
        for h in f['hunks']:
            for ln, t in h['minus']:
                st = t.strip()
                if not st or TRIVIAL.match(t):
                    continue
                if st in plus_all:
                    n_moved += 1
                    continue
                tags = [k for k, rx in RISK if rx.search(t)]
                deleted.append({'at': f"{f['old']}:{ln}", 'file': f['old'], 'line': ln, 'text': st[:160], 'tags': tags,
                                'test_file': bool(TESTFILE.search(f['old'])), 'file_deleted': f['status'] == 'D'})
    deleted.sort(key=lambda d: (d['test_file'], d['file_deleted'], not d['tags'], -len(d['tags'])))
    n_deleted = len(deleted)
    if n_deleted > CAP['deleted']:
        caps.append(f"deleted lines: {n_deleted} -> {CAP['deleted']}")
        deleted = deleted[:CAP['deleted']]

    # 5. the PR's own tests
    src_names = {f['file'] for f in srcs}
    sym_names = [s['name'] for s in sym_list]
    own_tests, touched = [], set()
    for f in tests[:CAP['tests']]:
        txt = read(f'{repo}/{f["file"]}') or ''
        names = re.findall(r'''\b(?:describe|it|test)(?:\.each\([^)]*\))?\(\s*['"`]([^'"`]{3,120})['"`]''', txt)
        imps = []
        for m in IMPORT.finditer(txt):
            mod = m.group('m')
            tpd = pkg_dir(repo, f['file'], pcache)
            if mod.startswith('.'):
                p = os.path.normpath(os.path.join(os.path.dirname(f['file']), mod))
            elif mod.startswith('@/') and tpd:
                p = f'{tpd}/src/{mod[2:]}'
            else:
                p = None
            for c in src_names:
                if p and (os.path.splitext(c)[0] in (p, p + '/index') or c == p):
                    imps.append(c)
                elif not p and not mod.startswith('.') and pkg_dir(repo, c, pcache) == tpd and \
                        os.path.splitext(os.path.basename(c))[0] == os.path.splitext(os.path.basename(mod))[0] and '/' in mod:
                    imps.append(c)   # other path alias of the same package: match by file stem
        ms = [n for n in sym_names if len(n) >= 3 and re.search(rf'(?<![\w$]){re.escape(n)}(?![\w$])', txt)]
        touched.update(ms)
        added_names = [n for _, t in (x for h in f['hunks'] for x in h['plus'])
                       for n in re.findall(r'''\b(?:describe|it|test)\(\s*['"`]([^'"`]{3,120})['"`]''', t)]
        own_tests.append({'file': f['file'], 'status': f['status'], 'imports_changed_files': sorted(set(imps)),
                          'mentions_changed_symbols': ms[:20], 'n_test_names': len(names),
                          'new_test_names': added_names[:CAP['test_names']]})
    if len(tests) > CAP['tests']:
        caps.append(f"PR test files: {len(tests)} -> {CAP['tests']}")
    tested_files = {i for t in own_tests for i in t['imports_changed_files']}
    untested = [{'name': s['name'], 'kind': s['kind'], 'file': s['file'], 'line': s['line'],
                 'any_test_in_repo_mentions': s.get('any_test_mentions')}
                for s in sym_list if s['name'] not in touched and s['kind'] != 'event']
    untested.sort(key=lambda u: (u['any_test_in_repo_mentions'] is not False, u['file']))
    if len(untested) > CAP['untested']:
        caps.append(f"untested symbols: {len(untested)} -> {CAP['untested']}")
        untested = untested[:CAP['untested']]
    untested_files = sorted(f for f in src_names if f not in tested_files)

    # 6. nearest existing test file per changed source file
    pkg_tests = {}
    nearest = []
    for f in srcs[:CAP['nearest']]:
        fn = f['file']
        pd = pkg_dir(repo, fn, pcache) or ''
        if pd not in pkg_tests:
            out = rg(['--files', '-g', '*.{test,spec}.{ts,tsx,js}', '-g', '!**/node_modules/**', '-g', '!**/dist/**',
                      pd or '.'], repo, timeout=30)
            pkg_tests[pd] = [l[2:] if l.startswith('./') else l for l in out.splitlines()]
        stem = re.sub(r'\.(ts|tsx|js|vue)$', '', os.path.basename(fn))
        d = os.path.dirname(fn)
        best, why = None, None
        cands = pkg_tests[pd]
        same = [c for c in cands if re.sub(r'\.(test|spec)\.(ts|tsx|js)$', '', os.path.basename(c)) == stem]
        if same:
            best = min(same, key=lambda c: (c in changed_set, -len(os.path.commonprefix([c, fn])), c)); why = 'same base name'
        else:
            near = [c for c in cands if os.path.dirname(c) in (d, f'{d}/__tests__', f'{d}/test')]
            if near:
                best = sorted(near)[0]; why = 'same folder'
            elif cands:
                best = max(cands, key=lambda c: (len(os.path.commonprefix([c, fn])), -len(c))); why = 'longest common path in package'
        nearest.append({'source': fn, 'test': best, 'why': why, 'test_changed_by_pr': best in changed_set if best else None})
    if len(srcs) > CAP['nearest']:
        caps.append(f"nearest tests: {len(srcs)} sources -> {CAP['nearest']}")

    # 7. guidance from /base ONLY
    gfiles = {}
    for g in ('AGENTS.md', 'CLAUDE.md', 'cubic.yaml', '.github/copilot-instructions.md'):
        if os.path.isfile(f'{base}/{g}'):
            gfiles[g] = 'root'
    for f in review:
        d = os.path.dirname(f['file'])
        while d:
            for g in ('AGENTS.md', 'CLAUDE.md'):
                if os.path.isfile(f'{base}/{d}/{g}'):
                    gfiles.setdefault(f'{d}/{g}', f'on path of {f["file"]}')
            d = os.path.dirname(d)
    snames = [s['surface'] for s in surf]
    for sub in ('.agents/review-rules', '.agents/skills', '.claude/skills', '.cursor/rules'):
        root = f'{base}/{sub}'
        if not os.path.isdir(root):
            continue
        for dp, _, fns in os.walk(root):
            for fn in fns:
                if not fn.endswith(('.md', '.mdc', '.yaml', '.yml')):
                    continue
                rel = os.path.relpath(f'{dp}/{fn}', base)
                rules = sub == '.agents/review-rules' or sub == '.cursor/rules'
                if not rules and fn != 'SKILL.md':
                    continue
                head = (read(f'{dp}/{fn}', 500_000) or '')[:1500].lower() if rules else ''
                key = os.path.relpath(dp if not rules else f'{dp}/{fn}', root).lower()
                hints = SKILL_HINTS if not rules else RULE_HINTS
                m = [s for s in snames if any(w in key for w in hints.get(s, [])) or any(w in head for w in hints.get(s, []))]
                if rules or m:
                    gfiles.setdefault(rel, 'matches surfaces ' + ','.join(m) if m else 'review rule (no surface match)')
    guidance, seen = [], set()
    for g, why in gfiles.items():
        txt = read(f'{base}/{g}', 2_000_000) or ''
        rp = os.path.realpath(f'{base}/{g}')
        if rp in seen or (len(txt) < 40 and txt.strip().lstrip('@') in gfiles):   # symlink or '@AGENTS.md' pointer
            continue
        seen.add(rp)
        h1 = next((l.lstrip('# ').strip() for l in txt.splitlines() if l.startswith('#')), '')
        guidance.append({'path': f'/base/{g}', 'why': why, 'bytes': len(txt.encode()), 'heading': h1[:100]})
    guidance.sort(key=lambda g: (g['why'] != 'root', 'matches' not in g['why'], g['path']))
    if len(guidance) > CAP['guidance']:
        caps.append(f"guidance: {len(guidance)} -> {CAP['guidance']}")
        guidance = guidance[:CAP['guidance']]

    # 8. packaging: runtime imports vs the importing package.json
    pkgjson, aliases = {}, {}
    packaging = []
    for f in srcs:
        if f['status'] == 'D':
            continue
        txt = read(f'{repo}/{f["file"]}') or ''
        pd = pkg_dir(repo, f['file'], pcache)
        if not pd:
            continue
        if pd not in pkgjson:
            try:
                pj = json.load(open(f'{repo}/{pd}/package.json'))
            except Exception as e:
                errors.append(f'package.json {pd}: {e}')
                pj = {}
            pkgjson[pd] = pj
        pj = pkgjson[pd]
        if pd not in aliases:
            al = set()
            for tc in ('tsconfig.json', 'tsconfig.build.json', 'tsconfig.app.json', 'vite.config.mts', 'vite.config.ts', 'vitest.config.ts'):
                tt = read(f'{repo}/{pd}/{tc}', 300_000) or ''
                al |= {k.rstrip('/*') for k in re.findall(r'["\']((?:@|~|#)[\w\-./]*)(?:/\*)?["\']\s*:', tt)}
            aliases[pd] = {a for a in al if a and a not in ('@',)}
        dep = set(pj.get('dependencies') or {}) | set(pj.get('peerDependencies') or {}) | set(pj.get('optionalDependencies') or {})
        dev = set(pj.get('devDependencies') or {})
        added = {t for h in f['hunks'] for _, t in h['plus']}
        for m in IMPORT.finditer(txt):
            mod = m.group('m')
            if mod.startswith(('.', '/', '@/', '~', '#', 'node:', 'virtual:', '$')) or '?' in mod:
                continue
            parts = mod.split('/')
            name = '/'.join(parts[:2]) if mod.startswith('@') else parts[0]
            if name in BUILTINS or name == pj.get('name') or name in dep or \
                    any(mod == a or mod.startswith(a + '/') for a in aliases[pd]):
                continue
            if name in dev and DEV_OK.search(f['file']):
                continue   # tooling/config file: devDependencies are correct there
            line = txt[:m.start()].count('\n') + 1
            ltxt = txt.splitlines()[line - 1] if line <= len(txt.splitlines()) else ''
            type_only = bool(m.group('ty')) or bool(re.match(r'^\s*import\s+type\b', ltxt))
            packaging.append({'file': f['file'], 'line': line, 'module': name, 'package': pd,
                              'declared_as': 'devDependencies' if name in dev else 'not declared',
                              'type_only': type_only, 'line_added_by_pr': any(mod in a for a in added),
                              'frontend_bundled': pd.startswith('packages/frontend/')})
    packaging.sort(key=lambda p: (p['type_only'], not p['line_added_by_pr'], p['frontend_bundled'], p['file']))
    if len(packaging) > CAP['packaging']:
        caps.append(f"packaging: {len(packaging)} -> {CAP['packaging']}")
        packaging = packaging[:CAP['packaging']]

    pk_ev = [f"import {p['file']}:{p['line']} {p['module']} ({p['declared_as']})" for p in packaging
             if not p['type_only'] and p['line_added_by_pr']]
    if pk_ev:
        ps = next((x for x in surf if x['surface'] == 'packaging'), None)
        if not ps:
            surf.append({'surface': 'packaging', 'n_files': 0, 'source_files': 0, 'evidence': [], 'strength': 'strong'})
            ps = surf[-1]
        ps['evidence'] = (ps['evidence'] + pk_ev)[:CAP['surface_evidence']]
        ps['n_files'] += len(pk_ev); ps['source_files'] += len(pk_ev); ps['strength'] = 'strong'
    files_out = [{'file': f['file'], 'status': f['status'], 'add': sum(len(h['plus']) for h in f['hunks']),
                  'del': sum(len(h['minus']) for h in f['hunks']), 'test': bool(TESTFILE.search(f['file'])),
                  'reviewable': f in review} for f in files]
    if len(files_out) > CAP['files']:
        caps.append(f"files: {len(files_out)} -> {CAP['files']}")
    return {
        'pr': pr, 'title': title, 'generator': 'l3_dossier.py', 'trees': {'repo': repo, 'base': base},
        'n_files': len(files), 'n_reviewable': len(review), 'n_source': len(srcs), 'n_tests': len(tests),
        'files': files_out[:CAP['files']],
        'surfaces': surf, 'routes_changed': sorted(routes)[:15], 'events_changed': sorted(events)[:15],
        'changed_symbols': sym_list, 'deleted_lines': deleted, 'n_deleted_lines': n_deleted, 'n_deleted_moved_skipped': n_moved,
        'pr_tests': own_tests, 'untested_symbols': untested, 'changed_sources_not_imported_by_pr_tests': untested_files[:CAP['untested']],
        'nearest_tests': nearest, 'guidance_base_only': guidance, 'packaging': packaging,
        'caps': CAP, 'caps_hit': caps, 'errors': errors, 'seconds': round(time.time() - t0, 2)}


def to_md(d):
    L = [f"# PR dossier {d['pr']}: {d['title']}", '',
         f"Computed by code (no model). Files {d['n_files']} (reviewable {d['n_reviewable']}, source {d['n_source']}, tests {d['n_tests']}). "
         f"Guidance read from /base only.", '', '## Surfaces (risk order)']
    for s in d['surfaces']:
        L.append(f"- **{s['surface']}** ({s['strength']}, {s['n_files']} files): " + '; '.join(s['evidence'][:2]))
    if d['routes_changed']:
        L.append('- routes: ' + ', '.join(d['routes_changed']))
    L += ['', '## Changed symbols and readers outside the diff']
    for s in d['changed_symbols'][:20]:
        tag = ('REMOVED ' if s['removed'] else '') + ('exported ' if s['exported'] else '')
        r = s.get('reader_note') or (f"{s['n_readers_outside_diff']} reader files" +
                                     (f", other packages: {', '.join(s['cross_package'][:4])}" if s.get('cross_package') else ''))
        L.append(f"- `{s['name']}` ({tag}{s['kind']}, {s['file']}:{s['line']}): {r}")
        for f in (s.get('readers') or [])[:4]:
            L.append(f'  - {f}')
    if len(d['changed_symbols']) > 20:
        L.append(f"- ... {len(d['changed_symbols']) - 20} more in the JSON")
    L += ['', f"## Deleted lines ({d['n_deleted_lines']}; {d['n_deleted_moved_skipped']} moved lines skipped)"]
    for x in d['deleted_lines'][:15]:
        L.append(f"- {x['at']} [{','.join(x['tags']) or '-'}] `{x['text'][:100]}`")
    L += ['', "## PR's own tests"]
    for t in d['pr_tests']:
        L.append(f"- {t['file']} ({t['status']}): imports {len(t['imports_changed_files'])} changed files; "
                 f"mentions {len(t['mentions_changed_symbols'])} changed symbols; {len(t['new_test_names'])} new test names")
    if not d['pr_tests']:
        L.append('- none')
    L.append('- changed symbols that no PR test mentions: ' +
             (', '.join(f"`{u['name']}`" + ('' if u['any_test_in_repo_mentions'] else ' (no test in repo)') for u in d['untested_symbols'][:12]) or 'none'))
    L += ['', '## Nearest existing test per changed source file']
    for n in d['nearest_tests'][:12]:
        L.append(f"- {n['source']} -> {n['test'] or 'none'} ({n['why']})")
    L += ['', '## Guidance files (/base only)']
    L += [f"- {g['path']} ({g['why']})" for g in d['guidance_base_only'][:10]] or ['- none']
    L += ['', '## Packaging: imports not in the importing package.json']
    L += [f"- {p['file']}:{p['line']} `{p['module']}` -> {p['declared_as']} in {p['package']}/package.json"
          + (' (type only)' if p['type_only'] else '') + (' (added by PR)' if p['line_added_by_pr'] else '')
          for p in d['packaging'][:8]] or ['- none']
    L += ['', f"Caps hit: {'; '.join(d['caps_hit']) or 'none'}. Errors: {'; '.join(d['errors']) or 'none'}. Time {d['seconds']} s."]
    return '\n'.join(L) + '\n'


def find_pub(pr):
    for p in PUB_DIRS:
        if os.path.exists(f'{p}{pr}/pub/diff.patch'):
            return f'{p}{pr}/pub'
    return None


def run_one(pr, repo=None, base=None, diff=None, prmd=None, out=OUT):
    pub = find_pub(pr)
    repo = repo or f'{MX}{pr}/repo'
    base = base or f'{MX}{pr}/base'
    diff = diff or (pub and f'{pub}/diff.patch')
    prmd = prmd or (pub and f'{pub}/pr.md')
    os.makedirs(out, exist_ok=True)
    try:
        assert diff and os.path.exists(diff), 'no diff.patch'
        assert os.path.isdir(repo) and os.path.isdir(base), 'trees missing'
        d = build(pr, repo, base, diff, prmd)
    except Exception as e:
        import traceback
        d = {'pr': pr, 'errors': [f'{type(e).__name__}: {e}', traceback.format_exc()[-800:]], 'fatal': True}
    with open(f'{out}{pr}.json', 'w') as fh:
        json.dump(d, fh, indent=1, default=sorted)
    if not d.get('fatal'):
        open(f'{out}{pr}.md', 'w').write(to_md(d))
    return d


def all_ids():
    s = json.load(open(HERE + 'step5-set.json'))
    ids = list(s['bugs']) + [c['pr'] for c in s['clean']]
    ids += [m for m in MUTANTS if os.path.isdir(f'{MX}{m}/repo') and find_pub(m)]
    return ids


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('pr', nargs='?')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--repo'); ap.add_argument('--base'); ap.add_argument('--diff'); ap.add_argument('--prmd')
    ap.add_argument('--out', default=OUT)
    a = ap.parse_args()
    out = a.out.rstrip('/') + '/'
    ids = all_ids() if a.all else [a.pr]
    for pr in ids:
        d = run_one(pr, a.repo, a.base, a.diff, a.prmd, out)
        print(pr, 'FATAL' if d.get('fatal') else f"{d['seconds']}s syms={len(d['changed_symbols'])} del={d['n_deleted_lines']} "
              f"caps={len(d['caps_hit'])} err={len(d['errors'])}", flush=True)
