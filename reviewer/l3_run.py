"""l3 runner (review/L3-SPEC.md draft 1 + "Draft 2: decisions" D1-D8; build step B1). New file 2026-10-18.
It changes no frozen file (run.py, sandbox.py, prompts_*.py, fa_verify.py, judge_step5.py, single_agent.py). It imports
run.py helpers (trees, S0, test containers, parse helpers), sandbox.run_agent (one agent container), l3_dossier.py,
l3_audit.py (per-agent void) and fa_verify.py (harness replay only; NOT the frozen verifier prompt).

Stages (each stage stores its output; --from-stage re-runs that stage and the later ones from the stored earlier ones):
  P0 facts ($0): S0 (copy of out-s0-step5/<pr>, else run.s0), dossier (l3_dossier), surface lenses (max 2), package slices
     (max 3), runner.md, added-line map.
  P1 generators: GEN (one per slice), READERS, lenses on Opus; TEST-FIRST, DELETED on Sonnet (D2). Max 3 ideas each (D1).
     Ideas: "When <trigger>, <wrong outcome> instead of <expected>" + changed line + impact. Per-agent audit (l3_audit);
     a void agent is re-run once (D8); a void re-run loses its ideas (state VOID).
  P2 exact-duplicate merge (D3: same file, same changed line, same normalized trigger) + code score (D1). $0.
  P3 provers (D4): Sonnet with the dossier context and the NEW l3 prover prompt, in score order. Harness replay
     (fa_verify.replay_merge: 2 runs per side, 3rd on disagreement). Opus retry only on harness/setup errors (D4).
     Test gate D5 by code. Ideas not reached under the cap: OPEN-BUDGET (never refuted).
  P4 tracer (D7, Opus): only ideas that no test could reach (setup error after the retry, no test file). Never for
     TESTED-PASS. Score order, max 2 tracer calls, stop at the first valid trace. Code checks: quotes exist (normalized
     whitespace, +-3 lines), one step on an added line, step 1 is an entry point in non-test code and not the changed line.
     The tracer has no close path.
  P5 show (code): (a) reproduced ideas that pass gate D5 and impact gate D6; one alert per root cause (same file, line
     within 3); (b) at most 1 traced alert per PR, best code score. Output alerts.json = [{file, line, problem, evidence,
     impact, fix, iid, score}].
Budget: per PR hard cap $10 (reservation of each agent's max budget before it starts); generators up to $8; provers and
retries up to $10 - $1.2 (tracer reserve); tracer up to $10. Spend order: generators, Sonnet provers, Opus retries, tracer.
Total cap for all out-l3-* runs: $300 (B2-B5). Quota: no new PR at W >= 0.78; pause at H >= 0.55 (paid runs only).
Subscription only: the script refuses to start if any ANTHROPIC_* variable is set. Model calls need --go.
    python3 l3_run.py dry-run [--prs a,b]                      -> $0: P0 + prompt assembly for 2 practice PRs, no model call
    python3 l3_run.py draw --seed S                            -> $0: l3-draw.json (tune 12+6, hold 11+4, smoke 2 from tune)
    python3 l3_run.py run --tag T (--prs a,b | --set smoke|tune|hold) [--from-stage P3] [--parallel N] [--go]
    python3 l3_run.py status --tag T                           -> $0: per-PR summary lines
    python3 l3_run.py estimate                                 -> $0: cost per PR from stored usage logs
    python3 tests_l3.py                                        -> unit tests of the code gates ($0)"""
import glob, hashlib, json, os, re, shlex, shutil, subprocess, sys, threading, time, traceback
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
_bad = sorted(k for k in os.environ if k.startswith('ANTHROPIC_'))
if _bad:
    raise SystemExit(f'l3_run.py: subscription only; unset {_bad}')
assert os.environ.get('MX_VARIANT', 'l1') == 'l1', 'l3_run.py imports run.py with MX_VARIANT=l1 (or unset)'
os.environ['MX_VARIANT'] = 'l1'
os.environ.pop('MX_OUT_TAG', None)
sys.path.insert(0, HERE)
_CWD = os.getcwd()
import run as R            # noqa: E402  (frozen; helpers only)
os.chdir(_CWD)
import fa_verify as FV     # noqa: E402  (frozen; replay_merge, written_tests, norm_output only)
import l3_dossier as DS    # noqa: E402
import l3_audit as A       # noqa: E402
import prompts_l3 as P     # noqa: E402
SB = R.SB

MODELS = {'opus': 'claude-opus-5-5', 'sonnet': 'claude-sonnet-5-5'}
ROLE_MODEL = {'GEN': 'opus', 'READERS': 'opus', 'LENS': 'opus', 'TEST-FIRST': 'sonnet', 'DELETED': 'sonnet'}   # D2
STAGES = ('P0', 'P1', 'P2', 'P3', 'P4', 'P5')
CAP_PR, TRACER_RESERVE, TOTAL_CAP = 10.0, 1.2, 300.0   # D1 hard cap $10; spec B2-B5 cap $300
# FIX-S1 (smoke 2026-10-18, 34041: generators spent $6.05 of $10, provers then ran out): the generator stage gets at most
# GEN_SHARE of the PR cap. When the sum of the generator caps of a PR is larger, each generator cap is scaled down by the
# same factor. Slice generators write at most MAX_IDEAS_SLICE ideas.
GEN_SHARE = 0.5
GEN_PHASE_CAP = CAP_PR * GEN_SHARE
USD = {'gen_opus': 1.6, 'gen_opus_slice': 1.2, 'gen_sonnet': 0.8, 'prover_sonnet': 0.6, 'prover_opus': 1.2, 'tracer': 1.2,
       'intent': 0.3, 'dup': 0.15}
# FIX-S2: a reservation that does not fit, when no other agent of the PR is in flight, gets the rest of the cap if the rest
# is at least MIN_GRANT x the agent cap (the agent then runs with that smaller budget). Before, it failed (OPEN-BUDGET) also
# when the real spend of a Sonnet prover ($0.15) was far below its cap ($0.6).
MIN_GRANT = 0.4
TURNS = {'gen': 50, 'prover': 40, 'tracer': 40, 'intent': 4, 'dup': 2}
MAX_IDEAS, MAX_LENSES, MAX_SLICES, SLICE_LINES = P.MAX_IDEAS, 2, 3, 500   # D1
TRACE_CALLS, TRACE_SHOW, PROVER_PAR = 2, 1, 3                              # D7
W_STOP, H_PAUSE, PR_WALL_S = 0.78, 0.55, 4 * 3600
S0_STEP5 = HERE + 'out-s0-step5/'
DRAW_F = HERE + 'l3-draw.json'
GO = {'on': False}
FROM = {}   # pr dir -> index of the first stage to re-run (agent caches of those stages may be replaced)
_lock = threading.Lock()

# surface -> lens (dossier surfaces are in risk order); weights for the code score
LENS_OF = {'scope': 'SCOPE', 'migration': 'MIGRATION', 'node-version': 'NODE-VERSION', 'dto': 'DTO', 'backend-api': 'DTO',
           'run-mode': 'RUN-MODE', 'expression': 'EXPRESSION', 'fe-state': 'FE-STATE', 'execution-engine': 'STORED-DATA',
           'config': 'STORED-DATA'}
SURFACE_W = {'scope': 15, 'migration': 12, 'node-version': 10, 'dto': 10, 'backend-api': 8, 'run-mode': 8, 'expression': 8,
             'execution-engine': 8, 'config': 5, 'fe-state': 5, 'frontend': 3, 'packaging': 5}
# D6 path rules (code): these paths give dev-tooling or text-only alerts, which are not shown
# L3-CODE-REV B1: tooling rules apply only outside source folders (src/, nodes/, credentials/). Product code can live in
# folders named tools/ or bin/ and in files named *.config.ts (runtime configuration classes); those are not tooling.
# Text rule: only locale data files (json/yaml), not code in an i18n package.
_NOSRC = r'^(?!.*/(?:src|nodes|credentials)/)'
TEXT_PATH = re.compile(r'(^|/)(locales?|i18n)/(.*/)?[^/]+\.(json|ya?ml)$|\.(md|mdx|txt)$|^docs/')
TOOL_PATH = re.compile(r'^(scripts|tools|\.github|\.circleci|\.devcontainer)/|^packages/testing/|(^|/)(cypress|e2e|playwright)/|'
                       r'(^|/)(test-utils|testing-utils|__mocks__|__fixtures__)/|' + _NOSRC + r'(.*/)?scripts/|' +
                       _NOSRC + r'(.*/)?[\w.-]+\.config\.[cm]?[jt]s$|' + _NOSRC +
                       r'(.*/)?(eslint|prettier|vite|vitest|jest|playwright|turbo|biome|lint-staged|tsconfig)[\w.-]*\.([cm]?[jt]s|json)$')
SHOW_IMPACT = ('user-facing', 'data', 'security', 'build-env (test replayed)')
# R4c (fix round 4): the tooling path rule has two parts. Test-support code (test packages, e2e, mocks, fixtures, test
# files) is always dev-tooling. Build and environment code (scripts, CI, dev container, build/tool config) ships or
# runs for every developer; a regression test that fails on /repo and passes on /base there shows a real defect, so it
# overrides the path guess. Ideas there without such a test stay hidden.
TEST_SUPPORT = re.compile(r'^packages/testing/|(^|/)(cypress|e2e|playwright)/|(^|/)(test-utils|testing-utils|__mocks__|__fixtures__)/|'
                          r'(^|/)(vitest|jest|playwright)[\w.-]*\.([cm]?[jt]s|json)$')
# D5: the assertion library itself reports a misuse (a broken test, not a wrong outcome)
MISUSE = re.compile(r'Matcher error|is invalid for this assertion|must be a mock or spy|value must be a (mock|spy|function|promise)|'
                    r'expect\.assertions\(|Invalid Chai property|toHaveBeenCalled\w*\(\) .* not a mock', re.I)
IMPORT_RX = re.compile(r'''(?:^|[\s;(])(?:import\s+(type\s+)?(?:[\w*{}\s,$]+?\s+from\s+)?|export\s+(type\s+)?[^'"]*?\s+from\s+|'''
                       r'''require\(\s*|import\(\s*|(?:vi|jest)\.(?:importActual|requireActual)\s*(?:<[^>]*>)?\(\s*)['"]([^'"]+)['"]''', re.M)
MOCK_RX = re.compile(r'''(?:vi|jest)\.(?:mock|doMock|unstable_mockModule)\(\s*(?:import\(\s*)?['"]([^'"]+)['"]''')
SPY_RX = re.compile(r'''(?:vi|jest)\.spyOn\(\s*[^,]+,\s*['"]([\w$]+)['"]\s*(?:,\s*['"]\w+['"]\s*)?\)\s*\.\s*mock'''
                    r'''(?:Implementation|ReturnValue|ResolvedValue|RejectedValue)''')
EXTS = ('.ts', '.tsx', '.js', '.mjs', '.cjs', '.vue', '.mts', '.cts')
TRIVIAL_LIT = {'true', 'false', 'null', 'undefined', '[]', '{}', '""', "''", '0', '1', '-1', 'NaN', '[Function anonymous]'}


# ---------------- small helpers ----------------
jload, jdump = R.jload, R.jdump
norm = lambda s: re.sub(r'\s+', ' ', str(s or '')).strip()
sha = lambda s: hashlib.sha256(s.encode()).hexdigest()


def stage_idx(st):
    return STAGES.index(st)


def the_set():
    s = jload(HERE + 'step5-set.json')
    assert s, 'step5-set.json missing'
    return s


def practice_prs():
    s = the_set()
    return list(s['bugs']), [c['pr'] for c in s['clean']]


def patch_run():
    """The 33 practice PRs (step5-set.json) are not in splits.json DEV; add their shas (as judge_step5.fa_patch and
    l3_prove.fv do). The new set is never added."""
    s = the_set()
    for pr, b in s['bugs'].items():
        assert R.SPL['sha'].get(pr, b['sha']) == b['sha']
        R.SPL['sha'][pr] = b['sha']; R.DEV.add(pr); R.ALLOWED.add(pr)
    for c in s['clean']:
        assert R.SPL['sha'].get(c['pr'], c['sha']) == c['sha']
        R.SPL['sha'][c['pr']] = c['sha']; R.DEV.add(c['pr']); R.ALLOWED.add(c['pr'])


def out_dir(tag):
    assert re.fullmatch(r'[a-z0-9]+', tag), 'tag: [a-z0-9]+'
    return HERE + f'out-l3-{tag}/'


# ---------------- quote checks (D5 contract, D7 trace) ----------------
def read_lines(path):
    try:
        if os.path.getsize(path) > 3_000_000:
            return None
        return open(path, encoding='utf-8', errors='replace').read().splitlines()
    except OSError:
        return None


def quote_at(lines, line, quote, win=3, min_len=8):
    """Line number (1-based) where the quote starts, searched at line +- win; whitespace normalized. None if not found.
    line None/0 -> search the whole file. A quote may span several lines."""
    q = norm(quote)
    if lines is None or len(q) < min_len:
        return None
    k = max(1, str(quote).strip().count('\n') + 1)
    try:
        ln = int(line)
    except (TypeError, ValueError):
        ln = 0
    rng = range(max(0, ln - 1 - win), min(len(lines), ln + win)) if ln > 0 else range(len(lines))
    order = sorted(rng, key=lambda i: abs(i - (ln - 1))) if ln > 0 else list(rng)
    for span in (k, k + 1):   # exact span first, nearest line first; span k+1 allows a quote that wraps one line
        for i in order:
            if q in norm(' '.join(lines[i:i + span])):
                return i + 1
    return None


def parse_where(where):
    """'/repo/a/b.ts:12' -> ('repo', 'a/b.ts', 12); 'pr.md' -> ('pr', None, None)."""
    w = str(where or '').strip()
    if w.lower().startswith(('pr.md', '/pr/pr.md')):
        return 'pr', None, None
    m = re.match(r'^/?(repo|base)/([^:\s]+?)(?::(\d+))?(?:[-:]\d+)?$', w)
    if not m or '..' in m.group(2).split('/'):
        return None, None, None
    return m.group(1), m.group(2), int(m.group(3)) if m.group(3) else None


def contract_ok(contract, trees, prmd, diff):
    """D5: the prover states why the old outcome is a contract, with a quote that code finds at the cited place
    (or in pr.md / the diff). Returns (ok, why)."""
    c = contract if isinstance(contract, dict) else {}
    if not norm(c.get('why')) or not norm(c.get('quote')):
        return False, 'contract: no reason or no quote'
    q = norm(c['quote'])
    if len(q) < 12:
        return False, 'contract: quote too short'
    side, rel, line = parse_where(c.get('where'))
    if side == 'pr':
        return (True, None) if q in norm(prmd) else (False, 'contract: quote not in pr.md')
    if side in ('repo', 'base'):
        if quote_at(read_lines(f'{trees[side]}/{rel}'), line, c['quote'], win=3 if line else 0, min_len=12):
            return True, None
        if line and quote_at(read_lines(f'{trees[side]}/{rel}'), None, c['quote'], min_len=12):
            return True, None   # the quote exists in the cited file at another line
    if q in norm(prmd) or q in norm(diff):
        return True, None
    return False, 'contract: quote not found at the cited place'


# ---------------- diff facts ----------------
def added_lines(diff_text):
    """{file: sorted list of new-side line numbers of '+' lines}"""
    out = {}
    for f in DS.parse_diff(diff_text):
        if f['status'] == 'D':
            continue
        out[f['file']] = sorted({n for h in f['hunks'] for n, _ in h['plus']})
    return out


def pr_test_added_lines(diff_text):
    return [t for f in DS.parse_diff(diff_text) if DS.TESTFILE.search(f['file']) for h in f['hunks'] for _, t in h['plus']]


def on_added(added, file, line, tol=0):
    try:
        ln = int(line)
    except (TypeError, ValueError):
        return False
    s = added.get(file) or []
    return any(abs(ln - x) <= tol for x in s)


# ---------------- P0 ----------------
def choose_lenses(dossier):
    """Max 2 surface lenses, in the dossier's risk order; 'tests-only' surfaces do not count."""
    out = []
    for s in dossier.get('surfaces') or []:
        if s.get('strength') == 'tests-only':
            continue
        lens = LENS_OF.get(s['surface'])
        if lens and lens not in out:
            out.append(lens)
        if len(out) >= MAX_LENSES:
            break
    return out


def make_slices(dossier, tree):
    """Package slices for large PRs (D1: max 3). Only when changed non-test source lines > SLICE_LINES and the files span
    more than one unit. Unit = package; a package with more than 2 x SLICE_LINES changed lines is split by its next two path
    parts. Units go to 3 slices by size (largest unit first, into the smallest slice), so the slices are balanced."""
    src = [f for f in dossier.get('files') or [] if f.get('reviewable') and not f.get('test') and f.get('status') != 'D'
           and re.search(r'\.(ts|tsx|js|mjs|cjs|vue|json|ya?ml|sql|sh)$', f['file'])]
    n = lambda fs: sum(f['add'] + f['del'] for f in fs)
    if n(src) <= SLICE_LINES:
        return []
    by = {}
    for f in src:
        by.setdefault(R.pkg_of(tree, f['file']) or '(root)', []).append(f)
    units = {}
    for pd, fs in by.items():
        if n(fs) <= 2 * SLICE_LINES or pd == '(root)':
            units[pd] = fs
            continue
        for depth in range(1, 6):   # the first folder depth below src/ whose largest folder is small enough
            u = {}
            for f in fs:
                rest = f['file'][len(pd) + 1:].split('/')
                rest = rest[1:] if rest[0] in ('src', 'lib') else rest
                u.setdefault(pd + '/' + '/'.join(rest[:min(depth, len(rest) - 1)]), []).append(f)
            if max(n(x) for x in u.values()) <= 2 * SLICE_LINES:
                break
        units.update(u)
    if len(units) < 2:
        return []
    bins = [[] for _ in range(min(MAX_SLICES, len(units)))]
    for u in sorted(units, key=lambda u: (-n(units[u]), u)):
        min(bins, key=lambda b: (n(b), len(b))).extend(units[u])
    bins = [b for b in bins if b]
    while len(bins) > 1 and min(n(b) for b in bins) < SLICE_LINES // 5:   # a tiny slice is not worth an own generator
        bins.sort(key=n)
        bins[1].extend(bins.pop(0))
    if len(bins) < 2:
        return []
    return [[f['file'] for f in b] for b in sorted(bins, key=lambda b: -n(b))]


# FIX-S3 (smoke 2026-10-18, 34041): frontend component tests ended in a load error in the harness ("Failed to load PostCSS
# config ... Cannot find module 'autoprefixer'"). The package's postcss config names a plugin that the package does not
# declare; pnpm (hoist=true) put it only in node_modules/.pnpm/node_modules, which Node does not search. The provers saw
# the same error and set NODE_PATH themselves; the harness command did not, so every replay failed (SETUP). General rule:
# if a package's PostCSS config names a plugin that Node cannot resolve from the package directory but that pnpm hoisted,
# the l3 test command of that package (runner.md and the l3 harness replay) gets NODE_PATH=<the pnpm hoist folder>.
# NODE_PATH is only a fallback after the normal lookup, so tests that load today load the same way. The frozen
# fa_verify.harness_cmd is not changed; l3 installs a wrapper in its own process only (install_harness_env, from review()).
POSTCSS_CFG = ('postcss.config.cjs', 'postcss.config.js', 'postcss.config.mjs', 'postcss.config.ts', '.postcssrc.json', '.postcssrc')
PNPM_HOIST = 'node_modules/.pnpm/node_modules'
ENV_VERSION = 'env-r4'   # part of the replay cache key; a new harness environment never reuses an old replay (s3, t1, r4)
_FV_HARNESS = FV.harness_cmd
_envcache = {}


def postcss_plugins(text):
    t = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    t = re.sub(r'(^|\s)//[^\n]*', r'\1', t)
    names = set(re.findall(r'''require\(\s*['"]([@\w./-]+)['"]\s*\)''', t))
    m = re.search(r'plugins\s*:\s*\{', t)
    if m:   # object form: plugins: { name: {...}, 'scoped/name': {} }; top-level keys only
        depth, i, body = 1, m.end(), []
        while i < len(t) and depth:
            c = t[i]
            depth += (c == '{') - (c == '}')
            body.append(c if depth == 1 else ' ' if c not in '{}' else '')
            i += 1
        names |= set(re.findall(r'''(?:^|[,{\s])['"]?([@\w][@\w./-]*)['"]?\s*:''', ''.join(body)))
    m = re.search(r'plugins\s*:\s*\[(.*?)\]', t, re.S)
    if m:
        names |= set(re.findall(r'''['"]([@\w][@\w./-]*)['"]''', m.group(1)))
    return sorted(n for n in names if not n.startswith('.'))


def resolvable(tree, pkgdir, name):
    d = f'{tree}/{pkgdir}'.rstrip('/')
    while True:
        if os.path.exists(f'{d}/node_modules/{name}'):
            return True
        if os.path.normpath(d) == os.path.normpath(tree) or '/' not in d:
            return False
        d = os.path.dirname(d)


def env_prefix(tree, pkgdir):
    """FIX-S3: 'NODE_PATH=/repo/<hoist> ' if a PostCSS plugin of the package resolves only through the pnpm hoist folder."""
    k = (tree, pkgdir)
    if k not in _envcache:
        miss = []
        for c in POSTCSS_CFG:
            p = f'{tree}/{pkgdir}/{c}'
            if os.path.isfile(p):
                for n in postcss_plugins(open(p, errors='replace').read()):
                    if not resolvable(tree, pkgdir, n) and os.path.exists(f'{tree}/{PNPM_HOIST}/{n}'):
                        miss.append(n)
        _envcache[k] = (f'NODE_PATH=/repo/{PNPM_HOIST} ' if miss else '', miss)
    return _envcache[k][0]


def with_env(cmd, prefix):
    """'cd /repo/x && A=1 runner' -> 'cd /repo/x && NODE_PATH=... A=1 runner'."""
    if not cmd or not prefix or prefix.strip() in cmd:
        return cmd
    i = cmd.find(' && ')
    return cmd[:i + 4] + prefix + cmd[i + 4:] if i >= 0 else prefix + cmd


def l3_harness_cmd(tree, rel):
    if any(part.startswith('-') for part in rel.split('/')):
        return None
    if SH_TEST.search(rel):
        return script_cmd(rel)   # R4a (code rev H3): a shell test runs with bash, also inside a jest/vitest package
    cmd = _FV_HARNESS(tree, rel)
    if not cmd:
        return script_cmd(rel)   # R4a
    pd = R.pkg_of(tree, rel) if cmd else None
    return with_env(cmd, env_prefix(tree, pd)) if pd else cmd


# FIX-T1 (tune run 2026-10-18, 34131: 8 ideas, 33668: 5 ideas ended SETUP). run.classify looks for load-error words
# ("Cannot find module", "is not a function", "Failed to load") in the WHOLE output before it looks for an assertion. When
# the wrong outcome of the bug is such a message (an error text that a test asserts, or a TypeError thrown by product
# code), a test that ran and failed is labelled load_error, and the prover result is lost. General rule: if the runner
# summary says that tests ran and at least one failed ("Tests  N failed"), the run is a test failure ('assertion');
# a file that did not load has no such line ("Tests  no tests" / "0 total"). Else the frozen rule applies unchanged.
# l3 process only (install_harness_env); the frozen verifier in judge_l3 keeps run.classify.
TESTS_FAILED = re.compile(r'^\s*Tests:?\s+(?:\d+ \w+ \|\s+)?\d+ failed', re.M)


def classify_l3(rc, out):
    c = l3_classify_script(rc, out)   # R4a
    if c:
        return c
    if rc not in (0, 124) and TESTS_FAILED.search(out):
        return 'assertion'
    return R.classify(rc, out)


def l3_one_run(repo_tree, base_tree, cmd, files):
    """fa_verify.one_run with classify_l3 (same fields)."""
    r1, o1 = R.run_in_tree(repo_tree, cmd, extra=files)
    s1 = l3_fa_sig(o1)
    x = {'repo': classify_l3(r1, o1), 'repo_sig': l3_sig8(o1), 'repo_tail': o1[-600:]}
    if base_tree:
        r2, o2 = R.run_in_tree(base_tree, cmd, extra=files)
        s2 = l3_fa_sig(o2)
        x.update({'base': classify_l3(r2, o2), 'base_ran_ok': l3_tests_ran_ok(o2), 'same_failure_on_base': bool(s1) and set(s1) <= set(s2),
                  'base_sig': l3_sig8(o2), 'base_tail': o2[-600:]})
    return x


# R4a (fix round 4): shell and node:test runners, l3 process only (install_harness_env). The frozen harness knows only the
# vitest/jest package runners, so a test of a shell script or of plain Node code had no runner (SETUP). Test contract
# (runner.md): a shell test is a bash file named test-*.sh or *.test.sh; it prints "L3-ASSERT: <expected> / <got>" and
# exits 1 on a wrong outcome, and prints "L3-PASS: <name>" on success. A node:test file (*.test.mjs|cjs|js) runs with
# `node --test`; its TAP lines decide. Outcome rules are explicit: no marker = not a test failure (other_error).
L3_TESTFILE = re.compile(R.TESTFILE.pattern + r'|(^|/)test-[\w.-]+\.sh$|[\w.-]+[._]test\.sh$')
SH_TEST = re.compile(r'(^|/)test-[\w.-]+\.sh$|[\w.-]+[._]test\.sh$')
NODE_TEST = re.compile(r'\.test\.[cm]?js$')
SH_ASSERT = re.compile(r'^L3-ASSERT: (.+)$', re.M)
# code rev M3: a missing command or network in the sandbox is an environment error, not a wrong outcome of the script
SH_ENVERR = re.compile(r'command not found|Could not resolve host|Network is unreachable|Temporary failure in name resolution|'
                       r'Failed to connect|Connection refused|permission denied', re.I)
TAP_FAIL = re.compile(r'^# fail [1-9]', re.M)
TAP_PASS = re.compile(r'^# pass [1-9]', re.M)
TAP_SIG = re.compile(r'^\s*(?:expected|actual|error|code): .+$|^not ok \d+ - .+$', re.M)


def l3_written_tests(keep_root):
    """fa_verify.written_tests with L3_TESTFILE (R4a: also shell test names)."""
    files = {}
    for side in ('repo', 'base'):
        root = f'{keep_root}/tree-diff/{side}'
        for dp, _, fn in os.walk(root) if os.path.isdir(root) else []:
            for f in fn:
                p = os.path.join(dp, f)
                rel = os.path.relpath(p, root)
                if L3_TESTFILE.search(rel) and not os.path.islink(p):
                    files.setdefault(rel, open(p, errors='replace').read())
    return files


def script_cmd(rel):
    q = shlex.quote(rel)
    if SH_TEST.search(rel):
        return f'cd /repo && bash {q}; rc=$?; echo "L3-SHELL-RC=$rc"; exit $rc'
    if NODE_TEST.search(rel):
        return f'cd /repo && node --test --test-reporter=tap {q}; rc=$?; echo "L3-NODE-RC=$rc"; exit $rc'
    return None


def l3_classify_script(rc, out):
    """None if the run is not a script run; else the R4a label."""
    if 'L3-SHELL-RC=' in out:
        if rc == 0:
            return 'pass'
        return 'load_error' if rc == 124 else 'assertion' if SH_ASSERT.search(out) and not SH_ENVERR.search(out) else 'other_error'
    if 'L3-NODE-RC=' in out:
        if rc == 0:
            return 'pass'
        return 'load_error' if rc == 124 else 'assertion' if TAP_FAIL.search(out) and re.search(r'^not ok', out, re.M) and \
            re.search(r'ERR_ASSERTION|AssertionError', out) else 'other_error'
    return None


def l3_tests_ran_ok(out):
    if 'L3-SHELL-RC=' in out:
        return 'L3-SHELL-RC=0' in out and 'L3-PASS:' in out
    if 'L3-NODE-RC=' in out:
        return 'L3-NODE-RC=0' in out and bool(TAP_PASS.search(out)) and not TAP_FAIL.search(out)
    return R.tests_ran_ok(out)


def l3_fa_sig(out):
    extra = {re.sub(r'/tmp/[\w./-]+', '/tmp/X', re.sub(r'\s+', ' ', m.group(0).strip()))[:200] for rx in (SH_ASSERT, TAP_SIG)
             for m in rx.finditer(out)} \
        if ('L3-SHELL-RC=' in out or 'L3-NODE-RC=' in out) else set()
    return sorted(set(FV.fa_sig(out)) | extra)


def l3_sig8(out):
    return sorted(l3_fa_sig(out), key=lambda x: (bool(re.match(r'^[-+] ', x)), x))[:8]


def install_harness_env():
    """FIX-S3 + FIX-T1: the l3 harness replay (fa_verify.replay_merge in this process) builds its command with the l3
    wrapper and labels runs with classify_l3. Called from review() only, so judge_l3 (frozen verifier, same import) keeps
    the frozen command and the frozen labels."""
    FV.harness_cmd = l3_harness_cmd
    FV.one_run = l3_one_run
    FV.written_tests = l3_written_tests   # R4a


def runner_md(tree, files):
    pkgs = {}
    for f in files:
        pd = R.pkg_of(tree, f)
        if pd and pd not in pkgs:
            pkgs[pd] = R.runner_of(tree, pd)
    if any(re.search(r'^packages/@n8n/db/|/migrations/|/entities/', f) for f in files) and 'packages/cli' not in pkgs:
        pkgs['packages/cli'] = R.runner_of(tree, 'packages/cli')
    for pd, r in pkgs.items():   # FIX-S3: same command as the l3 harness replay
        pre = env_prefix(tree, pd)
        for k in ('cmd', 'integration_cmd', 'migration_cmd'):
            r[k] = with_env(r.get(k), pre)
    md = ['# Test runners of the changed packages (computed by code)',
          'Replace <file> with the test path relative to the package directory. The harness replays your test file with the '
          'command below that matches its path (unit, integration or migration). Only the changed packages and their '
          'dependencies are built.']
    for pd in sorted(pkgs):
        r = pkgs[pd]
        md.append(f"- `{r['pkg']}` ({pd}): runner {r['runner']}" + (f"\n  - unit: `{r['cmd']}`" if r['cmd'] else '') +
                  (f"\n  - integration (SQLite): `{r['integration_cmd']}`" if r['integration_cmd'] else '') +
                  (f"\n  - migration (SQLite): `{r['migration_cmd']}`" if r['migration_cmd'] else ''))
    md += entry_helpers_md(tree, pkgs)
    md += ['', '# Shell and plain Node tests (R4a)',
           '- A changed shell script: write a bash test named test-<name>.sh or <name>.test.sh. Run the changed script by its '
           'repo path (e.g. `bash docker/x.sh`). Replace outside commands (curl, docker, git) with shell functions or stub '
           'files that the test itself writes under /tmp. On a wrong outcome print `L3-ASSERT: <expected> / <got>` and exit 1; '
           'on success print `L3-PASS: <name>`. The harness runs `cd /repo && bash <test path>`.',
           '- Plain Node code with no vitest/jest runner: write <name>.test.mjs with node:test and node:assert. The harness '
           'runs `cd /repo && node --test <test path>`.']
    return '\n'.join(md) + '\n'


# R4e (fix round 4): n8n entry-point test helpers. Unit tests that call one function often miss bugs that only show
# through the real entry point (HTTP route, node execution, UI component). Code finds the helper definitions in /repo
# and names them in runner.md; nothing is listed when a helper does not exist at this commit.
ENTRY_HELPERS = [
    ('packages/cli', r'export (async function|function|const) setupTestServer\b', 'setupTestServer',
     'backend HTTP route through the real server (integration test, SQLite test DB via testDb from @n8n/backend-test-utils)'),
    ('packages/nodes-base', r'class NodeTestHarness\b', 'NodeTestHarness',
     'node execution from a workflow JSON, outside HTTP replaced with nock (see nodes-base __tests__/*.test.ts)'),
    ('packages/frontend/editor-ui', r'export (function|const) createComponentRenderer\b', 'createComponentRenderer',
     'Vue component render with createTestingPinia (store state per test)'),
]


def entry_helpers_md(tree, pkgs):
    out = []
    for pkg, rx, name, use in ENTRY_HELPERS:
        if not any(pd == pkg or pd.startswith(pkg + '/') or (pkg == 'packages/cli' and pd.startswith('packages/@n8n/')) for pd in pkgs):
            continue
        r = subprocess.run(['rg', '-l', '-g', '!**/node_modules/**', '-g', '!**/dist/**', '-e', rx, tree], capture_output=True, text=True)
        hits = sorted(x.replace(tree + '/', '') for x in r.stdout.splitlines())[:2]   # code rev H2: stable runner.md
        if hits:
            out.append(f'- {name} ({", ".join(hits)}): test a {use}.')
    return (['', '# Entry-point test helpers in this repo (computed by code)'] + out) if out else []


GUIDE_HEAD = "## Repo guidance files at this commit"


def base_only_guidance(s0md):
    """L3-CODE-REV B2 (spec P0: guidance from /base only). run.s0 lists the /repo guidance files in s0.md. Replace that
    section (up to the next '## ' heading) with a pointer to the /base list in dossier.md. Only the l3 copy is changed."""
    txt = open(s0md, errors='replace').read()
    i = txt.find(GUIDE_HEAD)
    if i < 0:
        return False
    j = txt.find('\n## ', i + len(GUIDE_HEAD))
    new = (txt[:i] + '## Repo guidance files: see /pr/dossier.md, section "Guidance files (/base only)". Read guidance only '
           'from /base.\n' + (txt[j + 1:] if j >= 0 else ''))
    open(s0md, 'w').write(new)
    return True


def gen_jobs(p0):
    """[(role, kind, lens, slice_files, model)] in start order (spend order D1)."""
    jobs = []
    if p0['slices']:
        jobs += [(f'GEN-s{k + 1}', 'GEN', None, sl, 'opus') for k, sl in enumerate(p0['slices'])]
    else:
        jobs.append(('GEN', 'GEN', None, None, 'opus'))
    jobs.append(('READERS', 'READERS', None, None, 'opus'))
    jobs.append(('TEST-FIRST', 'TEST-FIRST', None, None, 'sonnet'))
    jobs.append(('DELETED', 'DELETED', None, None, 'sonnet'))
    jobs += [(f'L-{lens}', 'LENS', lens, None, 'opus') for lens in p0['lenses']]
    return jobs


def stage_p0(pr, d):
    f = f'{d}/p0.json'
    if os.path.exists(f) and stage_idx('P0') < FROM.get(d, 99):
        return jload(f)
    tree, base = f'{SB.MX}{pr}/repo', f'{SB.MX}{pr}/base'
    assert os.path.exists(f'{tree}/.prep-ok') and os.path.exists(f'{base}/.prep-ok'), f'{pr}: trees not prepared'
    pub = f'{d}/pub'
    if os.path.exists(f'{S0_STEP5}{pr}/pub/s0.md'):
        shutil.copytree(f'{S0_STEP5}{pr}/pub', pub, dirs_exist_ok=True)
        s0r = jload(f'{S0_STEP5}{pr}/s0.json')
        s0_src = S0_STEP5 + pr
    else:   # docker probes and the PR's own tests (run.s0, unchanged)
        os.makedirs(f'{d}/s0', exist_ok=True)
        s0r = R.s0(pr, f'{d}/s0')
        if not s0r.get('skipped'):
            shutil.copytree(f'{d}/s0/pub', pub, dirs_exist_ok=True)
        s0_src = f'{d}/s0'
    if s0r.get('skipped'):
        res = {'pr': pr, 'skipped': s0r['skipped']}
        jdump(res, f)
        return res
    jdump(s0r, f'{d}/s0.json')
    base_only_guidance(f'{pub}/s0.md')
    dd = f'{d}/dossier/'
    dos = DS.run_one(pr, tree, base, f'{pub}/diff.patch', f'{pub}/pr.md', dd)
    assert not dos.get('fatal'), f"{pr}: dossier failed: {dos.get('errors')}"
    shutil.copy(f'{dd}{pr}.md', f'{pub}/dossier.md')
    diff = open(f'{pub}/diff.patch', errors='replace').read()
    changed = [x['file'] for x in dos['files']]
    open(f'{pub}/runner.md', 'w').write(runner_md(tree, changed))
    bugs, clean = practice_prs()
    res = {'pr': pr, 'kind': 'bug' if pr in bugs else 'clean' if pr in clean else 'other', 's0_from': s0_src,
           'lenses': choose_lenses(dos), 'slices': make_slices(dos, tree), 'added': added_lines(diff),
           'surfaces': [(s['surface'], s.get('strength')) for s in dos.get('surfaces') or []],
           'n_symbols': len(dos.get('changed_symbols') or []), 'caps_hit': dos.get('caps_hit'),
           'prompt_sha': sha(P.all_texts())[:12], 'code_sha': sha(open(os.path.abspath(__file__)).read())[:12]}
    res['jobs'] = [list(j) for j in gen_jobs(res)]
    jdump(res, f)
    return res


def dossier_of(d, pr):
    return jload(f'{d}/dossier/{pr}.json') or {}


# ---------------- agents (per-call model; budget reservation; per-agent audit) ----------------
def agent_spent(d, include_old=False):
    tot = 0.0
    for sub in ('agents', 'agents-old') if include_old else ('agents',):
        for f in glob.glob(f'{d}/{sub}/*.json*'):
            if f.endswith('.json') or '.failed' in f:
                tot += ((jload(f) or {}).get('usage') or {}).get('usd') or 0
    return tot


class Budget:
    """Reserve an agent's max budget before it starts. A reservation waits while other agents of the PR are in flight; it
    fails (cap) only when nothing is in flight and the cap still does not hold."""
    def __init__(self):
        self.cv = threading.Condition()
        self.res = {}

    def reserve(self, d, amount, cap, spent_fn=agent_spent, min_amount=None):
        """Returns the granted amount (0 = capped). Full amount if it fits. Else wait while another agent of the PR is in
        flight (its unused reservation comes back). With nothing in flight: grant the rest of the cap if it is at least
        min_amount (FIX-S2), else 0."""
        min_amount = amount if min_amount is None else min_amount
        with self.cv:
            while True:
                free = cap - spent_fn(d) - self.res.get(d, 0)
                if free + 1e-9 >= amount:
                    self.res[d] = self.res.get(d, 0) + amount
                    return amount
                if self.res.get(d, 0) <= 1e-9:
                    g = int(free * 100) / 100   # whole cents, never above the rest
                    if g >= min_amount - 1e-9 and g > 0:
                        self.res[d] = self.res.get(d, 0) + g
                        return g
                    return 0
                self.cv.wait(timeout=30)

    def release(self, d, amount):
        with self.cv:
            self.res[d] = self.res.get(d, 0) - amount
            self.cv.notify_all()


BUD = Budget()


def fix_model_audit(r, model):
    """sandbox.audit compares models with the global MODEL_PIN (Opus). l3 pins the model per call, so the 'model:' entry
    is recomputed with the same rule against the requested model. The raw audit is kept."""
    raw = list(r.get('audit') or [])
    a = [x for x in raw if not x.startswith('model:')]
    other = {m for m in r.get('models') or [] if not (m == model or model.startswith(m) or m.startswith('claude-haiku'))}
    if other:
        a.append('model:' + ','.join(sorted(other)))
    r['audit_raw'], r['audit'] = raw, a
    return r


class NeedGo(Exception):
    pass


def call(pr, d, role, system, prompt, prdir, model, budget, turns, cap, stage, effort='high'):
    f = f'{d}/agents/{role}.json'
    key = '\x00'.join([system, prompt, MODELS[model], effort, str(budget), str(turns)])
    in_sha = hashlib.sha1(key.encode()).hexdigest()[:12]
    if os.path.exists(f):
        r = jload(f) or {}
        if r.get('in_sha') == in_sha:
            return r
        if stage_idx(stage) < FROM.get(d, 99):
            raise SystemExit(f'{pr} {role}: cached output has another input; re-run with --from-stage {stage} or earlier')
        os.makedirs(f'{d}/agents-old', exist_ok=True)
        os.replace(f, f'{d}/agents-old/{role}.{int(time.time())}.json')
    if not GO['on']:
        raise NeedGo(f'{pr} {role}: no cached output; a model call needs --go')
    if R.QUOTA_STOP.is_set():
        return {'role': role, 'output': '', 'infra_fail': True, 'quota': True, 'usage': {'usd': 0}, 'audit': [], 'is_error': True}
    if not quota_mid():   # L3-CODE-REV M3: W stop / H pause also inside a PR, before each new agent
        return {'role': role, 'output': '', 'infra_fail': True, 'quota': True, 'usage': {'usd': 0}, 'audit': [], 'is_error': True}
    granted = BUD.reserve(d, budget, cap, min_amount=MIN_GRANT * budget)
    if not granted:
        return {'role': role, 'output': '', 'capped': 'usd', 'usage': {'usd': 0}, 'audit': [], 'is_error': True}
    os.makedirs(f'{d}/agents', exist_ok=True)
    shutil.rmtree(f'{d}/keep/{role}', ignore_errors=True)
    try:
        for attempt in range(3):
            with R.AGENTS:
                r = SB.run_agent(pr, role, system, prompt, model=MODELS[model], effort=effort, max_turns=turns, tag='mx-l3-',
                                 prdir=prdir, budget=granted, keep_dir=f'{d}/keep/{role}')
            if r['is_error'] and not r['output'] and not (r['usage'] or {}).get('usd'):
                r['infra_fail'] = True
            if not r['infra_fail']:
                break
            jdump(r, f'{f}.failed{attempt}.{int(time.time())}')   # unique name: a resume never overwrites a failed spend
            if r.get('quota'):
                R.QUOTA_STOP.set()
                break
            time.sleep(30 * (attempt + 1))
        fix_model_audit(r, MODELS[model])
        r.update({'role': role, 'in_sha': in_sha, 'model': MODELS[model], 'stage': stage, 'budget': budget, 'granted': granted})
        if not r['infra_fail']:
            r['void'] = A.classify_agent(r)
            jdump(r, f)   # L3-CODE-REV M1: the spend is on disk BEFORE the reservation is released
    finally:
        BUD.release(d, granted)
    if r['infra_fail']:
        print(f'  {pr} {role}: INFRA FAIL{" (QUOTA)" if r.get("quota") else ""}', flush=True)
        return r   # not cached; a resume retries it
    print(f"  {pr} {role} [{model}]: ${r['usage']['usd']:.2f} {r['usage']['turns']} turns {r['usage']['secs']}s "
          f"{r.get('subtype')} void={r['void']['real']}", flush=True)
    return r


def call_checked(pr, d, role, *a, **kw):
    """D8: an agent voided by the l3 audit is re-run once (role '<role>-rerun')."""
    r = call(pr, d, role, *a, **kw)
    if r.get('infra_fail') or r.get('capped') or not (r.get('void') or {}).get('real'):
        return r
    r2 = call(pr, d, role + '-rerun', *a, **kw)
    r2['rerun_of'] = role
    return r2


def is_void(r):
    return bool((r.get('void') or {}).get('real'))


# ---------------- P1 generators ----------------
def norm_impact(x):
    s = str(x or '').strip().lower().replace('_', '-').replace(' ', '-')
    for k in P.IMPACTS:
        if s.startswith(k) or k in s.split('|'):
            return k
    return None


def norm_idea(raw, role):
    """Format check. Returns (idea, None) or (None, reason)."""
    if not isinstance(raw, dict):
        return None, 'not an object'
    file = re.sub(r'^/?(repo|base)/', '', str(raw.get('file') or '').strip())
    try:
        line = int(str(raw.get('line')).split('-')[0])
    except (TypeError, ValueError):
        line = None
    need = {k: norm(raw.get(k)) for k in ('trigger', 'wrong_outcome', 'expected')}
    if not file or not line or any(not v for v in need.values()):
        return None, 'missing file, line, trigger, wrong_outcome or expected'
    it = {'file': file, 'line': line, 'changed_line': str(raw.get('changed_line') or '')[:400], **{k: v[:500] for k, v in need.items()},
          'why': norm(raw.get('why'))[:800], 'effect_at': norm(raw.get('effect_at'))[:200], 'fix': norm(raw.get('fix'))[:300],
          'doubt': norm(raw.get('doubt'))[:300], 'impact_gen': norm_impact(raw.get('impact')), 'source': role}
    return it, None


def max_ideas(role):
    """FIX-S1: slice generators (GEN-s<k>) write at most MAX_IDEAS_SLICE ideas; all other generators MAX_IDEAS."""
    return P.MAX_IDEAS_SLICE if re.match(r'^GEN-s\d+', role) else MAX_IDEAS


def gen_budgets(jobs):
    """FIX-S1: {role: agent cap}. Role caps as USD; if their sum is above GEN_PHASE_CAP (GEN_SHARE of the PR cap), every
    cap is scaled by the same factor, so all generators of the PR start at once and leave >= half of the cap for P3/P4."""
    nominal = {j[0]: USD['gen_sonnet'] if j[4] == 'sonnet' else USD['gen_opus_slice'] if j[0].startswith('GEN-s') else USD['gen_opus']
               for j in jobs}
    f = min(1.0, GEN_PHASE_CAP / max(1e-9, sum(nominal.values())))
    return {r: int(v * f * 100) / 100 for r, v in nominal.items()}


def stage_p1(pr, d, p0, deadline):
    f = f'{d}/p1.json'
    if os.path.exists(f) and stage_idx('P1') < FROM.get(d, 99):
        return jload(f)
    pub = f'{d}/pub'

    jobs = [tuple(j) for j in p0['jobs']]
    buds = gen_budgets(jobs)

    def one(j):
        role, kind, lens, sl, model = j
        if time.time() > deadline:
            return role, {'capped': 'wall', 'usage': {'usd': 0}}
        prompt = P.gen_prompt(kind, lens, sl)
        return role, call_checked(pr, d, role, P.gen_sys(), prompt, pub, model, buds[role], TURNS['gen'], GEN_PHASE_CAP, 'P1')
    with ThreadPoolExecutor(len(jobs)) as ex:
        res = list(ex.map(one, jobs))
    if any(r.get('infra_fail') for _, r in res):
        raise RuntimeError(f'INFRA {pr}: ' + ' '.join(role for role, r in res if r.get('infra_fail')))
    ideas, rejected, agents = [], [], {}
    for role, r in res:
        st = {'model': r.get('model'), 'usd': (r.get('usage') or {}).get('usd'), 'turns': (r.get('usage') or {}).get('turns'),
              'capped': r.get('capped'), 'void': is_void(r), 'rerun_of': r.get('rerun_of'), 'subtype': r.get('subtype')}
        if r.get('capped'):
            st['state'] = 'OPEN-BUDGET'
        elif is_void(r):
            st['state'] = 'VOID'
            st['why'] = (r.get('void') or {}).get('reasons')
        else:
            js = R.parse_out(d, r, 'ideas') or {}
            st['salvaged'] = bool(js.get('_salvaged'))
            raw = [x for x in js.get('ideas') or []] if isinstance(js.get('ideas'), list) else []
            st['n_raw'] = len(raw)
            st['parse_fail'] = not js
            mx = max_ideas(role)
            for i, x in enumerate(raw[:mx]):
                it, why = norm_idea(x, role)
                if it:
                    it['id'] = f'{role}-{i}'
                    ideas.append(it)
                else:
                    rejected.append({'id': f'{role}-{i}', 'why': why})
            for i in range(mx, len(raw)):
                rejected.append({'id': f'{role}-{i}', 'why': f'over the cap of {mx} ideas'})
            st['state'] = 'OK'
        agents[role] = st
    gap = gap_points(pr, p0, ideas)   # R4f: second wave on uncovered decision points
    agents['GAP'] = {'n_points': len(gap)}
    if gap and time.time() <= deadline:
        r = call_checked(pr, d, 'GAP', P.gen_sys(), P.gap_prompt(gap), pub, 'opus', USD['gen_opus'], TURNS['gen'],
                         GEN_PHASE_CAP + USD['gen_opus'], 'P1')   # code rev M2: not the provers' half of the PR cap
        if r.get('infra_fail'):
            raise RuntimeError(f'INFRA {pr}: GAP')
        agents['GAP'].update({'model': r.get('model'), 'usd': (r.get('usage') or {}).get('usd'), 'capped': r.get('capped'),
                              'void': is_void(r), 'state': 'OPEN-BUDGET' if r.get('capped') else 'VOID' if is_void(r) else 'OK'})
        if not r.get('capped') and not is_void(r):
            js = R.parse_out(d, r, 'ideas') or {}
            raw = js.get('ideas') if isinstance(js.get('ideas'), list) else []
            agents['GAP'].update({'state': 'OK', 'n_raw': len(raw)})
            for i, x in enumerate(raw[:MAX_IDEAS]):
                it, why = norm_idea(x, 'GAP')
                if it:
                    it['id'] = f'GAP-{i}'
                    ideas.append(it)
                else:
                    rejected.append({'id': f'GAP-{i}', 'why': why})
    out = {'pr': pr, 'agents': agents, 'ideas': ideas, 'rejected': rejected}
    jdump(out, f)
    return out


# R4f: changed decision points = added lines in non-test, non-tooling source with a condition, branch, default or fallback.
DECISION_RX = re.compile(r'\b(if|else if|switch|case|while)\b|\?\?|&&|\|\||\s\?\s|\bdefault\s*:')
GAP_MAX_POINTS, GAP_NEAR = 15, 3


def gap_points(pr, p0, ideas):
    tree = f'{SB.MX}{pr}/repo'
    near = {}
    for it in ideas:
        near.setdefault(it['file'], []).append(int(it['line']))
    pts = []
    for f in sorted(p0.get('added') or {}):
        if DS.TESTFILE.search(f) or TOOL_PATH.search(f) or TEXT_PATH.search(f) or not f.endswith(EXTS):
            continue
        try:
            lines = open(f'{tree}/{f}', errors='replace').read().splitlines()
        except OSError:
            continue
        for ln in p0['added'][f]:
            t = lines[ln - 1].strip() if 0 < ln <= len(lines) else ''
            if not t or t.startswith(('//', '*', '/*', 'import ')) or not DECISION_RX.search(t):
                continue
            if any(abs(ln - x) <= GAP_NEAR for x in near.get(f, [])):
                continue
            pts.append(f'{f}:{ln}: {t[:160]}')
    return pts[:GAP_MAX_POINTS]


# ---------------- P2 merge + score ----------------
def trig_key(t):
    t = str(t or '').lower()
    t = re.sub(r'^\s*when\s+', '', t)
    return re.sub(r'[^a-z0-9]+', ' ', t).strip()


def merge_exact(ideas):
    """D3: exact duplicates only = same file, same changed line, same normalized trigger. The first idea is kept; the
    members and roles of the group are recorded."""
    groups, order = {}, []
    for it in ideas:
        k = (it['file'], int(it['line']), trig_key(it['trigger']))
        if k not in groups:
            groups[k] = {**it, 'members': [it['id']], 'roles': [it['source']]}
            order.append(k)
        else:
            g = groups[k]
            g['members'].append(it['id'])
            if it['source'] not in g['roles']:
                g['roles'].append(it['source'])
    out = [groups[k] for k in order]
    for g in out:
        g['iid'] = 'I' + hashlib.sha1(f"{g['file']}|{g['line']}|{trig_key(g['trigger'])}".encode()).hexdigest()[:8]
    return out


def path_surfaces(file):
    return [name for name, prx, _ in DS.SURFACES if prx and re.search(prx, file)]


def symbol_at(dossier, file, line):
    """The changed symbol of the dossier that encloses file:line (nearest declaration at or above the line)."""
    best = None
    for s in dossier.get('changed_symbols') or []:
        if s.get('file') == file and isinstance(s.get('line'), int) and s['line'] <= int(line):
            if best is None or s['line'] > best['line']:
                best = s
    return best


def code_score(it, added, dossier):
    """D1 code score from dossier signals. Returns (score, reasons)."""
    s, why = 0, []
    if on_added(added, it['file'], it['line'], tol=1):
        s += 15; why.append('changed line')
    sym = symbol_at(dossier, it['file'], it['line'])
    if sym and (sym.get('n_readers_outside_diff') or sym.get('cross_package')):
        s += 10; why.append('readers outside the diff')
    if sym and any(u.get('name') == sym.get('name') for u in dossier.get('untested_symbols') or []):
        s += 10; why.append('untested symbol')
    try:
        ln = int(it['line'])
        if any(x.get('file') == it['file'] and abs(int(x.get('line') or 0) - ln) <= 10 for x in dossier.get('deleted_lines') or []):
            s += 10; why.append('deleted line near')
    except (TypeError, ValueError):
        pass
    w = max((SURFACE_W.get(x, 0) for x in path_surfaces(it['file'])), default=0)
    if w:
        s += w; why.append(f'surface +{w}')
    imp = it.get('impact_gen')
    if imp in ('security', 'data'):
        s += 10; why.append(f'impact {imp}')
    elif imp == 'user-facing':
        s += 5; why.append('impact user-facing')
    agree = min(2, len(set(it.get('roles') or [it.get('source')])) - 1)
    if agree > 0:
        s += 5 * agree; why.append(f'{agree + 1} roles')
    return s, why


def stage_p2(pr, d, p0, p1):
    f = f'{d}/p2.json'
    if os.path.exists(f) and stage_idx('P2') < FROM.get(d, 99):
        return jload(f)
    dos = dossier_of(d, pr)
    m = merge_exact(p1['ideas'])
    for it in m:
        it['score'], it['score_why'] = code_score(it, p0['added'], dos)
    # R4f: ideas only from the GAP wave are proved after the first-wave ideas (they do not use the cap first)
    m.sort(key=lambda x: (set(x.get('roles') or [x.get('source')]) == {'GAP'}, -x['score'], x['iid']))
    out = {'pr': pr, 'ideas': m, 'n_raw': len(p1['ideas']), 'n_merged': len(m)}
    jdump(out, f)
    return out


# ---------------- P3 provers + D5 gate ----------------
def prover_ctx(it, dos):
    near = [f"{n['test']} (for {n['source']}; {n['why']})" for n in dos.get('nearest_tests') or [] if n.get('test') and n.get('source') == it['file']]
    near += [f"{n['test']} (for {n['source']})" for n in dos.get('nearest_tests') or []
             if n.get('test') and n.get('source') != it['file'] and os.path.dirname(n['source']) == os.path.dirname(it['file'])]
    sym = symbol_at(dos, it['file'], it['line'])
    syms = [f"{s['name']} ({s['kind']}, {s['file']}:{s['line']})" for s in dos.get('changed_symbols') or []
            if s.get('file') == it['file']][:6]
    readers = [x for x in (sym or {}).get('readers') or [] if not DS.TESTFILE.search(x)][:6]
    prt = [t['file'] for t in dos.get('pr_tests') or [] if t.get('status') != 'D'][:6]
    return {'nearest': near[:4], 'symbols': syms, 'readers': readers, 'pr_tests': prt}


_pkgmaps = {}


def pkg_map(tree):
    """{package name: package dir} for the workspace packages under packages/."""
    if tree in _pkgmaps:
        return _pkgmaps[tree]
    m = {}
    for dp, dn, fn in os.walk(f'{tree}/packages'):
        dn[:] = [x for x in dn if x not in ('node_modules', 'dist', 'src', 'test', '__tests__', '.turbo', 'build', 'coverage')]
        if 'package.json' in fn and dp.count('/') - tree.count('/') <= 4:
            try:
                n = json.load(open(f'{dp}/package.json')).get('name')
            except Exception:
                n = None
            if n:
                m[n] = os.path.relpath(dp, tree)
    _pkgmaps[tree] = m
    return m


def resolve(spec, test_rel, tree, pkgmap, extra=()):
    """Import spec -> ('file', rel) | ('pkg', name, sub) | ('ext', spec). rel may not exist (unresolved file)."""
    def first(base):
        b = os.path.normpath(base)
        cands = [b] + [b + e for e in EXTS] + [f'{b}/index{e}' for e in EXTS]
        if b.endswith(('.js', '.mjs', '.cjs')):
            stem = re.sub(r'\.[mc]?js$', '', b)
            cands += [stem + e for e in EXTS]
        for c in cands:
            if c in extra or os.path.isfile(f'{tree}/{c}'):
                return c
        return b
    if spec.startswith('.'):
        return ('file', first(os.path.join(os.path.dirname(test_rel), spec)))
    if spec.startswith('@/'):
        pd = R.pkg_of(tree, test_rel) or ''
        return ('file', first(f'{pd}/src/{spec[2:]}'))
    for name in sorted(pkgmap, key=len, reverse=True):
        if spec == name or spec.startswith(name + '/'):
            sub = spec[len(name) + 1:]
            if sub:
                pd = pkgmap[name]
                for c in (f'{pd}/src/{sub}', f'{pd}/{sub}'):
                    r = first(c)
                    if os.path.isfile(f'{tree}/{r}'):
                        return ('file', r)
            return ('pkg', name, sub)
    return ('ext', spec)


def test_facts(text, test_rel, tree, changed_src, readers, changed_syms_by_pkg, pkgmap, extra=(), idea_file=None):
    """D5 code checks on a test file: calls changed code; mocks a changed module; spy-replaces a changed symbol.
    R2b (fix round 2): a mock of a changed FILE always counts; a mock of a whole changed PACKAGE counts only if the idea's
    file is in that package (a test in package A may mock dependency B; that does not hide a bug in A). "Calls changed
    code" counts only through an import that the test does not mock."""
    mocked_all = {resolve(m.group(1), test_rel, tree, pkgmap, extra) for m in MOCK_RX.finditer(text)}
    imports = []
    for m in IMPORT_RX.finditer(text):
        typeonly = bool(m.group(1) or m.group(2))
        imports.append((m.group(3), typeonly))
    res = [(resolve(s, test_rel, tree, pkgmap, extra), t) for s, t in imports]
    changed_pkgs = {}
    for f in changed_src:
        pd = R.pkg_of(tree, f)
        if pd:
            changed_pkgs.setdefault(pd, set()).add(f)
    calls, how = False, None
    imported_files = []
    for r, typeonly in res:
        if r[0] == 'file':
            imported_files.append(r[1])
        if typeonly or r in mocked_all:
            continue
        if r[0] == 'file' and r[1] in changed_src:
            calls, how = True, f'imports changed file {r[1]}'
            break
        if r[0] == 'file' and r[1] in readers:
            calls, how = True, f'imports reader {r[1]}'
            break
        if r[0] == 'pkg':
            pd = pkgmap.get(r[1])
            if pd in changed_pkgs and any(re.search(rf'\b{re.escape(s)}\b', text) for s in changed_syms_by_pkg.get(pd, ())):
                calls, how = True, f'imports changed package {r[1]} and names a changed symbol'
                break
    if not calls and SH_TEST.search(test_rel or ''):   # R4a: a shell test calls a changed script by its repo path
        for f in sorted(changed_src):
            # executed, not only read (dec rev: a test that greps the script text shows no behaviour)
            if re.search(rf"(?:(?:^|[;&|(])\s*(?:(?:bash|sh|source|exec|\.)\s+(?:-\w+\s+)*)?|\b(?:bash|sh|source|exec)\s+(?:-\w+\s+)*)[\"']?(?:\$\{{?\w+\}}?/|\./|/repo/)?"
                         rf"{re.escape(f)}(?![\w.-])", text, re.M):
                calls, how = True, f'runs changed file {f}'
                break
    if not calls:   # R2a/R2b check run: a test may run the BUILT output of a changed file (dist/<path>.js) in a child process
        for f in changed_src:
            m = re.match(r'^(.*?/)src/(.+)\.(?:ts|mts|cts|js)$', f)
            if m and re.search(rf"dist/{re.escape(m.group(2))}(?:\.js)?['\"`]", text):
                calls, how = True, f'names the built file of changed {f}'
                break
    mocked = []
    for m in MOCK_RX.finditer(text):
        r = resolve(m.group(1), test_rel, tree, pkgmap, extra)
        if r[0] == 'file' and r[1] in changed_src:
            mocked.append(m.group(1))
        elif r[0] == 'pkg' and not r[2] and pkgmap.get(r[1]) in changed_pkgs:
            if idea_file is None or R.pkg_of(tree, idea_file) == pkgmap.get(r[1]):
                mocked.append(m.group(1))
    all_syms = {s for v in changed_syms_by_pkg.values() for s in v}
    spied = [m.group(1) for m in SPY_RX.finditer(text) if m.group(1) in all_syms]
    return {'calls_changed': calls, 'calls_how': how, 'mocks_changed': mocked, 'spies_changed': spied,
            'imported_files': imported_files}


def received_literals(runs):
    out = set()
    for x in runs or []:
        for s in (x.get('repo_sig') or []) + (x.get('repo_tail') or '').splitlines():
            m = re.match(r'^\s*Received(?: [a-z]+)*:\s*(.+?)\s*$', s)
            if m:
                v = m.group(1).strip()
                if v not in TRIVIAL_LIT and len(v) >= 3:
                    out.add(v)
    return out


def pr_tests_assert(lits, pr_test_lines):
    """True if a line that the PR adds to a test asserts one of the /repo received values (the new outcome)."""
    for ln in pr_test_lines:
        if not re.search(r'expect\(|assert|\.to(Be|Equal|StrictEqual|MatchObject|Contain|HaveBeenCalledWith|Throw)', ln):
            continue
        for v in lits:
            vv = v.strip('"\'')
            if v not in TRIVIAL_LIT and vv not in TRIVIAL_LIT and len(vv) >= 3 and vv in ln:
                return True
    return False


def test_gate(rep, out, extras, facts, trees, prmd, diff, pr_test_lines):
    """D5 by code. rep = replay_merge result (reproduced), facts = test_facts(). Returns (ok, reasons)."""
    bad = []
    if not rep.get('reproduced'):
        return False, ['not reproduced']
    runs = [x for x in rep.get('runs') or [] if x.get('repo') == 'assertion']
    if not runs:
        bad.append('no assertion failure on /repo')
    if any(MISUSE.search('\n'.join(x.get('repo_sig') or []) + '\n' + (x.get('repo_tail') or '')) for x in runs):
        bad.append('broken test: assertion API misuse')
    if not facts.get('calls_changed'):
        bad.append('test does not call changed code')
    if facts.get('mocks_changed'):
        bad.append('test mocks a changed module: ' + ', '.join(facts['mocks_changed'][:3]))
    if facts.get('spies_changed'):
        bad.append('test spy-replaces a changed symbol: ' + ', '.join(facts['spies_changed'][:3]))
    ok, why = contract_ok(extras.get('contract'), trees, prmd, diff)
    if not ok:
        bad.append(why)
    # R2c (fix round 2): the prover's own intent claims (pr_tests_assert_new, goal_quote) no longer close an idea; the
    # prover is not neutral about its result. The code check below stays; the independent intent check runs in P3.
    if pr_tests_assert(received_literals(rep.get('runs')), pr_test_lines):
        bad.append('a PR test line asserts the /repo value')
    return not bad, bad


def prover_status(rep, out):
    """REPRODUCED | TESTED-PASS | PRE-HARNESS | NOT-REPRODUCED | SETUP (setup or harness error: Opus retry, then tracer)."""
    if rep.get('reproduced'):
        return 'REPRODUCED'
    why = str(rep.get('why') or '')
    runs = rep.get('runs') or []
    if not runs:
        return 'SETUP'   # no test file, kind missing, bad path, no runner, existing file changed
    repo = [x.get('repo') for x in runs]
    if repo.count('pass') * 2 > len(repo):
        return 'TESTED-PASS'
    if why.startswith('pre_existing'):
        return 'PRE-HARNESS'
    if all(k in ('load_error', 'other_error') for k in repo):
        return 'SETUP'
    if out.get('kind') == 'regression' and all(x.get('base') in ('load_error', 'other_error') for x in runs if x.get('repo') == 'assertion'):
        return 'SETUP'   # the test cannot load on /base (new code): a retry may label it new_feature
    return 'NOT-REPRODUCED'


def replay(pr, d, out, all_files):
    rel, _ = FV.check_test_path(out.get('test_file')) if out.get('test_file') else (None, None)
    hcmd = FV.harness_cmd(f'{SB.MX}{pr}/repo', rel) if rel else None   # FIX-S3: the command is part of the key
    # R4a: only a script run (bash / node --test) uses the new labels; a vitest/jest run never prints the L3 markers, so
    # its labels are the same as in env-t1 and the env-t1 replay stays valid.
    env = ENV_VERSION if hcmd and ('L3-SHELL-RC' in hcmd or 'L3-NODE-RC' in hcmd) else 'env-t1'
    key = sha(json.dumps([out.get('kind'), out.get('test_file'), sorted(all_files.items()), hcmd, env]))[:16]
    f = f'{d}/replay/{key}.json'
    if os.path.exists(f):
        return jload(f)
    rep = FV.replay_merge(pr, out, all_files) if out.get('test_file') else {'reproduced': False, 'why': 'no test file', 'runs': []}
    os.makedirs(f'{d}/replay', exist_ok=True)
    jdump(rep, f)
    return rep


def prove_one(pr, d, it, model, ctx, gate_ctx, cap, retry_note=None):
    role = f"prover-{it['iid']}-{model}"
    budget = USD['prover_sonnet'] if model == 'sonnet' else USD['prover_opus']
    rmd = f'{d}/pub/runner.md'   # R4e: runner.md is part of the cache key (a new runner.md never reuses an old prover output)
    rv = sha(open(rmd, errors='replace').read())[:8] if os.path.exists(rmd) else 'none'
    r = call_checked(pr, d, role, P.PROVER_SYS, P.prover_prompt(it, ctx, retry_note) + f'\n(/pr/runner.md version {rv})', f'{d}/pub',
                     model, budget, TURNS['prover'], cap, 'P3')
    base = {'model': model, 'role': r.get('role'), 'usd': (r.get('usage') or {}).get('usd')}
    if r.get('capped'):
        return {**base, 'status': 'OPEN-BUDGET'}
    if r.get('infra_fail'):
        return {**base, 'status': 'INFRA'}
    if is_void(r):
        return {**base, 'status': 'VOID', 'void': (r.get('void') or {}).get('reasons')}
    js = R.parse_out(d, r, 'result') or {}
    out = FV.norm_output(js)
    extras = {k: js.get(k) for k in ('contract', 'goal_quote', 'pr_tests_assert_new', 'pr_test_quote', 'reachable', 'entry_point')}
    all_files = FV.written_tests(f"{d}/keep/{r['role']}")
    rep = replay(pr, d, out, all_files)
    st = prover_status(rep, out)
    res = {**base, 'status': st, 'said': out.get('result'), 'kind': out.get('kind'), 'test_file': out.get('test_file'),
           'why': rep.get('why'), 'replay_files': rep.get('replay_files'), 'signature': rep.get('signature'), 'extras': extras,
           'n_runs': rep.get('n_runs')}
    if st == 'REPRODUCED':
        rel = rep.get('test_rel')
        text = all_files.get(rel, '')
        g = gate_ctx
        facts = test_facts(text, rel, g['trees']['repo'], g['changed_src'], g['readers'], g['syms_by_pkg'], g['pkgmap'],
                           extra=set(all_files), idea_file=it.get('file'))
        ok, bad = test_gate(rep, out, extras, facts, g['trees'], g['prmd'], g['diff'], g['pr_test_lines'])
        res.update({'gate_ok': ok, 'gate_why': bad, 'facts': facts})
    return res


def gate_context(pr, d, p0):
    dos = dossier_of(d, pr)
    tree = f'{SB.MX}{pr}/repo'
    changed_src = {x['file'] for x in dos.get('files') or [] if not x.get('test') and x.get('status') != 'D'
                   and re.search(r'\.(ts|tsx|js|mjs|cjs|vue|mts|cts|sh|bash)$', x['file'])}   # R4a: shell scripts too
    readers = {r_ for s in dos.get('changed_symbols') or [] for r_ in s.get('readers') or [] if not DS.TESTFILE.search(r_)}
    by = {}
    for s in dos.get('changed_symbols') or []:
        if len(s.get('name') or '') >= 4 and s.get('kind') not in ('i18n-key',):
            by.setdefault(R.pkg_of(tree, s['file']), set()).add(s['name'])
    diff = open(f'{d}/pub/diff.patch', errors='replace').read()
    return {'trees': {'repo': tree, 'base': f'{SB.MX}{pr}/base'}, 'changed_src': changed_src, 'readers': readers,
            'syms_by_pkg': by, 'pkgmap': pkg_map(tree), 'prmd': open(f'{d}/pub/pr.md', errors='replace').read(), 'diff': diff,
            'pr_test_lines': pr_test_added_lines(diff)}


NOT_RUN = ('OPEN-BUDGET', 'INFRA')


def final_of(v):
    """FIX-S4 (smoke 2026-10-18, 34041: 15 ideas whose Sonnet prover ran ended OPEN-BUDGET because the Opus retry got no
    budget). The final result is the REPRODUCED one if any; else the Opus retry if it RAN; else the Sonnet result. A retry
    that did not run (budget, wall) never replaces a result of a prover that ran. Only an idea with no prover run at all
    is OPEN-BUDGET."""
    s, o = v['sonnet'], v.get('opus')
    if s.get('status') == 'REPRODUCED':
        return s
    if o and o.get('status') not in NOT_RUN:
        return o
    return s


# R2c (fix round 2): independent intent check. The prover's own intent claims no longer close an idea. A separate Sonnet
# call gets pr.md, the test names and the expected/received lines, NOT the idea or its argument. It may block an alert only
# with a verbatim pr.md sentence (code-checked) that names this outcome: the quote must hold a token from the failure lines
# or a changed symbol that the test names. Else the alert is shown. Prompt written once (prompts_l3.INTENT_SYS); not tuned.
INTENT_STOP = set('expected received assertionerror equal deeply match object contain called with arguments undefined null '
                  'true false function error string number array tobe toequal tostrictequal tomatchobject tocontain '
                  'tohavebeencalledwith tothrow resolves rejects instead promise'.split())
TITLE_RX = re.compile(r"""(?:^|\s)(?:it|test|describe)(?:\.\w+)?\(\s*['"`]([^'"`]{3,200})['"`]""", re.M)


def intent_tokens(sig, text, syms):
    toks = {w.lower() for x in sig for w in re.findall(r'[A-Za-z_][\w-]{3,}', x)} - INTENT_STOP
    toks |= {s.lower() for s in syms if len(s) >= 4 and re.search(rf'\b{re.escape(s)}\b', text)}
    return toks


def intent_block(js, prmd, toks):
    """The block reason, or None (show). INTENDED counts only with a verbatim pr.md quote that names a token."""
    if str((js or {}).get('verdict') or '').upper() != 'INTENDED':
        return None
    q = norm(js.get('quote'))
    if len(q) < 20 or q not in norm(prmd):
        return None
    ql = q.lower()
    hit = [t for t in toks if re.search(rf'(?<![\w-]){re.escape(t)}(?![\w-])', ql)]
    return f'pr.md states this outcome: "{q[:160]}" (names {", ".join(sorted(hit)[:3])})' if hit else None


def intent_check(pr, d, v, g, cap):
    ev = v.get(v.get('evidence_from') or 'sonnet') or {}
    files = FV.written_tests(f"{d}/keep/{ev.get('role')}") if ev.get('role') else {}
    rel, _ = FV.check_test_path(ev.get('test_file')) if ev.get('test_file') else (None, None)
    text = files.get(rel, '') if rel else ''
    titles = [m.group(1) for m in TITLE_RX.finditer(text)]
    sig = [x for x in (ev.get('signature') or []) if x][:8]
    syms = {s for v_ in g['syms_by_pkg'].values() for s in v_}
    role = 'intent-' + str(ev.get('role') or 'x').removeprefix('prover-')
    r = call_checked(pr, d, role, P.INTENT_SYS, P.intent_prompt(g['prmd'], rel or ev.get('test_file') or '?', titles, sig),
                     f'{d}/pub', 'sonnet', USD['intent'], TURNS['intent'], cap, 'P3')
    base = {'role': role, 'usd': (r.get('usage') or {}).get('usd')}
    if r.get('capped') or r.get('infra_fail') or is_void(r):
        return {**base, 'status': 'NOT-RUN'}
    js = R.parse_out(d, r, 'verdict') or {}
    blk = intent_block(js, g['prmd'], intent_tokens(sig, text, syms))
    return {**base, 'status': 'RUN', 'verdict': js.get('verdict'), 'quote': js.get('quote'), 'block': blk}

def stage_p3(pr, d, p0, p2, deadline):
    f = f'{d}/p3.json'
    if os.path.exists(f) and stage_idx('P3') < FROM.get(d, 99):
        return jload(f)
    dos = dossier_of(d, pr)
    tree = f'{SB.MX}{pr}/repo'   # FIX-S3: refresh the code-computed runner.md (a P3 re-run gets the current commands)
    open(f'{d}/pub/runner.md', 'w').write(runner_md(tree, [x['file'] for x in dos.get('files') or []]))
    g = gate_context(pr, d, p0)
    cap = CAP_PR - TRACER_RESERVE
    res = {}

    def sonnet(it):
        if time.time() > deadline:
            return it['iid'], {'model': 'sonnet', 'status': 'OPEN-BUDGET', 'why': 'wall'}
        return it['iid'], prove_one(pr, d, it, 'sonnet', prover_ctx(it, dos), g, cap)
    ideas = p2['ideas']
    with ThreadPoolExecutor(PROVER_PAR) as ex:   # score order; the budget reservation keeps the cap
        for iid, x in ex.map(sonnet, ideas):
            res[iid] = {'sonnet': x}
    if any(v['sonnet'].get('status') == 'INFRA' for v in res.values()):
        raise RuntimeError(f'INFRA {pr}: prover')
    retry = [it for it in ideas if res[it['iid']]['sonnet']['status'] == 'SETUP']

    def opus(it):
        s = res[it['iid']]['sonnet']
        if time.time() > deadline:
            return it['iid'], {'model': 'opus', 'status': 'OPEN-BUDGET', 'why': 'wall'}
        note = f"harness: {s.get('why')}; prover said {s.get('said')}; test file {s.get('test_file') or 'none'}"
        return it['iid'], prove_one(pr, d, it, 'opus', prover_ctx(it, dos), g, cap, retry_note=note)
    with ThreadPoolExecutor(PROVER_PAR) as ex:
        for iid, x in ex.map(opus, retry):
            res[iid]['opus'] = x
    if any((v.get('opus') or {}).get('status') == 'INFRA' for v in res.values()):
        raise RuntimeError(f'INFRA {pr}: prover retry')
    for it in ideas:
        v = res[it['iid']]
        rep = final_of(v)
        v['final'] = rep['status']
        v['evidence_from'] = rep['model']
        v['gate_ok'] = rep.get('gate_ok')
        if v.get('opus') and rep is not v['opus']:
            v['retry'] = v['opus']['status']
    todo = [it for it in ideas if (res[it['iid']]['final'] == 'REPRODUCED' and res[it['iid']]['gate_ok'])
            or untested_kind(res[it['iid']])]
    with ThreadPoolExecutor(PROVER_PAR) as ex:   # R2c; R3: also on ideas of the second tier
        for iid, x in ex.map(lambda it: (it['iid'], intent_check(pr, d, res[it['iid']], g, cap)), todo):
            res[iid]['intent'] = x
            if x.get('block'):
                res[iid]['intent_block'] = x['block']
    out = {'pr': pr, 'ideas': res}
    jdump(out, f)
    return out


# ---------------- P4 tracer (D7) ----------------
def check_trace(tr, repo_tree, added, it):
    """D7 code checks. Returns (ok, reasons, matched step lines)."""
    if not isinstance(tr, dict) or str(tr.get('trace') or '').upper() != 'TRACE':
        return False, ['no trace'], []
    steps = [s for s in tr.get('steps') or [] if isinstance(s, dict)]
    if not 3 <= len(steps) <= 12:
        return False, [f'{len(steps)} steps (need 3-12)'], []
    bad, matched = [], []
    for k, s in enumerate(steps, 1):
        rel = re.sub(r'^/?repo/', '', str(s.get('file') or '').strip())
        if not rel or '..' in rel.split('/') or rel.startswith('/'):
            bad.append(f'step {k}: bad file'); matched.append(None); continue
        try:   # L3-CODE-REV M6: a missing or 0 line would search the whole file (no +-3 check)
            ok_line = int(s.get('line')) > 0
        except (TypeError, ValueError):
            ok_line = False
        if not ok_line:
            bad.append(f'step {k}: no line number'); matched.append(None); continue
        m = quote_at(read_lines(f'{repo_tree}/{rel}'), s.get('line'), s.get('quote'), win=3)
        matched.append((rel, m) if m else None)
        if not m:
            bad.append(f'step {k}: quote not found at {rel}:{s.get("line")} +-3')
        if not norm(s.get('value')):
            bad.append(f'step {k}: no value')
    if bad:
        return False, bad, matched
    if not any(on_added(added, rel, ln) for rel, ln in matched):
        bad.append('no step on an added line')
    rel0, ln0 = matched[0]
    if DS.TESTFILE.search(rel0):
        bad.append('step 1 is in a test file')
    if str(steps[0].get('kind') or '').lower() != 'entry':
        bad.append('step 1 is not marked as an entry point')
    if rel0 == it['file'] and abs(ln0 - int(it['line'])) <= 0:
        bad.append('step 1 is the changed line itself')
    return not bad, bad, matched


def stage_p4(pr, d, p0, p2, p3, deadline):
    f = f'{d}/p4.json'
    if os.path.exists(f) and stage_idx('P4') < FROM.get(d, 99):
        return jload(f)
    dos = dossier_of(d, pr)
    cand = [it for it in p2['ideas'] if p3['ideas'][it['iid']]['final'] == 'SETUP']   # no test could reach it (never TESTED-PASS)
    tr, calls = {}, 0
    for it in cand:   # score order
        # R4 tracer slot: show() hides a trace on a hidden path or with a hidden tracer impact; such ideas use no slot
        if final_impact(it)[0] not in SHOW_IMPACT:
            tr[it['iid']] = {'status': 'NOT-TRACED', 'why': 'path hidden by the impact gate'}
            continue
        if calls >= TRACE_CALLS or sum(1 for v in tr.values() if v.get('ok') and v.get('impact') not in ('dev-tooling', 'text-only')) >= TRACE_SHOW:
            tr[it['iid']] = {'status': 'NOT-TRACED', 'why': 'trace slots used'}
            continue
        if time.time() > deadline:
            tr[it['iid']] = {'status': 'OPEN-BUDGET', 'why': 'wall'}
            continue
        calls += 1
        r = call_checked(pr, d, f"tracer-{it['iid']}", P.TRACER_SYS, P.tracer_prompt(it, prover_ctx(it, dos)), f'{d}/pub', 'opus',
                         USD['tracer'], TURNS['tracer'], CAP_PR, 'P4')
        if r.get('capped'):
            tr[it['iid']] = {'status': 'OPEN-BUDGET'}
            continue
        if r.get('infra_fail'):
            raise RuntimeError(f'INFRA {pr}: tracer')
        if is_void(r):
            tr[it['iid']] = {'status': 'VOID'}
            continue
        js = R.parse_out(d, r, 'trace') or {}
        ok, why, matched = check_trace(js, f'{SB.MX}{pr}/repo', p0['added'], it)
        tr[it['iid']] = {'status': 'TRACED' if ok else 'TRACE-INVALID', 'ok': ok, 'why': why, 'n_steps': len(js.get('steps') or []),
                         'impact': norm_impact(js.get('impact')), 'external_assumption': norm(js.get('external_assumption'))[:300],
                         'usd': (r.get('usage') or {}).get('usd'), 'steps': js.get('steps')}
    out = {'pr': pr, 'traces': tr, 'n_candidates': len(cand), 'n_calls': calls}
    jdump(out, f)
    return out


# ---------------- P5 show (code) ----------------
def final_impact(it, imported_files=None, replayed=False):
    """D6: path rules first, then the generator field. Unknown generator impact -> user-facing (logged).
    R4c: replayed = a regression test fails on /repo and passes on /base."""
    f = it['file']
    if TEXT_PATH.search(f):
        return 'text-only', 'path'
    if TOOL_PATH.search(f) or DS.TESTFILE.search(f):
        if replayed and not (TEST_SUPPORT.search(f) or DS.TESTFILE.search(f)):
            return 'build-env (test replayed)', 'path + regression test'
        return 'dev-tooling', 'path'
    src = [x for x in imported_files or [] if not DS.TESTFILE.search(x)]
    if src and all(TOOL_PATH.search(x) for x in src) and not (replayed and not any(TEST_SUPPORT.search(x) for x in src)):
        return 'dev-tooling', 'test imports only tooling'
    if it.get('impact_gen'):
        return it['impact_gen'], 'generator'
    return 'user-facing', 'default (no generator impact)'


LINE_SHOW, DUP_RESERVE = 2, 1.0   # V2: max alerts per line; pair checks may pass the PR cap by $1


def same_root(a, b, sa=None, sb=None, pairs=None):
    """R2a (fix round 2): same file and line +-3; if both ideas have a replayed test, also the same failure (a shared
    signature line). Nearby lines often hold different defects; a merge then hid one idea under the text of another. Two
    tests that fail with the same wrong value are one root cause. Same line: one root cause, except V2 below."""
    if a['file'] != b['file'] or abs(int(a['line']) - int(b['line'])) > 3:
        return False
    sa, sb = sig_core(sa), sig_core(sb)
    if int(a['line']) == int(b['line']):   # same line: one alert (duplicates on clean PRs, tune run r2)
        # V2 (fix round 5): two tests that fail differently are two alerts only if the pair check says DIFFERENT
        # (word overlap could not tell paraphrases from different defects: 34131 0.17, duplicates 0.10-0.24)
        return not (sa and sb and not sa & sb and bool(pairs) and pairs.get(pair_key(a, b)) == 'DIFFERENT')
    return bool(sa and sb and sa & sb)   # nearby line: only the same failure merges; no signature -> show both


def pair_key(a, b):
    return '|'.join(sorted((a['iid'], b['iid'])))


def line_full(it, shown):
    """V2 guard: max LINE_SHOW alerts per file and line."""
    return sum(s[0]['file'] == it['file'] and int(s[0]['line']) == int(it['line']) for s in shown) >= LINE_SHOW


def sig_core(sig):
    """R2a: the assertion lines of a signature; diff lines ('+ 1', '- 0') are the same for many different failures."""
    return {x for x in sig or [] if not re.match(r'^[-+] ', x)}


def alert_of(it, evidence, impact):
    return {'file': it['file'], 'line': it['line'], 'problem': (P.idea_sentence(it) + (f" Why: {it['why']}" if it.get('why') else ''))[:1000],
            'evidence': evidence, 'impact': impact, 'fix': it.get('fix'), 'iid': it['iid'], 'score': it['score'],
            'roles': it.get('roles')}


# R3 (fix round 3): second tier. A test that fails on /repo is evidence even when the code cannot complete the proof:
# (a) the replay reproduces, but the import check finds no link to changed code (barrels, package imports, HTTP or
# workflow-JSON tests); (b) a new_feature test fails by assertion on /repo, but the harness reads no failure signature.
# Not freed: TESTED-PASS, PRE-HARNESS, "base did not pass", SETUP, other gate reasons. Shown after the proven alerts.
UNTESTED_LABEL = {'link': 'link to the changed code not proven by the import check',
                  'nosig': 'fails on the PR tree; the harness read no failure signature'}


def untested_kind(v):
    ev = v.get(v.get('evidence_from') or 'sonnet') or {}
    if v.get('final') == 'REPRODUCED' and (ev.get('gate_why') or []) == ['test does not call changed code']:
        return 'link'
    if v.get('final') == 'NOT-REPRODUCED' and ev.get('why') == 'no failure signature':
        return 'nosig'
    return None


def show(p2, p3, p4, pairs=None):
    """Returns (alerts, states). states: iid -> final state."""
    states, shown = {}, []
    for it in p2['ideas']:   # score order
        v = p3['ideas'].get(it['iid']) or {}
        fin = v.get('final')
        ev = v.get(v.get('evidence_from') or 'sonnet') or {}
        if fin != 'REPRODUCED':
            states[it['iid']] = fin or 'OPEN-BUDGET'
            continue
        if not ev.get('gate_ok'):
            states[it['iid']] = 'GATE: ' + '; '.join(ev.get('gate_why') or ['?'])
            continue
        imp, src = final_impact(it, (ev.get('facts') or {}).get('imported_files'), ev.get('kind') == 'regression')
        if imp not in SHOW_IMPACT:
            states[it['iid']] = f'IMPACT-HIDDEN ({imp}, {src})'
            continue
        if v.get('intent_block'):
            states[it['iid']] = 'INTENT: ' + v['intent_block']
            continue
        if imp.startswith('build-env') and (v.get('intent') or {}).get('status') != 'RUN':
            states[it['iid']] = 'IMPACT-HIDDEN (build-env, intent check did not run)'   # dec rev: intended script changes
            continue
        sig = ev.get('signature') or []
        if any(same_root(it, s[0], sig, s[2], pairs) for s in shown) or line_full(it, shown):
            states[it['iid']] = 'MERGED-SHOWN'
            continue
        e = f"test: {ev.get('test_file')} ({ev.get('kind')}; harness replay: fails on the PR tree" + \
            (', passes on the base tree)' if ev.get('kind') == 'regression' else ')')
        shown.append((it, alert_of(it, e, imp), sig))
        states[it['iid']] = 'SHOWN-T'
    n_r = 0
    tr = p4.get('traces') or {}
    for it in p2['ideas']:
        t = tr.get(it['iid'])
        if not t:
            continue
        if not t.get('ok'):
            st = t.get('status') or 'TRACE-INVALID'
            # FIX-S4: a tracer that did not run keeps the prover state (the idea ran; it is not OPEN-BUDGET)
            states[it['iid']] = f"{states.get(it['iid']) or 'SETUP'} (tracer: {st})" if st in ('OPEN-BUDGET', 'NOT-TRACED') else st
            continue
        imp, src = final_impact(it)
        if t.get('impact') in ('dev-tooling', 'text-only'):
            imp, src = t['impact'], 'tracer'
        if imp not in SHOW_IMPACT:
            states[it['iid']] = f'IMPACT-HIDDEN ({imp}, {src})'
            continue
        if n_r >= TRACE_SHOW or any(same_root(it, s[0]) for s in shown):
            states[it['iid']] = 'TRACED-NOT-SHOWN'
            continue
        shown.append((it, alert_of(it, f"trace: {t.get('n_steps')} steps, quotes checked by code", imp), None))
        states[it['iid']] = 'SHOWN-R'
        n_r += 1
    for it in p2['ideas']:   # R3 second tier, score order
        v = p3['ideas'].get(it['iid']) or {}
        k = untested_kind(v)
        if not k or states.get(it['iid'], '').startswith(('SHOWN', 'TRACED')):
            continue
        ev = v.get(v.get('evidence_from') or 'sonnet') or {}
        # T1 (fix round 5): a regression replay (fails on /repo, passes on /base) is replayed evidence for the path rule,
        # also without a proven link (code rev M1 guard kept: build-env shows only after an intent check that ran)
        imp, src = final_impact(it, (ev.get('facts') or {}).get('imported_files'))   # code rev M1 (round 4): no override
        if k == 'link' and ev.get('kind') == 'regression':   # T1, code rev M3 (round 5): the replay may only add build-env
            imp2, src2 = final_impact(it, (ev.get('facts') or {}).get('imported_files'), True)
            if imp2.startswith('build-env'):
                imp, src = imp2, src2
        if imp not in SHOW_IMPACT:
            states[it['iid']] += f' / IMPACT-HIDDEN ({imp}, {src})'
            continue
        if v.get('intent_block'):
            states[it['iid']] += ' / INTENT: ' + v['intent_block']
            continue
        if imp.startswith('build-env') and (v.get('intent') or {}).get('status') != 'RUN':
            states[it['iid']] += ' / IMPACT-HIDDEN (build-env, intent check did not run)'
            continue
        sig = ev.get('signature') or []
        if any(same_root(it, s[0], sig, s[2], pairs) for s in shown) or line_full(it, shown):
            states[it['iid']] += ' / MERGED-SHOWN'
            continue
        shown.append((it, alert_of(it, f"test (not fully proven): {ev.get('test_file')} ({ev.get('kind')}; {UNTESTED_LABEL[k]})", imp), sig))
        states[it['iid']] = 'SHOWN-U'
    return [a for _, a, _ in shown], states


def show_candidates(p2, p3):
    """Ideas with test evidence (tier 1 after the gate, or tier 2) and their failure lines."""
    out = []
    for it in p2['ideas']:
        v = p3['ideas'].get(it['iid']) or {}
        ev = v.get(v.get('evidence_from') or 'sonnet') or {}
        if (v.get('final') == 'REPRODUCED' and ev.get('gate_ok')) or untested_kind(v):
            out.append((it, ev.get('signature') or []))
    return out


def dup_pairs(p2, p3):
    """V2: same-line pairs whose tests fail with no shared assertion line."""
    c = show_candidates(p2, p3)
    return [(a, b, sa, sb) for i, (a, sa) in enumerate(c) for b, sb in c[:i]
            if a['file'] == b['file'] and int(a['line']) == int(b['line']) and sig_core(sa) and sig_core(sb)
            and not sig_core(sa) & sig_core(sb)]


def dup_check(pr, d, a, b, sa, sb):
    """V2: one Sonnet call, no tools. DIFFERENT only if the two wrong outcomes need different fixes; else SAME."""
    role = 'dup-' + pair_key(a, b).replace('|', '-')
    r = call(pr, d, role, P.DUP_SYS, P.dup_prompt(a, b, sa, sb), f'{d}/pub', 'sonnet', USD['dup'], TURNS['dup'],
             CAP_PR + DUP_RESERVE, 'P5')
    if r.get('infra_fail'):
        raise RuntimeError(f'INFRA {pr}: {role}')   # code rev M1: a resume retries it (P5 output is not written)
    if r.get('capped') or is_void(r):
        return 'NOT-RUN'
    v = str((R.parse_out(d, r, 'verdict') or {}).get('verdict') or '').upper()
    return v if v in ('SAME', 'DIFFERENT') else 'SAME'


def stage_pairs(pr, d, p2, p3):
    todo = dup_pairs(p2, p3)
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda x: (pair_key(x[0], x[1]), dup_check(pr, d, *x)), todo))
    return dict(res)


def stage_p5(pr, d, p0, p1, p2, p3, p4, t0):
    pairs = stage_pairs(pr, d, p2, p3)
    alerts, states = show(p2, p3, p4, pairs)
    jdump(alerts, f'{d}/alerts.json')
    cnt = {}
    for s in states.values():
        k = s.split(':')[0].split(' (')[0]
        cnt[k] = cnt.get(k, 0) + 1
    usd = round(agent_spent(d), 2)
    summ = {'pr': pr, 'kind': p0.get('kind'), 'usd': usd, 'usd_incl_old': round(agent_spent(d, True), 2),
            'secs': round(time.time() - t0), 'lenses': p0['lenses'], 'n_slices': len(p0['slices']),
            'agents': p1['agents'], 'n_ideas_raw': p2['n_raw'], 'n_ideas': p2['n_merged'], 'n_format_rejected': len(p1['rejected']),
            'states': cnt, 'open_budget': sorted(i for i, s in states.items() if s.startswith('OPEN-BUDGET')),
            'n_shown': len(alerts), 'n_shown_test': sum(a['evidence'].startswith('test') for a in alerts),
            'n_shown_trace': sum(a['evidence'].startswith('trace') for a in alerts), 'tracer_calls': p4.get('n_calls'),
            'n_pairs': len(pairs), 'n_pairs_different': sum(v == 'DIFFERENT' for v in pairs.values()),
            'n_pairs_not_run': sum(v == 'NOT-RUN' for v in pairs.values()),
            'prompt_sha': sha(P.all_texts())[:12], 'code_sha': sha(open(os.path.abspath(__file__)).read())[:12],
            'date': time.strftime('%F %T')}
    jdump({'states': states, 'pairs': pairs}, f'{d}/p5.json')
    jdump(summ, f'{d}/summary.json')
    return summ


# ---------------- one PR ----------------
def review(pr, tag, from_stage=None):
    patch_run()
    bugs, clean = practice_prs()
    assert pr in bugs or pr in clean, f'{pr}: l3 runs only on the practice set (step5-set.json)'
    d = out_dir(tag) + pr
    os.makedirs(d, exist_ok=True)
    install_harness_env()
    if from_stage:
        FROM[d] = stage_idx(from_stage)
        for st in STAGES[stage_idx(from_stage):]:
            p = f'{d}/{st.lower()}.json'
            if os.path.exists(p):
                os.makedirs(f'{d}/stages-old', exist_ok=True)
                os.replace(p, f'{d}/stages-old/{st.lower()}.{int(time.time())}.json')
    for m in ('FAILED', 'summary.json'):
        if os.path.exists(f'{d}/{m}'):
            os.remove(f'{d}/{m}')
    t0 = time.time()
    deadline = t0 + PR_WALL_S
    p0 = stage_p0(pr, d)
    if p0.get('skipped'):
        jdump([], f'{d}/alerts.json')
        s = {'pr': pr, 'skipped': p0['skipped'], 'usd': 0}
        jdump(s, f'{d}/summary.json')
        return s
    p1 = stage_p1(pr, d, p0, deadline)
    p2 = stage_p2(pr, d, p0, p1)
    p3 = stage_p3(pr, d, p0, p2, deadline)
    p4 = stage_p4(pr, d, p0, p2, p3, deadline)
    s = stage_p5(pr, d, p0, p1, p2, p3, p4, t0)
    print(f"DONE {pr}: ${s['usd']} ideas {s['n_ideas']} shown {s['n_shown']} (test {s['n_shown_test']}, trace {s['n_shown_trace']}) "
          f"states {s['states']}", flush=True)
    return s


def total_spent():
    tot = 0.0
    for d in glob.glob(HERE + 'out-l3-*/*/'):
        tot += agent_spent(d.rstrip('/'), include_old=True)
    led = jload(HERE + 'l3-judge/spend.json', {}) or {}
    return round(tot + sum(led.values()), 2)


def quota_state():
    """Quota reading after a tiny probe call (l3_prove.quota_ok pattern; subscription CLI). Paid runs only."""
    t = HERE + 'transcripts/quota-probe-' + time.strftime('%Y%m%d%H%M%S') + '.jsonl'
    env = {k: v for k, v in os.environ.items() if not k.startswith('ANTHROPIC_')}
    os.makedirs('/tmp/llm-worker-empty', exist_ok=True)
    with open(t, 'w') as fh:
        subprocess.run(['claude', '-p', 'reply ok', '--model', 'claude-haiku-4-5-20251001', '--output-format', 'stream-json',
                        '--verbose', '--max-turns', '1'], cwd='/tmp/llm-worker-empty', stdout=fh, env=env, timeout=300)
    q = json.loads(subprocess.run([sys.executable, HERE + 'quota.py', '--json'], capture_output=True, text=True).stdout or 'null') or {}
    print(f"quota W {q.get('W')} H {q.get('H')}", flush=True)
    if (q.get('W') or 0) >= W_STOP:
        return 'stop', None
    if (q.get('H') or 0) >= H_PAUSE:
        return 'wait', q.get('H_resetsAt')
    return 'ok', None


QGUARD = {'on': True}   # tests switch it off (fake agents)
_qlock = threading.Lock()


def quota_mid():
    """L3-CODE-REV M3: $0 quota check before each new agent of a paid run (newest rate_limit_event in transcripts/, as
    quota.py; no probe call). W >= W_STOP: set QUOTA_STOP (no new agent; the PR ends FAILED and a resume reuses the cached
    agents). H >= H_PAUSE: wait until the 5-hour window resets. Returns False on a stop."""
    if not QGUARD['on']:
        return True
    import quota as Q
    with _qlock:
        while True:
            if R.QUOTA_STOP.is_set():
                return False
            q = Q.newest() or {}
            if (q.get('W') or 0) >= W_STOP:
                print(f"quota: W {q.get('W')} >= {W_STOP}; stop (inside a PR)", flush=True)
                R.QUOTA_STOP.set()
                return False
            reset = q.get('H_resetsAt') or 0
            if (q.get('H') or 0) < H_PAUSE or reset < time.time():
                return True
            wait = min(900, reset - time.time() + 120)
            print(f"quota: H {q.get('H')} >= {H_PAUSE}; wait {int(wait)} s (inside a PR)", flush=True)
            time.sleep(max(60, wait))


def quota_gate():
    while True:
        g, reset = quota_state()
        if g == 'ok':
            return True
        if g == 'stop':
            print(f'quota: W >= {W_STOP}; stop', flush=True)
            return False
        wait = max(60, (reset or time.time() + 600) - time.time() + 120)
        print(f'quota: H >= {H_PAUSE}; wait {int(wait)} s', flush=True)
        time.sleep(wait)


def safe_review(pr, tag, from_stage):
    try:
        return review(pr, tag, from_stage)
    except NeedGo as e:
        print(f'NEED --go {pr}: {e}', flush=True)
    except Exception:
        d = out_dir(tag) + pr
        os.makedirs(d, exist_ok=True)
        open(f'{d}/FAILED', 'w').write(traceback.format_exc())
        print(f'FAILED {pr}: {traceback.format_exc()[-600:]}', flush=True)


def run_many(prs, tag, from_stage, parallel):
    stop = threading.Event()
    gate_lock = threading.Lock()
    inflight = set()   # L3-CODE-REV M2: each running PR holds a full $10 against the total cap

    def one(pr):
        if stop.is_set() or R.QUOTA_STOP.is_set():
            return
        if GO['on']:
            with gate_lock:
                need = (CAP_PR + DUP_RESERVE) * (len(inflight) + 1)
                if total_spent() + need > TOTAL_CAP:
                    print(f'total cap: spent ${total_spent()} + ${need} (this PR and {len(inflight)} running) > ${TOTAL_CAP}; '
                          f'{pr} not started', flush=True)
                    stop.set()
                    return
                if not quota_gate():
                    stop.set()
                    return
                inflight.add(pr)
        try:
            safe_review(pr, tag, from_stage)
        finally:
            with gate_lock:
                inflight.discard(pr)
    with ThreadPoolExecutor(parallel) as ex:
        list(ex.map(one, prs))
    print(json.dumps({'total_spent_l3': total_spent()}), flush=True)
    if R.QUOTA_STOP.is_set():
        print('QUOTA STOP', flush=True)
        sys.exit(3)


# ---------------- draw, dry run, estimate, status ----------------
def src_lines(pr):
    dos = jload(f'{HERE}l3-dossier/{pr}.json') or {}
    return sum(f['add'] + f['del'] for f in dos.get('files') or [] if f.get('reviewable') and not f.get('test'))


def draw(seed):
    if os.path.exists(DRAW_F):
        raise SystemExit(f'{DRAW_F} exists; the draw is made once (seed recorded before the run)')
    bugs, clean = practice_prs()
    k = lambda p: sha(f'{seed}|{p}')
    b, c = sorted(bugs, key=k), sorted(clean, key=k)
    tune = {'bugs': sorted(b[:12], key=int), 'clean': sorted(c[:6], key=int)}
    hold = {'bugs': sorted(b[12:], key=int), 'clean': sorted(c[6:], key=int)}
    tp = tune['bugs'] + tune['clean']
    sized = [p for p in tp if src_lines(p) > 0]
    smoke = [min(sized, key=lambda p: (src_lines(p), p)), max(tp, key=lambda p: (src_lines(p), p))]
    res = {'seed': seed, 'date': time.strftime('%F %T'), 'rule': 'sha256(seed|pr) order; tune = first 12 bugs + first 6 clean; '
           'smoke = smallest tune PR with source lines + largest tune PR (L3-SPEC D: B2)', 'tune': tune, 'hold': hold, 'smoke': smoke,
           'set_sha': sha(json.dumps(the_set(), sort_keys=True))[:16]}
    jdump(res, DRAW_F)
    print(json.dumps({'tune': len(tp), 'hold': len(hold['bugs']) + len(hold['clean']), 'smoke': smoke}))


def set_prs(name):
    dr = jload(DRAW_F)
    assert dr, 'no l3-draw.json: run "l3_run.py draw --seed S" first'
    if name == 'smoke':
        return list(dr['smoke'])
    x = dr[name]
    return x['bugs'] + x['clean']


FROZEN = ('run.py', 'sandbox.py', 'fa_verify.py', 'prompts_fa.py', 'fa_items.py', 'judge_step5.py', 'single_agent.py',
          'prompts_l1.py', 'prompts_l2a.py', 'api_proxy.py')


def frozen_check():
    st = ((jload(HERE + 'review/STEP5-HASHES.json') or {}).get('state') or {}).get('files') or {}
    res = {}
    for f in FROZEN:
        want = st.get(f'mas-exec/{f}')
        have = hashlib.sha256(open(HERE + f, 'rb').read()).hexdigest()
        res[f] = 'equal' if want == have else ('no frozen hash' if want is None else 'DIFFERENT')
    return res


def dry_run(prs):
    """P0 + prompt assembly, no model call. Output: out-l3-dry/<pr>/ (p0.json, pub/, prompts/)."""
    patch_run()
    bugs, clean = practice_prs()
    if not prs:
        small = lambda L: min((p for p in L if src_lines(p) > 0), key=lambda p: (src_lines(p), p))
        prs = [small(bugs), small(clean)]
    rep = {'frozen_files': frozen_check(), 'prs': {}}
    for pr in prs:
        d = out_dir('dry') + pr
        FROM[d] = 0
        os.makedirs(d, exist_ok=True)
        p0 = stage_p0(pr, d)
        if p0.get('skipped'):
            rep['prs'][pr] = {'skipped': p0['skipped']}
            continue
        pd = f'{d}/prompts'
        os.makedirs(pd, exist_ok=True)
        sizes = {}
        for role, kind, lens, sl, model in p0['jobs']:
            txt = P.gen_prompt(kind, lens, sl)
            open(f'{pd}/{role}.txt', 'w').write(f'=== SYSTEM (appended) [{MODELS[model]}] ===\n{P.gen_sys()}\n=== PROMPT ===\n{txt}\n')
            sizes[role] = len(P.gen_sys()) + len(txt)
        dos = dossier_of(d, pr)
        sym = (dos.get('changed_symbols') or [{}])[0]
        f0 = sym.get('file') or next(iter(p0['added']), 'x.ts')
        l0 = sym.get('line') or (p0['added'].get(f0) or [1])[0]
        demo = {'iid': 'Idemo', 'file': f0, 'line': l0, 'changed_line': '(dry run)', 'trigger': 'an empty input',
                'wrong_outcome': 'the call throws', 'expected': 'an empty result', 'why': '(dry run idea; not a finding)',
                'effect_at': '', 'impact_gen': 'user-facing', 'source': 'dry', 'roles': ['dry']}
        demo['score'], demo['score_why'] = code_score(demo, p0['added'], dos)
        ctx = prover_ctx(demo, dos)
        open(f'{pd}/prover-demo.txt', 'w').write(f'=== SYSTEM ===\n{P.PROVER_SYS}\n=== PROMPT ===\n{P.prover_prompt(demo, ctx)}\n')
        open(f'{pd}/tracer-demo.txt', 'w').write(f'=== SYSTEM ===\n{P.TRACER_SYS}\n=== PROMPT ===\n{P.tracer_prompt(demo, ctx)}\n')
        g = gate_context(pr, d, p0)
        rep['prs'][pr] = {'kind': p0['kind'], 'lenses': p0['lenses'], 'slices': [len(s) for s in p0['slices']],
                          'jobs': [(j[0], j[4]) for j in p0['jobs']], 'prompt_chars': sizes, 'demo_score': demo['score'],
                          'demo_ctx': {k: len(v) for k, v in ctx.items()}, 'changed_src': len(g['changed_src']),
                          'workspace_packages': len(g['pkgmap']), 'added_files': len(p0['added']),
                          'pub_files': sorted(os.listdir(f'{d}/pub'))}
    jdump(rep, out_dir('dry') + 'dry-run.json')
    print(json.dumps(rep, indent=1))
    return rep


def estimate():
    """$0: cost per PR from stored usage logs. Opus generator = mean of l1/l2a generator agents (out-step5-*/agents);
    Sonnet / Opus prover = l3-prove verifier calls (same kind of task); Sonnet generator = Opus generator x the Sonnet/Opus
    prover ratio; tracer = Opus prover x 2 (longer reading, no test runs). Agent caps (USD) bound each term."""
    import statistics as stt
    gens = []
    for arm in ('l1', 'l2a'):
        for f in glob.glob(f'{HERE}out-step5-{arm}/*/agents/*.json'):
            role = os.path.basename(f)[:-5]
            if role in ('GEN-1', 'GEN-2', 'L-contracts', 'L-logic'):
                gens.append(((jload(f) or {}).get('usage') or {}).get('usd') or 0)
    st = jload(HERE + 'l3-prove/items-status.json', {}) or {}
    ps = [v['sonnet']['usd'] for v in st.values() if v.get('sonnet')]
    po = [v['opus']['usd'] for v in st.values() if v.get('opus')]
    s_fail = sum(1 for v in st.values() if v.get('sonnet') and not v['sonnet']['test']) / max(1, len(ps))
    g_opus = min(stt.mean(gens), USD['gen_opus'])
    ratio = stt.mean(ps) / stt.mean(po)
    g_son = min(stt.mean(gens) * ratio, USD['gen_sonnet'])
    per = []
    bugs, clean = practice_prs()
    for pr in bugs + clean:
        dos = jload(f'{HERE}l3-dossier/{pr}.json') or {}
        lenses = choose_lenses(dos)
        n_sl = len(make_slices(dos, f'{SB.MX}{pr}/repo')) if dos else 0
        n_opus = 1 + len(lenses)
        g_sl = n_sl * min(stt.mean(gens), USD['gen_opus_slice']) if n_sl else g_opus
        n_gen = n_opus + max(1, n_sl) + 2
        ideas = (n_gen - n_sl) * 2.2 + n_sl * 1.5   # FIX-S1: slice generators max 2 ideas; planning value: about 2.2 valid ideas per generator after the cap of 3 and the exact merge
        usd = min(GEN_PHASE_CAP, n_opus * g_opus + g_sl + 2 * g_son) + ideas * stt.mean(ps)   # FIX-S1 generator share + ideas * s_fail * stt.mean(po) + 1.5 * 2 * stt.mean(po)
        per.append(min(usd, CAP_PR))
    res = {'opus_gen_mean_usd': round(stt.mean(gens), 2), 'n_gen_logs': len(gens), 'sonnet_prover_mean': round(stt.mean(ps), 3),
           'opus_prover_mean': round(stt.mean(po), 3), 'sonnet_no_test_share': round(s_fail, 2),
           'per_pr_est': {'mean': round(stt.mean(per), 2), 'median': round(stt.median(per), 2), 'max': round(max(per), 2)},
           'tune_set_18_prs_usd': round(stt.mean(per) * 18, 0)}
    print(json.dumps(res, indent=1))
    return res


def status(tag):
    for d in sorted(glob.glob(out_dir(tag) + '*/')):
        s = jload(d + 'summary.json')
        pr = os.path.basename(d.rstrip('/'))
        if os.path.exists(d + 'FAILED'):
            print(pr, 'FAILED')
        elif s:
            print(pr, json.dumps({k: s.get(k) for k in ('kind', 'usd', 'n_ideas', 'n_shown', 'n_shown_test', 'n_shown_trace', 'states')}))
        else:
            print(pr, 'incomplete')
    print(json.dumps({'total_spent_l3': total_spent()}))


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, dflt=None: a[a.index(k) + 1] if k in a else dflt
    cmd = a[0] if a else ''
    if cmd == 'dry-run':
        dry_run([p for p in (opt('--prs') or '').split(',') if p])
    elif cmd == 'draw':
        draw(opt('--seed') or (_ for _ in ()).throw(SystemExit('draw needs --seed')))
    elif cmd == 'run':
        tag = opt('--tag') or (_ for _ in ()).throw(SystemExit('run needs --tag'))
        prs = [p for p in (opt('--prs') or '').split(',') if p] or (set_prs(opt('--set')) if opt('--set') else [])
        assert prs, 'run needs --prs or --set'
        fs = opt('--from-stage')
        assert fs in (None,) + STAGES, f'--from-stage one of {STAGES}'
        GO['on'] = '--go' in a
        run_many(prs, tag, fs, int(opt('--parallel', '1')))
    elif cmd == 'status':
        status(opt('--tag') or 'smoke')
    elif cmd == 'estimate':
        estimate()
    else:
        print(__doc__)
