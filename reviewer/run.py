"""mas-exec pipeline v0.1 (DECISION.md section 2; fixes from review/BUILD-1..4). One PR at a time, resumable per stage.
    python3 run.py <pr> [<pr> ...] [--parallel N]
S0 precompute (code) -> S1 mapper -> S2 generators (+ v1b findings) -> S3 dedup -> S4 refuters -> S5 alerts (reviewers/mas_exec.py).
Trees must be prepared first (prep.sh). Agents run in sandbox.py. Only dev PRs are accepted. Results: out-<variant>/<pr>/ (MX_VARIANT v0 = prompts_v0.py, c1 = prompts.py; CHG1-DECISION; l1 = prompts_l1.py,
waves + known.md + ledger fix, LOOP1-DECISION section 4). MX_REUSE_MAPPER=dir[:dir] copies a stored mapper output (hash-checked)."""
import hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, traceback, uuid
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
RE = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/v3/reviewer-eval/'
sys.path.insert(0, HERE); sys.path.insert(0, RE)
_argv = sys.argv; sys.argv = ['evaluate.py', 'x']
import evaluate as E
sys.argv = _argv
import sandbox as SB
from bughunt_prep import META
import importlib
VARIANT = os.environ.get('MX_VARIANT', 'c1'); assert VARIANT in ('v0', 'c1', 'l1')   # CHG1-DECISION D19; LOOP1-DECISION 4.1
TAG = os.environ.get('MX_OUT_TAG', ''); assert re.fullmatch(r'[a-z0-9]*', TAG)  # R0-DECISION D10: in-sample/smoke runs are tagged
P = importlib.import_module({'v0': 'prompts_v0', 'c1': 'prompts', 'l1': 'prompts_l1'}[VARIANT])
L1 = VARIANT == 'l1'
OUT = HERE + f'out-{VARIANT}' + (f'-{TAG}' if TAG else '') + '/'   # out/33191 = first smoke run (v0, in-sample, kept as is)
S0D = HERE + 'out-s0/'                     # R0-DECISION D19: one S0 per PR for both variants
NOT_EVIDENCE = {'33191', '32362'}          # never evidence; must run with MX_OUT_TAG
PROMPT_SHA = hashlib.sha256(open(P.__file__, 'rb').read()).hexdigest()[:12]
RUN_SHA = hashlib.sha256(open(os.path.abspath(__file__), 'rb').read()).hexdigest()[:12]
import prompts as _C1
# LOOP1-DECISION 4.2: mapper identity = hash of MAPPER_SYS + mapper_prompt (reuse across variants only if equal)
msha = lambda mod: hashlib.sha256((mod.MAPPER_SYS + mod.mapper_prompt()).encode()).hexdigest()[:12]
MAPPER_SHA, C1_PROMPT_SHA = msha(P), hashlib.sha256(open(_C1.__file__, 'rb').read()).hexdigest()[:12]
WAVE1 = ('GEN-1', 'GEN-2', 'EXEC')   # LOOP1-DECISION 4.4 (l1 only)

MODEL = SB.MODEL_PIN
SPL = json.load(open(HERE + 'splits.json'))
DEV = set(SPL['sha'])
PR_CAP_USD, AGENT_USD, PR_WALL_S = 110.0, 6.0, 14400   # BUILD-DECISION C1 (single-PR smoke)
MAX_REFUTE = 8 if VARIANT == 'v0' else 16   # CHG1 D11
AGENTS = threading.Semaphore(int(os.environ.get('MX_AGENTS', '8')))   # concurrent agent containers (12g / 4 cpu each); CHG1 D21
TESTS = threading.Semaphore(int(os.environ.get('MX_TESTS', '2')))     # concurrent harness test containers; R0 D20
QUOTA_STOP = threading.Event()   # VALREC-DECISION F2: set by the first quota stop; no new agent container starts after it
V1B_JOB = 'v1b-medium-90ce1c0f'
NOREVIEW = re.compile(r'(^docs/|pnpm-lock\.yaml|package-lock\.json|yarn\.lock|__snapshots__/|\.snap$|CHANGELOG\.md$|\.(png|jpg|jpeg|gif|svg|ico|woff2?|ttf|pdf|zip)$)')
TESTFILE = re.compile(r'(\.test\.|\.spec\.|__tests__/|/test/|__fixtures__/|\.fixtures?\.|test-utils|/mocks?/|__mocks__/)')
ASSERT = re.compile(r'expect\(|AssertionError|Expected:|Received:|toBe|toEqual|toHaveBeenCalled|toThrow|assert\.')
LOADERR = re.compile(r'No tests found|No test files found|Test suite failed to run|Cannot find module|is not a function|SyntaxError|TS\d{4}|'
                     r'Failed to load|ERR_MODULE_NOT_FOUND|Transform failed|TIMEOUT')
# CHG1 D10 + R0-DECISION D4/D5: L-lifecycle trigger (path OR added non-test, non-frontend, non-migration code lines)
LIFE_PATH = (r'^packages/@n8n/db/src/(entities|repositories|subscribers)/|\.entity\.ts$|\.repository\.ts$|/databases?/(entities|repositories)/|'
             r'^packages/cli/src/(services/(pruning|cache)/|scaling/|wait-tracker|active-workflow-manager|executions/)|'
             r'^packages/core/src/binary-data/|^packages/(cli|core|@n8n/[^/]+)/src/.*(cleanup|prun|cache|expir)[^/]*\.ts$')
LIFE_ADD = re.compile(r'@OnLeaderTakeover|@OnLeaderStepdown|@OnPubSubEvent|@OnShutdown|publishCommand\(|cacheService\.|'
                      r'@Entity\(|@\w*Column\(|@(ManyToOne|OneToMany|OneToOne|ManyToMany|JoinColumn)\b|onDelete:|softDelete|hardDelete|'
                      r'binaryDataService\.|setInterval\(|\bttl\b|expiresAt', re.I)
LIFE_MAP = re.compile(r'^(?:export\s+)?(?:const|let)\s+\w+[^=]*=\s*new\s+(?:Map|Set|WeakMap|WeakSet|LRUCache)\b|'
                      r'^\s+(?:(?:private|protected|public|readonly|static)\s+)*#?\w+\??\s*(?::[^;]*?)?=\s*new\s+(?:Map|Set|WeakMap|WeakSet|LRUCache)\b')
# R0-DECISION D7: map.md lint (c1 only). Sentences that state an absence or a judgement are cut; code in backticks is ignored.
MAP_LINT = re.compile(r"\b(does not|doesn't|do not|don't|never|(is|are) missing|lacks?|missing (check|call|guard|await|validation)|"
                      r"not (called|checked|validated|handled|awaited|guarded)|no (check|call|guard|validation|handling))\b", re.I)
SIG = re.compile(r'^\s*(AssertionError:.*|Expected:.*|Received:.*|expected .+ to .+|expect\(.*\)\.\w+\(.*\)|'
                 r'[-+] {1,3}(?![-+]? *(?:Expected|Received)\b)\S.*|Received function did not throw.*)$', re.M)   # R0 D8 + FIXCHECK C2
dget = lambda v, k: v.get(k) if isinstance(v.get(k), dict) else {}   # FIXCHECK C1: refuter fields may be strings
_lock = threading.Lock()
_reserved = {}


def git(*a):
    return subprocess.run(['git', '-C', E.GIT, *a], capture_output=True, text=True).stdout


def jload(p, default=None):
    try:
        return json.load(open(p)) if os.path.exists(p) else default
    except json.JSONDecodeError:
        return default


def jdump(o, p):
    t = f'{p}.tmp{threading.get_ident()}'
    with open(t, 'w') as fh:
        json.dump(o, fh, indent=1)
    os.replace(t, p)


def agent_files(d):
    a = f'{d}/agents'
    return [f'{a}/{f}' for f in sorted(os.listdir(a)) if f.endswith('.json')] if os.path.isdir(a) else []


def spent(d):
    return sum(((jload(f) or {}).get('usage') or {}).get('usd', 0) or 0 for f in agent_files(d))


def fl(x):
    """fix_likelihood as 0-100: NaN/None -> 0, 0.85 -> 85, clamped (same scale as reviewers/mas_exec.num). R0 D18."""
    v = P.num(x)
    if v is None or not math.isfinite(v):
        return 0.0
    if 0 < v <= 1 and '.' in str(x):
        v *= 100
    return max(0.0, min(100.0, v))


def map_lint(raw):
    """R0 D7: cut sentences that state an absence or a judgement; returns (text, removed sentences)."""
    keep, cut, fence = [], [], False
    for line in raw.splitlines():
        if line.lstrip().startswith('```'):
            fence = not fence
        if fence or not MAP_LINT.search(re.sub(r'`[^`]*`', '', line)):
            keep.append(line)
            continue
        parts = re.split(r'(?<=[.;])\s+', line)
        bad = [s for s in parts if MAP_LINT.search(re.sub(r'`[^`]*`', '', s))]
        cut += bad
        rest = ' '.join(s for s in parts if s not in bad).rstrip()
        if rest.strip(' -*'):
            keep.append(rest)
    return '\n'.join(keep), cut


def fail_sig(out):
    return sorted({re.sub(r'\s+', ' ', m.group(1).strip())[:200] for m in SIG.finditer(out)})


def agent_stats(r, fs, js):
    hy = [x for x in js.get('hypotheses') or [] if isinstance(x, dict)]
    u = r.get('usage') or {}
    return {'usd': u.get('usd'), 'turns': u.get('turns'), 'secs': u.get('secs'), 'n_findings': len(fs),
            'n_off_lens': sum(f.get('in_lens') is False for f in fs), 'n_hyp': len(hy),
            'n_hyp_open': sum(str(x.get('status', '')).startswith('open') for x in hy)}


# ---------------- S0 precompute ----------------
def pr_text(pr):
    """Title + body as v1b got them; references to PRs/issues numbered above this PR are stripped (leak control 4)."""
    m = META.get(pr, {})
    n = int(pr)
    strip = lambda t: re.sub(r'(https://github\.com/n8n-io/n8n/(pull|issues)/|#)(\d+)',
                             lambda x: x.group(0) if int(x.group(3)) <= n else '[ref removed]', t or '')
    return f"# PR #{pr}: {strip(m.get('title', ''))}\n\n## Description\n{strip((m.get('body') or '').strip())[:6000]}\n"


def hunks(sha):
    out = []
    names = [l.split('\t')[-1] for l in git('show', '--numstat', '--no-renames', '--first-parent', '--format=', sha).splitlines() if l.count('\t') >= 2]
    for f in names:
        if NOREVIEW.search(f):
            continue
        d = git('show', '--no-renames', '--first-parent', '--format=', '-U3', sha, '--', f)
        for h in re.split(r'(?m)^(?=@@ )', d)[1:]:
            lines = h.splitlines()
            out.append({'id': f'H{len(out) + 1}', 'file': f, 'head': lines[0], 'add': sum(l.startswith('+') for l in lines[1:]),
                        'rem': sum(l.startswith('-') for l in lines[1:]), 'text': f'--- {f}\n{h}'})
    return out, names


def pkg_of(tree, f):
    d = os.path.dirname(f)
    while d and not os.path.exists(f'{tree}/{d}/package.json'):
        d = os.path.dirname(d)
    return d or None


def runner_of(tree, pkgdir):
    pj = jload(f'{tree}/{pkgdir}/package.json', {})
    sc = pj.get('scripts', {})
    t = sc.get('test', '') + ' ' + sc.get('test:unit', '')
    kind = 'jest' if 'jest' in t else 'vitest' if 'vitest' in t else None
    env = 'N8N_LOG_LEVEL=silent DB_TYPE=sqlite DB_SQLITE_POOL_SIZE=4'
    has = lambda c: os.path.exists(f'{tree}/{pkgdir}/{c}')
    r = {'pkg': pj.get('name'), 'dir': pkgdir, 'runner': kind, 'cmd': None, 'integration_cmd': None, 'migration_cmd': None}
    if kind == 'jest':
        cfg = ' --config=jest.config.unit.js' if has('jest.config.unit.js') else ''
        r['cmd'] = f'cd /repo/{pkgdir} && {env} /repo/node_modules/.bin/jest{cfg} --runTestsByPath <file>'
        if has('jest.config.integration.js'):
            r['integration_cmd'] = f'cd /repo/{pkgdir} && {env} /repo/node_modules/.bin/jest --config=jest.config.integration.js --runTestsByPath <file>'
        if has('jest.config.migration.js'):
            r['migration_cmd'] = f'cd /repo/{pkgdir} && {env} /repo/node_modules/.bin/jest --config=jest.config.migration.js --runTestsByPath <file>'
    elif kind == 'vitest':
        vb = './node_modules/.bin/vitest' if os.path.exists(f'{tree}/{pkgdir}/node_modules/.bin/vitest') else '/repo/node_modules/.bin/vitest'
        r['cmd'] = f'cd /repo/{pkgdir} && {env} {vb} run <file>'
        if has('vitest.config.integration.ts'):
            r['integration_cmd'] = f'cd /repo/{pkgdir} && {env} {vb} run --config vitest.config.integration.ts <file>'
        if has('vitest.config.migration.ts'):
            r['migration_cmd'] = f'cd /repo/{pkgdir} && {env} {vb} run --config vitest.config.migration.ts --coverage.enabled=false <file>'
    return r


def cmd_for(r, relpath):
    if '/test/migration/' in '/' + relpath and r.get('migration_cmd'):
        return r['migration_cmd']
    if ('/test/integration/' in '/' + relpath or '.integration.test.' in relpath) and r.get('integration_cmd'):
        return r['integration_cmd']
    if '.integration.test.' in relpath or '/test/migration/' in '/' + relpath:
        return None
    return r.get('cmd')


def run_in_tree(tree_src, cmd, extra=None, timeout=600):
    """Run a shell command in a throwaway reflink copy of a tree (network none, the agents' image, same limits as agents)."""
    uid = uuid.uuid4().hex[:6]
    w = f'{os.path.dirname(tree_src)}/s0-{uid}'
    name = f'mx-test-{uid}'
    with TESTS:
        subprocess.run(['cp', '-a', '--reflink=always', tree_src, w], check=True)
        for rel, content in (extra or {}).items():
            dst = os.path.normpath(f'{w}/{rel}')
            if not dst.startswith(w + '/'):
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, 'w').write(content)
        try:
            p = subprocess.run(['docker', 'run', '--rm', '--name', name, '--network', 'none', '--user', f'{os.getuid()}:{os.getgid()}',
                                '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--pids-limit', '4096',
                                '-e', 'HOME=/tmp', '-e', 'CI=true', '-e', 'NODE_OPTIONS=--no-experimental-webstorage',
                                '-v', f'{w}:/repo', '-w', '/repo', '--memory', '12g', '--cpus', '4', SB.IMAGE, 'bash', '-c', cmd],
                               capture_output=True, text=True, timeout=timeout)
            rc, out = p.returncode, (p.stdout + p.stderr)
        except subprocess.TimeoutExpired:
            rc, out = 124, 'TIMEOUT'
        finally:
            subprocess.run(['docker', 'rm', '-f', name], capture_output=True)
            shutil.rmtree(w, ignore_errors=True)
    return rc, re.sub(r'\x1b\[[0-9;]*m', '', out)


def classify(rc, out):
    if rc == 0:
        return 'pass'
    if rc == 124 or LOADERR.search(out):
        return 'load_error'
    if re.search(r'Tests?:?\s+\d+ failed|\d+ failed', out) and ASSERT.search(out):
        return 'assertion'
    return 'other_error'


def tests_ran_ok(out):
    return bool(re.search(r'Tests:\s+\d+ passed|Tests\s+\d+ passed', out)) and not re.search(r'\d+ failed', out)


IDENT_STOP = set('if for while switch return function new await async typeof catch then map filter forEach push get set has join split '
                 'includes some every find reduce keys values entries toString parse stringify log error warn info debug expect it '
                 'describe test mock fn assign isArray from of resolve reject length slice concat replace trim constructor'.split())


def contract_queries(tree, hs):
    src_h = [h for h in hs if not TESTFILE.search(h['file']) and re.search(r'\.(ts|vue|js)$', h['file'])]
    plus = lambda hh: '\n'.join(l[1:] for h in hh for l in h['text'].splitlines()[1:] if l.startswith('+') and not l.startswith('+++'))
    minus = lambda hh: '\n'.join(l[1:] for h in hh for l in h['text'].splitlines()[1:] if l.startswith('-') and not l.startswith('---'))
    added, removed = plus(src_h), minus(src_h)
    changed = {h['file'] for h in hs}
    rg = lambda pat, extra=(): subprocess.run(['rg', '-n', '--no-heading', '-g', '!**/node_modules/**', '-g', '!**/dist/**', '-g', '!*.map',
                                              *extra, '-e', pat, tree], capture_output=True, text=True).stdout.splitlines()
    rel = lambda l: l.replace(tree + '/', '')[:220]
    nontest_first = lambda hits: sorted(hits, key=lambda l: bool(TESTFILE.search(l.split(':')[0])))
    out = []
    defre = r'(?:^|\s)(?:export\s+)?(?:async\s+)?(?:function\s+|(?:public|private|protected|static|readonly|get|set)\s+)*([A-Za-z_]\w{3,})\s*(?:<[^>]*>)?\(([^)]*)\)\s*[:{]'
    d_add = {m.group(1): m.group(0).strip() for m in re.finditer(defre, added, re.M) if m.group(1) not in IDENT_STOP}
    d_rem = {m.group(1): m.group(0).strip() for m in re.finditer(defre, removed, re.M) if m.group(1) not in IDENT_STOP}
    n = 0
    for name in sorted(set(d_add) & set(d_rem)):   # signature changed on both sides
        if d_add[name] == d_rem[name]:
            continue
        hits = nontest_first([rel(l) for l in rg(rf'\b{name}\s*\(', ['-g', '*.ts', '-g', '*.vue'])])
        out.append(f'### signature/body of `{name}` changed: callers ({len(hits)}, first 8)\n  before: {d_rem[name][:160]}\n  after:  {d_add[name][:160]}\n' + '\n'.join(hits[:8]))
        n += 1
        if n >= 8:
            break
    for name in sorted(d for d in d_rem if d not in d_add and not re.search(rf'\b{d}\b', added))[:8]:
        hits = nontest_first([rel(l) for l in rg(rf'\b{name}\b', ['-g', '*.ts', '-g', '*.vue'])])
        out.append(f'### removed/renamed `{name}`: remaining references ({len(hits)}, first 8)\n' + ('\n'.join(hits[:8]) or '(none)'))
    code_added = re.sub(r"(['\"`]).*?\1", '', added)
    seen = []
    for m in re.findall(r'\b([a-z]+[A-Z]\w*|[A-Z][a-z]+[A-Z]\w*)\s*\(', code_added):
        if m not in IDENT_STOP and m not in seen and m not in d_add:
            seen.append(m)
    k = 0
    for name in seen:
        hits = nontest_first([rel(l) for l in rg(rf'\b{name}\b', ['-g', '*.ts', '-g', '*.vue']) if rel(l).split(':')[0] not in changed])
        if 0 < len(hits) <= 150:
            out.append(f'### other uses of `{name}` (called by added code; not in changed files; {len(hits)}, first 6)\n' + '\n'.join(hits[:6]))
            k += 1
        if k >= 8:
            break
    envs = set(re.findall(r'process\.env\.([A-Z0-9_]{3,})', added)) | set(re.findall(r"@Env\(\s*'([A-Z0-9_]{3,})'", added)) | \
        set(re.findall(r"\b(N8N_[A-Z0-9_]{3,})\b", added))
    for v in sorted(envs)[:8]:
        hits = [rel(l) for l in rg(rf'\b{v}\b', ['--hidden', '-g', '!*.md'])]
        out.append(f'### config/env `{v}`: all references incl. Dockerfiles/compose ({len(hits)}, first 8)\n' + '\n'.join(hits[:8]))
    for h in hs:   # entities -> table name -> migrations
        if re.search(r'/entities/[^/]+\.ts$', h['file']) and not h['file'].endswith('index.ts'):
            body = open(f"{tree}/{h['file']}").read() if os.path.exists(f"{tree}/{h['file']}") else ''
            t = re.search(r"@Entity\(\s*(?:\{\s*name:\s*)?'([^']+)'", body)
            cls = re.search(r'class\s+(\w+)', body)
            table = t.group(1) if t else (re.sub(r'(?<!^)(?=[A-Z])', '_', cls.group(1)).lower() if cls else None)
            if table and not any(table in o for o in out):
                hits = [rel(l) for l in rg(rf'\b{table}\b', ['-g', '**/migrations/**'])]
                out.append(f'### migrations mentioning table `{table}` (entity {h["file"]}; {len(hits)}, first 8)\n' + ('\n'.join(hits[:8]) or '(none)'))
    for h in hs:   # new migration files -> registered in each dialect index?
        m = re.search(r'packages/@n8n/db/src/migrations/(common|sqlite|postgresdb)/(\d+-\w+)\.ts$', h['file'])
        if m and h['rem'] == 0:
            name = m.group(2).split('-', 1)[1]
            reg = {dia: bool(rg(rf'\b{name}\b', ['-g', f'**/migrations/{dia}/index.ts'])) for dia in ('sqlite', 'postgresdb')}
            line = f'### new migration `{name}` ({m.group(1)}): registered in sqlite/index.ts={reg["sqlite"]}, postgresdb/index.ts={reg["postgresdb"]}'
            if line not in out:
                out.append(line)
    gone = set(re.findall(r'^\s*"([\w.\-]+)"\s*:', minus([h for h in hs if h['file'].endswith('locales/en.json')]), re.M)) - \
        set(re.findall(r'^\s*"([\w.\-]+)"\s*:', plus([h for h in hs if h['file'].endswith('locales/en.json')]), re.M))
    for key in sorted(gone)[:8]:
        hits = [rel(l) for l in rg(re.escape(key), ['-g', '*.vue', '-g', '*.ts', '-g', '!**/locales/**'])]
        if hits:
            out.append(f'### removed i18n key `{key}` still used ({len(hits)}, first 6)\n' + '\n'.join(hits[:6]))
    for path in sorted(set(re.findall(r"@(?:Get|Post|Put|Patch|Delete)\(\s*'([^']+)'", added + '\n' + removed)))[:6]:
        seg = [s for s in path.split('/') if s and not s.startswith(':')]
        if seg:
            hits = [rel(l) for l in rg(re.escape(seg[-1]), ['-g', 'packages/frontend/**/*.ts', '-g', 'packages/frontend/**/*.vue'])][:6]
            out.append(f'### REST route `{path}` changed/added: frontend references to `{seg[-1]}`\n' + ('\n'.join(hits) or '(none)'))
    return '\n\n'.join(out)


def s0(pr, d):
    if os.path.exists(f'{d}/s0.json'):
        return jload(f'{d}/s0.json')
    sha = SPL['sha'][pr]
    tree, base = f'{SB.MX}{pr}/repo', f'{SB.MX}{pr}/base'
    assert os.path.exists(f'{tree}/.prep-ok') and os.path.exists(f'{base}/.prep-ok'), f'{pr}: trees not prepared'
    hs, names = hunks(sha)
    pubd = f'{d}/pub'
    os.makedirs(f'{pubd}/hunks', exist_ok=True)
    open(f'{pubd}/pr.md', 'w').write(pr_text(pr))
    open(f'{pubd}/files.txt', 'w').write(git('show', '--numstat', '--no-renames', '--first-parent', '--format=', sha))
    open(f'{pubd}/diff.patch', 'w').write(git('show', '--no-renames', '--first-parent', '--format=', '-U5', sha))
    for h in hs:
        open(f"{pubd}/hunks/{h['id']}.patch", 'w').write(h['text'])
    open(f'{pubd}/hunks/index.tsv', 'w').write('id\tfile\thunk header\tsize\n' + '\n'.join(
        f"{h['id']}\t{h['file']}\t{h['head'][:90]}\t+{h['add']} -{h['rem']}" for h in hs))
    reviewable = [f for f in names if not NOREVIEW.search(f)]
    code = [f for f in reviewable if re.search(r'\.(ts|tsx|js|mjs|cjs|vue|json|ya?ml|sql|sh)$|Dockerfile', f) and not f.endswith('.md')]
    res = {'pr': pr, 'n_hunks': len(hs), 'files': names, 'skipped': None}
    if not code or not hs:
        res['skipped'] = 'no reviewable code'
        jdump(res, f'{d}/s0.json')
        return res
    pkgs = {}
    for f in reviewable:
        pd = pkg_of(tree, f)
        if pd and pd not in pkgs:
            pkgs[pd] = runner_of(tree, pd)
    if any(re.search(r'^packages/@n8n/db/|/migrations/|/entities/', f) for f in reviewable) and 'packages/cli' not in pkgs:
        pkgs['packages/cli'] = runner_of(tree, 'packages/cli')   # DB tests live in cli (test/integration, test/migration)
    src_pkgs = {pkg_of(tree, f) for f in reviewable if not TESTFILE.search(f)}
    order = sorted(pkgs, key=lambda pd: (pd not in src_pkgs, pd))
    for i, pd in enumerate(order):
        r = pkgs[pd]
        if not r['runner']:
            r['probe'] = {'status': 'NO RUNNER'}
            continue
        if i >= 4:
            r['probe'] = {'status': 'NOT PROBED (cap 4 packages)'}
            continue
        cands = subprocess.run(['rg', '--files', '-g', '*.test.ts', '-g', '!**/node_modules/**', '-g', '!**/integration/**', '-g', '!*.integration.test.ts',
                                '-g', '!**/test/migration/**', f'{tree}/{pd}'], capture_output=True, text=True).stdout.split()
        cands = [c for c in cands if c.replace(tree + '/', '') not in names and cmd_for(r, c.replace(f'{tree}/{pd}/', ''))]
        near = sorted(cands, key=lambda c: (-max(len(os.path.commonprefix([c.replace(tree + '/', ''), f])) for f in names), c))
        if not near:
            r['probe'] = {'status': 'NO TEST FILE'}
            continue
        tf = near[0].replace(f'{tree}/{pd}/', '')
        rc, out = run_in_tree(tree, cmd_for(r, tf).replace('<file>', tf))
        r['probe'] = {'file': f'{pd}/{tf}', 'rc': rc, 'status': 'VERIFIED' if rc == 0 and tests_ran_ok(out) else 'UNVERIFIED',
                      'tail': out[-400:]}
    # the PR's own changed tests: /repo, and /base with the PR's test-support files copied in
    support = {f: open(f'{tree}/{f}').read() for f in reviewable if TESTFILE.search(f) and os.path.exists(f'{tree}/{f}')
               and os.path.getsize(f'{tree}/{f}') < 2_000_000}
    own = []
    for f in reviewable:
        if not re.search(r'\.(test|spec)\.ts$', f) or not os.path.exists(f'{tree}/{f}'):
            continue
        pd = pkg_of(tree, f)
        r = pkgs.get(pd) or runner_of(tree, pd)
        rel = f[len(pd) + 1:]
        c = cmd_for(r, rel)
        if not c:
            continue
        rc1, o1 = run_in_tree(tree, c.replace('<file>', rel))
        rc2, o2 = run_in_tree(base, c.replace('<file>', rel), extra=support)
        k1, k2 = classify(rc1, o1), classify(rc2, o2)
        verdict = ('captures new behaviour' if k1 == 'pass' and k2 == 'assertion' else 'passes on both sides' if k1 == k2 == 'pass'
                   else 'inconclusive')
        own.append({'file': f, 'repo': k1, 'base_with_pr_test_files': k2, 'verdict': verdict, 'repo_tail': o1[-300:], 'base_tail': o2[-400:]})
        if len(own) >= 6:
            break
    guide = subprocess.run(['bash', '-c', f'cd {tree} && ls -d AGENTS.md CLAUDE.md .agents/skills/* packages/*/AGENTS.md packages/*/*/AGENTS.md packages/*/*/*/AGENTS.md 2>/dev/null | grep -v node_modules'],
                           capture_output=True, text=True).stdout.split()
    cq = contract_queries(tree, hs)
    res.update({'packages': pkgs, 'own_tests': own, 'guidance': guide})
    md = ['# S0 facts (computed by code, not by a model)', f'Reviewable hunks: {len(hs)} (index: /pr/hunks/index.tsv; lockfiles, snapshots, '
          'changelogs and binaries are not listed but are in /pr/diff.patch)',
          '## Changed packages: test runner, commands, probe (VERIFIED = an existing test passed with this command in this sandbox)',
          'Place new tests where the package runner finds them (e.g. packages/workflow/test/**, packages/cli/src/**/__tests__/ for unit, '
          'packages/cli/test/integration/** for SQLite integration, packages/cli/test/migration/** for migrations). Only packages built from '
          'the PR\'s changes and their dependencies are built; dependents are not rebuilt.']
    for pd in order:
        r = pkgs[pd]
        pb = r.get('probe') or {}
        md.append(f"- `{r['pkg']}` ({pd}): runner {r['runner']}; {pb.get('status')}" + (f" (probe {pb.get('file')}, rc {pb.get('rc')})" if pb.get('file') else '') +
                  (f"\n  - unit: `{r['cmd']}`" if r['cmd'] else '') + (f"\n  - integration (SQLite): `{r['integration_cmd']}`" if r['integration_cmd'] else '') +
                  (f"\n  - migration (SQLite): `{r['migration_cmd']}`" if r['migration_cmd'] else ''))
    md.append("## The PR's own changed tests (run by code on /repo, and on /base with the PR's test files copied in)")
    for o in own:
        md.append(f"- {o['file']}: /repo {o['repo']}; /base {o['base_with_pr_test_files']} -> {o['verdict']}")
    if not own:
        md.append('- none runnable')
    md.append('## Repo guidance files at this commit (the team\'s own rules; read the ones for the touched packages)\n' +
              ('\n'.join(f'- /repo/{g}' for g in guide) or '- none'))
    md.append('## Contract queries (deterministic search over /repo; non-test hits first)\n' + (cq or '(no hits)'))
    open(f'{pubd}/s0.md', 'w').write('\n'.join(md))
    jdump(res, f'{d}/s0.json')
    return res


# ---------------- agents ----------------
def reserve(d, amount):
    with _lock:
        if spent(d) + _reserved.get(d, 0) + amount > PR_CAP_USD:
            return False
        _reserved[d] = _reserved.get(d, 0) + amount
        return True


def release(d, amount):
    with _lock:
        _reserved[d] = _reserved.get(d, 0) - amount


def last_json(text, key):
    """The last JSON object that contains `key` and spans the LAST occurrence of "key" in the text (a truncated final answer
    returns None instead of an earlier example object)."""
    text = text or ''
    pos = text.rfind(f'"{key}"')
    if pos < 0:
        return None
    for i in range(pos, -1, -1):
        if text[i] != '{':
            continue
        try:
            o, end = json.JSONDecoder().raw_decode(text[i:])
        except Exception:
            continue
        if isinstance(o, dict) and key in o and i + end > pos:
            return o
    return None


def agent(pr, d, role, system, prompt, prdir, effort='high', budget=AGENT_USD, max_turns=60, deadline=None):
    f = f'{d}/agents/{role}.json'
    # BUILD1-DECISION R1: cache keyed by prompt; BUILD1-FIXCHECK P3: l1 also keys it by model and effort
    key = system + '\n' + prompt + (f'\n{MODEL}\n{effort}' if L1 else '')
    in_sha = hashlib.sha1(key.encode()).hexdigest()[:12]
    if os.path.exists(f):
        r = jload(f)
        assert r.get('in_sha') in (None, in_sha), f'{pr} {role}: cached agents/{role}.json was made with another prompt; move {d} away'
        return r
    if QUOTA_STOP.is_set():   # VALREC F2: no container after a quota stop; infra result, never cached
        mark_infra(d, role)
        return {'role': role, 'output': '', 'infra_fail': True, 'quota': True, 'usage': {'usd': 0}, 'audit': [], 'is_error': True,
                'stderr': 'QUOTA_STOP set', 'in_sha': in_sha}
    if deadline and time.time() > deadline:
        return {'role': role, 'output': '', 'capped': 'wall', 'usage': {'usd': 0}, 'audit': [], 'is_error': True}
    if not reserve(d, budget):
        return {'role': role, 'output': '', 'capped': 'usd', 'usage': {'usd': 0}, 'audit': [], 'is_error': True}
    os.makedirs(f'{d}/agents', exist_ok=True)
    try:
        for attempt in range(3):
            with AGENTS:
                r = SB.run_agent(pr, role, system, prompt, model=MODEL, effort=effort, max_turns=max_turns, tag=f'mx-{VARIANT}-', prdir=prdir, budget=budget,
                                 keep_dir=f'{d}/keep/{role}')
            if r['is_error'] and not r['output'] and not (r['usage'] or {}).get('usd'):
                r['infra_fail'] = True   # quota / 429 / auth: a result event with is_error and $0
            if not r['infra_fail']:
                break
            jdump(r, f'{f}.failed{attempt}')
            if r.get('quota'):   # VALREC F2: a quota stop is never retried here; it is re-run after the window resets
                QUOTA_STOP.set()
                break
            time.sleep(30 * (attempt + 1))
    finally:
        release(d, budget)
    r['role'] = role
    r['in_sha'] = in_sha
    if r['infra_fail']:
        print(f'  {pr} {role}: INFRA FAIL{" (QUOTA)" if r.get("quota") else ""} {r["stderr"][-200:]}', flush=True)
        mark_infra(d, role)   # VALREC F2: marker; review() stops before wave 2 and before summary.json
        return r   # not cached: a resume retries it
    jdump(r, f)
    print(f"  {pr} {role}: ${r['usage']['usd']:.2f} {r['usage']['turns']} turns {r['usage']['secs']}s {r.get('subtype')} audit={r['audit']}", flush=True)
    return r


def mark_infra(d, role):
    """VALREC-DECISION F2: append the role to <d>/INFRA (one line per infra-failed agent call)."""
    with _lock:
        os.makedirs(d, exist_ok=True)
        with open(f'{d}/INFRA', 'a') as fh:
            fh.write(role + '\n')


def check_infra(pr, d):
    """VALREC-DECISION F3: an infra-failed agent makes the PR incomplete (never "no alert")."""
    if os.path.exists(f'{d}/INFRA'):
        raise RuntimeError(f'INFRA {pr}: ' + ' '.join(sorted(set(open(f'{d}/INFRA').read().split()))))


def parse_out(d, r, key):
    """Final JSON from the answer; else the agent's running file /scratch/findings.json (P2 salvage)."""
    js = last_json(r.get('output'), key)
    fp = f"{d}/keep/{r.get('role')}/scratch/findings.json"
    if js is None and os.path.isfile(fp) and not os.path.islink(fp) and os.path.getsize(fp) < 2_000_000:   # regular file only (C4)
        js = last_json(open(fp, errors='replace').read(), key)
        if js is not None:
            js['_salvaged'] = True
    return js


def lenses_for(files, s0r, added=()):
    src = [f for f in files if not TESTFILE.search(f) and not NOREVIEW.search(f)]
    has = lambda rx: any(re.search(rx, f) for f in src)
    L = ['GEN-1', 'GEN-2', 'L-contracts', 'L-local']
    if VARIANT != 'v0':
        L.append('L-logic')
    if has(r'^packages/@n8n/db/|^packages/cli/src/databases/|/entities/|/migrations/|/repositories/|\.credentials\.ts$|^packages/@n8n/config/') or \
            any(re.search(r'(settings|credential)', f, re.I) and not f.startswith('packages/frontend/') for f in src):
        L.append('L-data')
    if VARIANT != 'v0' and (has(LIFE_PATH) or any(LIFE_ADD.search(l) or LIFE_MAP.search(l) for l in added)):
        L.append('L-lifecycle')
    if has(r'^packages/(cli|core)/|^packages/@n8n/(db|backend-common|config|task-runner|decorators)|^packages/@n8n/task-runner'):
        L.append('L-runtime')
    if has(r'^packages/(nodes-base|workflow)/|^packages/@n8n/nodes-langchain/|^packages/core/src/execution-engine/|'
           r'^packages/cli/src/(webhooks|workflows|executions|active-workflow|workflow-runner|workflow-execute-additional-data)|'
           r'^packages/@n8n/(expression-runtime|tournament|engine|ai-node-sdk|ai-utilities)/|editor-ui/.*(canvas|ndv|workflowHelpers|pinData|nodeTypes|executions)'):
        L.append('L-n8n')
    if has(r'^packages/frontend/|editor-ui|design-system'):
        L.append('L-frontend')
    pk = s0r.get('packages') or {}
    srcp = {re.sub(r'/(src|test|lib)/.*$', '', f) for f in src}
    if any((r.get('probe') or {}).get('status') == 'VERIFIED' and (pd in srcp or any(s.startswith(pd + '/') or s == pd for s in srcp))
           for pd, r in pk.items()):
        L.append('EXEC')
    return L


def v1b_candidates(pr):
    jobs = sorted(j for j in os.listdir(E.JOBS) if j.startswith(f'ev-{V1B_JOB}-') and 'sealed' not in j and j.endswith('-review'))
    for job in jobs:
        r = E.load(job).get(f'{pr}|main')
        if r:
            from reviewers import impact_v1b as V
            return [{'id': f'v1b-{i}', 'source': 'v1b', 'claim': f.get('assumption'), 'file': f.get('file'), 'line': f.get('line'),
                     'trigger': f.get('trigger'), 'wrong_outcome': {'who': '', 'what': f.get('wrong_outcome')}, 'severity': f.get('severity'),
                     'fix_likelihood': V.score(f), 'v1b_job': job} for i, f in enumerate(V.parse(r['output']) or [])]
    return None


def checked_ledger(r, js, own, hfile=None):
    """Ledger rows count only if the agent actually opened the hunk or its file (Read/Grep/Bash mentions).
    c1 (hfile None) keeps the old behaviour: any row with a non-empty "checked" counts. l1 also needs the hunk's file path (or
    its last 3 path parts) in a call input; reading only /pr/hunks/<id>.patch does not count (LOOP1-DECISION 4.5,
    BUILD1-DECISION R3). Only a list ledger and dict rows with a string "hunk" are read (BUILD1-DECISION R2)."""
    ok = set()
    touched = json.dumps([c.get('input') for c in r.get('calls') or []])
    rows = js.get('ledger')
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get('hunk'), str):   # BUILD1-DECISION R2: malformed rows never crash
            continue
        if hfile is None:
            h = row.get('hunk')
            if h in own and row.get('checked'):
                ok.add(h)
            continue
        if not isinstance(row, dict):
            continue
        h = row.get('hunk')
        if h in own and str(row.get('checked') or '').strip():
            if hfile[h] in touched or '/'.join(hfile[h].split('/')[-3:]) in touched:   # BUILD1-DECISION R3
                ok.add(h)
    return ok, touched


def dedup(pr, findings, tag=''):
    """S3 dedup (tool-less worker call; job name keyed by variant + finding set; the final dedup job name is unchanged for
    c1). Malformed clusters are skipped, never fatal (R0 D23). Keeps the cluster's "defect" line (LOOP1-DECISION 4.3)."""
    byid = {f['id']: f for f in findings}
    if not findings:
        return []
    h = hashlib.sha1((P.DEDUP_SYS + P.dedup_prompt(findings)).encode()).hexdigest()[:8]   # CHG1 D19: no cross-variant reuse
    job = f'mx-dedup-{VARIANT}-{pr}-' + (f'{tag}-' if tag else '') + h
    got = E.run_job(job, [{'id': f'{pr}|dedup', 'system': P.DEDUP_SYS, 'prompt': P.dedup_prompt(findings), 'pr': pr}], MODEL, 'medium', 1)
    cl = (last_json(got.get(f'{pr}|dedup'), 'clusters') or {}).get('clusters') or []
    seen, norm = set(), []
    for c in cl if isinstance(cl, list) else []:
        if not isinstance(c, dict):
            continue
        mem = [x for x in (c.get('members') or []) if isinstance(x, str) and x in byid and x not in seen]
        seen |= set(mem)
        if mem:
            norm.append({'members': mem, 'best': c.get('best') if c.get('best') in mem else mem[0],
                         'defect': c.get('defect') if isinstance(c.get('defect'), str) else None})
    return norm + [{'members': [i], 'best': i, 'defect': None} for i in byid if i not in seen]


def reuse_mapper(pr, d, pub):
    """LOOP1-DECISION 4.2: copy a stored mapper output from MX_REUSE_MAPPER dirs (relative to HERE), only if the mapper
    prompt hash is equal. The copied mapper.json keeps its usd, so usd stays comparable with the source run."""
    if os.path.exists(f'{d}/agents/mapper.json'):
        return
    for src in filter(None, os.environ.get('MX_REUSE_MAPPER', '').split(':')):
        s = f'{HERE}{src}/{pr}'
        sm = jload(f'{s}/summary.json') or {}
        if not (os.path.exists(f'{s}/agents/mapper.json') and os.path.exists(f'{s}/pub/map.md')):
            continue
        src_sha = sm.get('mapper_sha') or (msha(_C1) if sm.get('prompt_sha') == C1_PROMPT_SHA else None)
        assert src_sha == MAPPER_SHA, f'{pr}: mapper prompt differs from {s}; cannot reuse'
        os.makedirs(f'{d}/agents', exist_ok=True)
        shutil.copy(f'{s}/agents/mapper.json', f'{d}/agents/mapper.json')
        shutil.copy(f'{s}/pub/map.md', f'{pub}/map.md')
        for fn in ('map.raw.md', 'map.lint.json'):
            if os.path.exists(f'{s}/{fn}'):
                shutil.copy(f'{s}/{fn}', f'{d}/{fn}')
        open(f'{d}/.mapper-from', 'w').write(s)
        return


def wave_findings(d, jobs, res):
    out = []
    for (role, _), r in zip(jobs, res):
        js = parse_out(d, r, 'findings') or parse_out(d, r, 'ledger') or {}
        for i, f in enumerate([x for x in js.get('findings') or [] if isinstance(x, dict)]):
            out.append({**f, 'id': f'{role}-{i}', 'source': role})
    return out


def write_known(pr, d, pub, w1, res1):
    """LOOP1-DECISION 4.4: /pr/known.md for wave 2 = deduplicated wave-1 findings. v1b is NOT included. Written to pub only;
    pub-refuter is built from a fixed file list, so refuters never see it."""
    if os.path.exists(f'{d}/known.json') and os.path.exists(f'{pub}/known.md'):
        return jload(f'{d}/known.json')
    fs = wave_findings(d, w1, res1)
    byid = {f['id']: f for f in fs}
    known = []
    for k, c in enumerate(dedup(pr, fs, 'w1'), 1):
        b = byid[c['best']]
        known.append({'k': f'K{k}', 'members': c['members'], 'best': c['best'], 'defect': c['defect'] or b.get('claim'),
                      'file': b.get('file'), 'line': b.get('line'), 'trigger': b.get('trigger')})
    lines = ['# Already reported for this PR by other reviewers (verified separately)', '']
    lines += [f"{x['k']}. {x['file']}:{x['line']} - {str(x['defect'])[:300]} (trigger: {str(x['trigger'])[:200]})" for x in known] or ['none']
    open(f'{pub}/known.md', 'w').write('\n'.join(lines) + '\n')
    jdump(known, f'{d}/known.json')
    return known


ALLOWED = set(SPL['SMOKE']['bugs'] + SPL['SMOKE']['clean'] + SPL['ITER']['bugs'] + SPL['ITER']['clean']) | \
    set(json.load(open(HERE + 'refuter-test.json'))['prs'] if os.path.exists(HERE + 'refuter-test.json') else [])


def review(pr):
    assert pr in DEV, f'{pr} is not a dev PR'
    assert pr in ALLOWED or os.environ.get('MX_GATE') == '1', f'{pr} is not in SMOKE/ITER/REFUTER-TEST (gate runs need MX_GATE=1)'
    assert pr not in NOT_EVIDENCE or TAG, f'{pr} is never evidence: run it with MX_OUT_TAG=insample'
    d = f'{OUT}{pr}'
    os.makedirs(d, exist_ok=True)
    if os.path.exists(f'{d}/INFRA'):   # VALREC F3: a resume starts clean; failed agents are not cached and run again
        os.remove(f'{d}/INFRA')
    t0 = time.time()
    deadline = t0 + PR_WALL_S
    s0d = f'{S0D}{pr}'   # R0 D19: shared S0 (probe, own tests, pub/) for both variants
    os.makedirs(s0d, exist_ok=True)
    s0r = s0(pr, s0d)
    if s0r.get('skipped'):
        summ = {'pr': pr, 'skipped': s0r['skipped'], 'usd': 0, 'audit': [], 'verdicts': [], 'variant': VARIANT, 'prompt_sha': PROMPT_SHA}
        jdump([], f'{d}/unique.json'); jdump([], f'{d}/verdicts.json'); jdump(summ, f'{d}/summary.json')
        print(f'DONE {pr}: skipped ({s0r["skipped"]})', flush=True)
        return summ
    pub = f'{d}/pub'
    if not os.path.exists(f'{d}/.s0-copied'):
        shutil.copytree(f'{s0d}/pub', pub, dirs_exist_ok=True, ignore=shutil.ignore_patterns('map.md'))
        shutil.copy(f'{s0d}/s0.json', f'{d}/s0.json')
        open(f'{d}/.s0-copied', 'w').write(s0d)
    hs = open(f'{pub}/hunks/index.tsv').read().splitlines()[1:]
    hids = [h.split('\t')[0] for h in hs]
    hfile = {h.split('\t')[0]: h.split('\t')[1] for h in hs}
    # S1 mapper (+ R0 D7 lint, c1 only; raw map and removed sentences stay outside /pr)
    reuse_mapper(pr, d, pub)
    m = agent(pr, d, 'mapper', P.MAPPER_SYS, P.mapper_prompt(), pub, deadline=deadline)
    if not os.path.exists(f'{pub}/map.md'):
        raw = (m.get('output') or '(mapper produced no output)')[:20000]
        open(f'{d}/map.raw.md', 'w').write(raw)
        txt, cut = map_lint(raw) if VARIANT != 'v0' else (raw, [])
        jdump({'hits': len(cut), 'removed': cut}, f'{d}/map.lint.json')
        open(f'{pub}/map.md', 'w').write(txt)
    lint = jload(f'{d}/map.lint.json') or {}
    # S2 generators
    life_src = lambda f: not TESTFILE.search(f) and not f.startswith('packages/frontend/') and '/migrations/' not in f   # R0 D5
    added = [l[1:] for h in hids if life_src(hfile[h]) for l in open(f'{pub}/hunks/{h}.patch').read().splitlines()[1:]
             if l.startswith('+') and not l.startswith('+++') and not l[1:].lstrip().startswith(('//', '*', '/*'))]
    L = lenses_for(s0r['files'], s0r, added)
    src_h = [h for h in hids if not TESTFILE.search(hfile[h])] or hids   # CHG1 D13: lenses own non-test hunks
    own_of = lambda role: list(reversed(hids)) if role == 'GEN-2' else hids if (role in ('GEN-1', 'EXEC') or VARIANT == 'v0') else src_h
    jobs = [(role, own_of(role)) for role in L]
    w1 = [j for j in jobs if j[0] in WAVE1] if L1 else jobs   # LOOP1-DECISION 4.4: l1 runs two waves; v0/c1 one
    w2 = [j for j in jobs if j[0] not in WAVE1] if L1 else []

    def run_wave(js):
        if not js:
            return []
        with ThreadPoolExecutor(len(js)) as ex:
            return list(ex.map(lambda j: agent(pr, d, j[0], P.gen_sys(j[0]), P.gen_prompt(j[0], j[1]), pub, deadline=deadline), js))
    known_rebuilt = False
    if w2 and any(not os.path.exists(f'{d}/agents/{j[0]}.json') for j in w1):   # BUILD1-DECISION R4: wave 1 never sees known.md
        for p_ in (f'{pub}/known.md', f'{d}/known.json'):
            if os.path.exists(p_):
                os.remove(p_)
                known_rebuilt = True
    res1 = run_wave(w1)
    check_infra(pr, d)   # VALREC F3: wave 2 never sees a partial known.md
    known_partial = any(r.get('capped') or r.get('infra_fail') for r in res1)
    known = write_known(pr, d, pub, w1, res1) if w2 else []
    res2 = run_wave(w2)
    jobs, res = w1 + w2, res1 + res2
    findings, parse_fail, salvaged, stats = [], [], [], {}
    missing = set(src_h) if L1 else set(hids)   # LOOP1-DECISION 4.5: l1 coverage counts non-test hunks only
    for (role, own), r in zip(jobs, res):
        js = parse_out(d, r, 'findings') or parse_out(d, r, 'ledger')
        if js is None:
            parse_fail.append(role)
            js = {}
        if js.get('_salvaged'):
            salvaged.append(role)
        fs = [f for f in js.get('findings') or [] if isinstance(f, dict)]
        for i, f in enumerate(fs):
            f['id'] = f'{role}-{i}'; f['source'] = role; f['in_lens'] = f.get('in_lens', True)
            findings.append(f)
        stats[role] = agent_stats(r, fs, js)
        if role in ('GEN-1', 'GEN-2'):
            ok, _ = checked_ledger(r, js, set(own), hfile if L1 else None)
            missing -= ok
    ran_fill = False
    if missing:   # coverage ledger: one re-prompt for hunks neither generalist checked
        own = sorted(missing, key=hids.index)
        r = agent(pr, d, 'GEN-fill', P.gen_sys('GEN-1'), P.gen_prompt('GEN-1', own), pub, deadline=deadline)
        ran_fill = True
        js = parse_out(d, r, 'findings') or parse_out(d, r, 'ledger') or {}
        fs = [f for f in js.get('findings') or [] if isinstance(f, dict)]
        for i, f in enumerate(fs):
            f['id'] = f'GEN-fill-{i}'; f['source'] = 'GEN-fill'; f['in_lens'] = True   # R0 D25
            findings.append(f)
        stats['GEN-fill'] = agent_stats(r, fs, js)
        ok, _ = checked_ledger(r, js, set(own), hfile if L1 else None)
        missing -= ok
    v1 = v1b_candidates(pr)
    findings += v1 or []
    jdump({'findings': findings, 'unchecked_hunks': sorted(missing, key=hids.index), 'lenses': L, 'v1b_available': v1 is not None,
           'parse_fail': parse_fail, 'salvaged': salvaged}, f'{d}/candidates.json')
    # S3 dedup (tool-less worker call; job name keyed by variant + finding set)
    byid = {f['id']: f for f in findings}
    norm = dedup(pr, findings)
    fam = lambda s: 'lens' if s.startswith('L-') or s == 'EXEC' else 'GEN-1' if s == 'GEN-fill' else s
    uniq = []
    for c in norm:
        best = byid[c['best']]
        uniq.append({**best, 'members': c['members'], 'families': sorted({fam(byid[x]['source']) for x in c['members']}),
                     'best': c['best'], 'defect': c['defect']})
    hkey = lambda f: hashlib.sha1((f['id'] + '|' + str(f.get('claim'))).encode()).hexdigest()[:10]
    for u in uniq:   # R0 D18: generator members rank; v1b only if the cluster has no generator member
        gm = [x for x in u['members'] if byid[x]['source'] != 'v1b']
        u['rank_fl'] = max(fl(byid[x].get('fix_likelihood')) for x in (gm or u['members']))
        u['roles'] = sorted({byid[x]['source'] for x in u['members']})
    if VARIANT == 'v0':
        uniq.sort(key=lambda f: (-len(f['families']), -fl(f.get('fix_likelihood')), hkey(f)))
    else:   # CHG1 D11: agreement only as tie-break
        uniq.sort(key=lambda f: (-f['rank_fl'], -len(f['families']), hkey(f)))
    jdump(uniq, f'{d}/unique.json')
    # S4 refuters (top MAX_REFUTE), blind to MAP and other findings; s0.md (code facts) included
    rpub = f'{d}/pub-refuter'
    if not os.path.exists(f'{rpub}/.ok'):
        shutil.rmtree(rpub, ignore_errors=True)
        os.makedirs(rpub)
        for fn in ('pr.md', 'files.txt', 'diff.patch', 's0.md'):
            shutil.copy(f'{pub}/{fn}', rpub)
        shutil.copytree(f'{pub}/hunks', f'{rpub}/hunks')
        open(f'{rpub}/.ok', 'w').write('ok')

    def ref(f):
        role = f'refuter-{hkey(f)}'
        r = agent(pr, d, role, P.REFUTER_SYS, P.refuter_prompt(f), rpub, deadline=deadline)
        v = parse_out(d, r, 'verdict') or {}
        v.update({'cand': f['id'], 'role': role, 'audit': r.get('audit'), 'capped': r.get('capped'), 'parsed': bool(v.get('verdict'))})
        return v
    with ThreadPoolExecutor(4) as ex:
        verdicts = list(ex.map(ref, uniq[:MAX_REFUTE]))
    for v in verdicts:   # harness re-run of execution evidence (twice, outside the agent)
        if v.get('verdict') == 'CONFIRMED_BY_EXECUTION':
            v['rerun'] = rerun(pr, d, v)
    jdump(verdicts, f'{d}/verdicts.json')
    allr = [jload(f) or {} for f in agent_files(d)]
    summ = {'pr': pr, 'usd': round(spent(d), 2), 'secs': round(time.time() - t0), 'lenses': L, 'n_candidates': len(findings), 'n_unique': len(uniq),
            'verdicts': [v.get('verdict') for v in verdicts], 'audit': sorted({a for r in allr for a in r.get('audit') or []}),
            'agent_errors': sorted(r.get('role') for r in allr if r.get('is_error')),
            'capped_agents': sorted(r.get('role') for r in list(res) + verdicts if r.get('capped')),
            'capped': sorted({v.get('capped') for v in verdicts if v.get('capped')} | {r.get('capped') for r in res if r.get('capped')} |
            ({'wall'} if time.time() > deadline else set())), 'parse_fail': parse_fail, 'salvaged': salvaged,
            'unchecked_hunks': sorted(missing, key=hids.index), 'models': sorted({m for r in allr for m in r.get('models') or []})}
    gen = [f for f in findings if f['source'] != 'v1b']
    sizes = [len(c['members']) for c in uniq]
    sizes_gen = [sum(byid[x]['source'] != 'v1b' for x in c['members']) for c in uniq]
    groles = lambda c: [x for x in c['roles'] if x != 'v1b']
    alive = {v['cand'] for v in verdicts if v.get('verdict') in ('UNREFUTED', 'CONFIRMED_BY_EXECUTION')
             and dget(v, 'trigger').get('shown') is True}
    n_gen_agents = len(jobs) + ran_fill
    summ.update({'variant': VARIANT, 'out_tag': TAG, 'prompt_sha': PROMPT_SHA, 'run_sha': RUN_SHA, 'n_candidates_gen': len(gen),
                 'largest_cluster_share': round(max(sizes, default=0) / max(1, len(findings)), 3),
                 'largest_cluster_share_gen': round(max(sizes_gen, default=0) / max(1, len(gen)), 3),
                 'n_unique_gen': sum(s > 0 for s in sizes_gen), 'n_cut': max(0, len(uniq) - MAX_REFUTE),
                 'cut_ids': [c['id'] for c in uniq[MAX_REFUTE:]],
                 ('sent_to_refuter_ids' if L1 else 'refuted_ids'): [c['id'] for c in uniq[:MAX_REFUTE]],
                 'sole_source': {r: [c['id'] for c in uniq if c['roles'] == [r]] for r in sorted({x for c in uniq for x in c['roles']})},
                 'n_gen_agents': n_gen_agents,
                 'top_cluster_agent_share': round(max((len(groles(c)) for c in uniq), default=0) / max(1, n_gen_agents), 3),   # R0 D9
                 'n_sole_source_alive': sum(1 for c in uniq if len(groles(c)) == 1 and c['id'] in alive),
                 'n_refuter_capped': sum(1 for v in verdicts if v.get('capped')),
                 'map_lint_hits': lint.get('hits', 0), 'n_off_lens_note': 'self-labelled, unreliable',
                 'agents': stats})
    # LOOP1-DECISION 4.7: extra summary fields (logged for every variant; only l1 has waves and known.md)
    mapper_usd = ((jload(f'{d}/agents/mapper.json') or {}).get('usage') or {}).get('usd') or 0
    reused = os.path.exists(f'{d}/.mapper-from')
    w1roles, w2roles = {j[0] for j in w1}, {j[0] for j in w2}
    w2f = [f for f in findings if f['source'] in w2roles]
    cl_of = {x: c for c in uniq for x in c['members']}
    w2dup = [f for f in w2f if any(byid[x]['source'] in w1roles for x in cl_of[f['id']]['members'])] if w2 else []
    lens_agents = [j[0] for j in jobs if j[0].startswith('L-')]
    summ.update({'mapper_sha': MAPPER_SHA, 'mapper_reused': reused, 'usd_new': round(summ['usd'] - (mapper_usd if reused else 0), 2),
                 'waves': {'w1': [j[0] for j in w1], 'w2': [j[0] for j in w2]}, 'n_known': len(known),
                 'known_partial': known_partial, 'known_rebuilt': known_rebuilt,
                 'n_w2_findings': len(w2f), 'n_w2_dup_known': len(w2dup), 'n_w2_new': len(w2f) - len(w2dup),
                 'top_cluster_agent_share_lens': round(max((sum(x.startswith('L-') for x in c['roles']) for c in uniq), default=0) /
                                                       max(1, len(lens_agents)), 3)})
    check_infra(pr, d)   # VALREC F3: no summary.json for an incomplete PR
    jdump(summ, f'{d}/summary.json')
    print(f'DONE {pr}: {json.dumps(summ)}', flush=True)
    return summ


def rerun(pr, d, v):
    """CONFIRMED_BY_EXECUTION counts only if the stored test reproduces twice outside the agent: the test ran and an assertion failed
    on /repo; for a regression the same files pass on /base; for a new feature /base must NOT fail with the same assertion lines
    (that would show the behaviour existed before the PR: 'pre_existing', R0-DECISION D8). Only test files the agent wrote are
    replayed (never source edits). pr_quote_found is logged only."""
    ex = dget(v, 'exec')
    tp, cmd = str(ex.get('test_file') or ''), str(ex.get('cmd') or '')
    m = re.match(r'^/(repo|base)/(.+)$', os.path.normpath(tp))
    if not m or '..' in m.group(2).split('/') or '/scratch' in cmd:
        return {'ok': False, 'why': f'bad test path or command: {tp} | {cmd[:120]}'}
    keep = f"{d}/keep/{v['role']}/tree-diff"
    files = {}
    for side in ('repo', 'base'):
        root = f'{keep}/{side}'
        for dp, _, fn in os.walk(root) if os.path.isdir(root) else []:
            for f in fn:
                rel = os.path.relpath(os.path.join(dp, f), root)
                if TESTFILE.search(rel):
                    files.setdefault(rel, open(os.path.join(dp, f), errors='replace').read())
    if m.group(2) not in files:
        return {'ok': False, 'why': f'test file {tp} not found among files the agent wrote'}
    cmd2 = re.sub(r'(?<![\w.-])/base(?=/|\s|$)', '/repo', cmd)
    res = []
    for _ in range(2):
        r1, o1 = run_in_tree(f'{SB.MX}{pr}/repo', cmd2, extra=files)
        r2, o2 = run_in_tree(f'{SB.MX}{pr}/base', cmd2, extra=files)
        s1, s2 = fail_sig(o1), fail_sig(o2)
        res.append({'repo': classify(r1, o1), 'base': classify(r2, o2), 'base_ran_ok': tests_ran_ok(o2),
                    'same_failure_on_base': bool(s1) and set(s1) <= set(s2), 'repo_sig': s1[:5], 'base_sig': s2[:5],   # FIXCHECK P2
                    'repo_tail': o1[-600:], 'base_tail': o2[-600:]})
    reg = ex.get('kind', 'regression') == 'regression'
    repro = all(x['repo'] == 'assertion' for x in res)
    if reg:
        ok = repro and all(x['base'] == 'pass' and x['base_ran_ok'] for x in res)
        why = None if ok else 'did not reproduce as a regression'
    else:
        pre = any(x['same_failure_on_base'] for x in res)
        nosig = repro and not all(x['repo_sig'] for x in res)   # FIXCHECK C2: never pass silently without a signature
        ok = repro and not pre and not nosig
        why = None if ok else ('pre_existing: /base fails with the same assertion' if pre else 'no failure signature' if nosig else 'did not reproduce')
    norm = lambda s: re.sub(r'\s+', ' ', s).strip()
    q = norm(str(dget(v, 'intent').get('pr_quote') or ''))
    src = norm(open(f'{d}/pub/pr.md').read() + open(f'{d}/pub/diff.patch').read())
    # LOOP1-DECISION 4.6: log whether the refuter's oracle_source quote occurs in pr.md/diff.patch or the cited /repo file (log only)
    osrc = dget(ex, 'oracle_source')
    oq, of = norm(str(osrc.get('quote') or '')), str(osrc.get('file') or '')
    txt = src
    if of.startswith('/repo/') and '..' not in of.split('/'):
        fp = f'{SB.MX}{pr}/repo/{of[6:]}'
        if os.path.isfile(fp) and os.path.getsize(fp) < 2_000_000:
            txt += norm(open(fp, errors='replace').read())
    oracle_found = len(oq) >= 20 and oq[:80] in txt
    return {'ok': ok, 'why': why, 'kind': 'regression' if reg else 'new_feature', 'pr_quote_found': bool(q) and q[:80] in src,
            'oracle_found': oracle_found, 'runs': res}


def safe_review(pr):
    try:
        return review(pr)
    except Exception:
        d = f'{OUT}{pr}'
        os.makedirs(d, exist_ok=True)
        open(f'{d}/FAILED', 'w').write(traceback.format_exc())
        print(f'FAILED {pr}: {traceback.format_exc()[-500:]}', flush=True)


if __name__ == '__main__':
    args = sys.argv[1:]
    par = 1
    if '--parallel' in args:
        i = args.index('--parallel')
        par = int(args[i + 1])
        del args[i:i + 2]
    with ThreadPoolExecutor(par) as ex:
        list(ex.map(safe_review, args))
    if QUOTA_STOP.is_set():   # VALREC F3
        print('QUOTA STOP', flush=True)
        sys.exit(3)
