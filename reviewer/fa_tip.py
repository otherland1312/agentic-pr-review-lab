"""FA-METHOD section 5, step 6: replay a stored test at the pinned tip (n8n main e8b9821, snapshot without .git; fa_tip_prep.sh).
Code only, no model. The verifier never sees the tip tree.
Port rule: only import lines and file paths may change. port_check() compares the files line by line and stores the diff.
Status: OPEN = the test fails at the tip with the same failure signature as at merge; CHANGED-LATER = the test passes at the tip;
STATUS UNKNOWN = port not possible, load or build error, or a different failure. 2 runs; a 3rd run if they disagree.
Runner port (package runner changed, jest -> vitest; RUNNERPORT-DECISION): a fixed 1:1 API rename of every stored file behind text
gates, a voted merge reference, and per-title checks (title set, total count, assertion class, mapped line) in every tip vote.
Labels "OPEN (runner port)" / "CHANGED-LATER (runner port)", counted apart; valid only after the $0 port check (fa_portcheck.py).
    python3 fa_tip.py verify-json <fa-out/<pr>/verify-<id>.json>          -> tip replay of a verifier test (REPRODUCED items)
    python3 fa_tip.py stored <tree-diff dir> <test_file /repo/...> <kind> <merge_sig.json> --cmd CMD [--port OLD=NEW] [--merge-tree T] [--out F]
                                                                          -> tip replay of any stored test (e.g. a c1 refuter test)
    python3 fa_tip.py portcheck <original file> <ported file>"""
import difflib, hashlib, json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
_CWD = os.getcwd()
import run as R
os.chdir(_CWD)   # an import inside run.py changes the working directory

TIP_SHA = 'e8b9821f4a9a7ee634d394ada7b695bdebfafa86'
TIP_TREE = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/ci-work/mx-tip/' + TIP_SHA[:7]
IMPORT_LINE = re.compile(r"^\s*(import\b|export\s+(\*|\{[^}]*\})\s+from\b|\}\s*from\s+['\"]|(const|let|var)\s+.*=\s*require\(|"
                         r"(vi|jest)\.(mock|doMock|unmock|importActual|requireActual)\(\s*['\"])")


def port_check(orig, ported):
    """Only import, re-export, require and module-mock path lines may differ. Returns dict(ok, diff, bad_lines)."""
    a, b = orig.splitlines(), ported.splitlines()
    diff = list(difflib.unified_diff(a, b, 'merge', 'tip', lineterm='', n=0))
    bad = [l for l in diff if l[:1] in '+-' and not l.startswith(('+++', '---')) and l[1:].strip() and not IMPORT_LINE.search(l[1:])]
    return {'ok': not bad, 'diff': '\n'.join(diff), 'bad_lines': bad[:20], 'identical': a == b}


# Runner port (2026-10-11; RUNNERPORT-DECISION): a package can change its test runner between merge and tip (n8n packages/cli:
# jest -> vitest). Only a fixed 1:1 API rename is allowed (vitest mirrors these jest calls). The port is a narrow path: each check
# that is not clearly true -> STATUS UNKNOWN; a port result is never plain OPEN. JEST_CALLS gets no new names (a missing API -> UNKNOWN).
JEST_CALLS = ('fn', 'spyOn', 'mock', 'doMock', 'unmock', 'mocked', 'clearAllMocks', 'resetAllMocks', 'restoreAllMocks',
              'useFakeTimers', 'useRealTimers', 'advanceTimersByTime', 'advanceTimersByTimeAsync', 'runAllTimers',
              'runAllTimersAsync', 'runOnlyPendingTimers', 'runOnlyPendingTimersAsync', 'setSystemTime', 'clearAllTimers')
JEST_TYPES = {'Mocked': 'Mocked', 'MockedFunction': 'MockedFunction', 'MockedClass': 'MockedClass', 'Mock': 'Mock',
              'SpyInstance': 'MockInstance'}
_CALL_RE = re.compile(r'\bjest\.(' + '|'.join(JEST_CALLS) + r')\b(?=\s*[(<])')
_TYPE_RE = re.compile(r'\bjest\.(' + '|'.join(sorted(JEST_TYPES, key=len, reverse=True)) + r')\b(?!\s*\()')
_CODE_ONLY = re.compile(r"//.*$|'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`(?:\\.|[^`\\])*`")   # for messages only, never a gate (H3)
_LEAK = re.compile(r'\bjest\b|@jest/|jest-mock-extended')                                  # H3: raw ported text
_DONE = re.compile(r'\b(it|test|beforeEach|afterEach|beforeAll|afterAll)(\.\w+)*\(\s*[^,]*,\s*(async\s*)?\(?\s*done\b', re.S)   # H4
_DONE2 = re.compile(r'\bdone\s*\(\s*\)|[(,]\s*done\s*[,)]\s*(?:=>|\{)|\bdone\s*=>')   # FIXCHECK F1: (ctx, done), function (done), 'a, b' titles
_M1 = ((re.compile(r'\buseFakeTimers\(\s*[^)\s]'), 'useFakeTimers with an argument'),
       (re.compile(r'\bresetAllMocks\b'), 'resetAllMocks'), (re.compile(r'\bmockReset\('), 'mockReset'),
       (re.compile(r'^[ \t]+jest\.(?:mock|doMock)\(', re.M), 'jest.mock/doMock not at top level'),
       (re.compile(r'\btoMatch(?:Inline)?Snapshot\b'), 'snapshot matcher'),
       (re.compile(r'\.each\b'), '.each table test'))                                           # M1 + M3
_FACTORY = re.compile(r'\bjest\.(?:mock|doMock)\(\s*([\'"])(.+?)\1\s*,')
_HEAD_RE = re.compile(r"import \{ vi \} from 'vitest';|import type \{ [A-Za-z]+(?:, [A-Za-z]+)* \} from 'vitest';")
PORT_EXT = re.compile(r'\.(?:ts|js|mts|cts)$')   # H2: every stored file must have one of these; other files -> UNKNOWN


def _api_line(line):
    line = _CALL_RE.sub(r'vi.\1', line)
    return _TYPE_RE.sub(lambda m: JEST_TYPES[m.group(1)], line)


def _imp_line(line):
    return line.replace("from 'jest-mock-extended'", "from 'vitest-mock-extended'").replace(
        'from "jest-mock-extended"', 'from "vitest-mock-extended"')


def runner_line(line):
    """The 1:1 jest -> vitest rename of one line (no other change)."""
    return _imp_line(_api_line(line))


def runner_gate(text):
    """H3 + H4 + M1 + M3 text gates and the port. Returns (ported text or None, list of reasons). Any reason -> STATUS UNKNOWN."""
    lines = text.splitlines()
    out = [runner_line(l) for l in lines]
    why = []
    for i, l in enumerate(out):   # H3: gate on the RAW ported text; only a full-line // comment may keep 'jest'
        if not l.lstrip().startswith('//') and _LEAK.search(l):
            names = sorted(set(re.findall(r'\bjest\.\w+', _CODE_ONLY.sub('', l)))) or sorted(set(re.findall(r'\bjest\.\w+', l)))
            why.append(f'jest left at line {i + 1}' + (': ' + ', '.join(names) if names else ''))
    if _DONE.search(text) or _DONE2.search(text):
        why.append('done callback')
    why += [msg for rx, msg in _M1 if rx.search(text)]
    for m in _FACTORY.finditer(text):   # M1: a mock factory for a module with a default import
        imp = r"(?:[A-Za-z_$][\w$]*\s*(?:,\s*(?:\{[^}]*\}|\*\s*as\s+[\w$]+)\s*)?|\{[^}]*\bdefault\s+as\b[^}]*\}\s*)"   # F3: { default as x }
        if re.search(r"^\s*import\s+(?!type\b)" + imp + r"from\s*['\"]" + re.escape(m.group(2)) + "['\"]", text, re.M):
            why.append(f'mock factory for default import {m.group(2)}')
    tick = 0
    for i, l in enumerate(lines):   # M3: a rename inside a string or template literal changes an expected value
        for m in list(_CALL_RE.finditer(l)) + list(_TYPE_RE.finditer(l)):
            pre = l[:m.start()]
            if (tick + pre.count('`')) % 2 or pre.count("'") % 2 or pre.count('"') % 2:
                why.append(f'rename inside a string at line {i + 1}')
                break
        tick += l.count('`')
    if why:
        return None, why
    has = lambda ls, t: any(re.search(rf'(?<![\w.]){t}\b', l) for l in ls)
    used = {t for t in set(JEST_TYPES.values()) if has(out, t) and not has(lines, t)}
    head = ["import { vi } from 'vitest';"] if any(re.search(r'(?<![\w.])vi\.', l) for l in out) else []   # L2
    head += [f"import type {{ {', '.join(sorted(used))} }} from 'vitest';"] if used else []
    return '\n'.join(head + out) + ('\n' if text.endswith('\n') else ''), []


def runner_port(text):
    """jest -> vitest port of a stored file. Returns (ported text or None, list of reasons)."""
    return runner_gate(text)


def port_check_runner(orig, ported):
    """L1: exact rule, ported == head + [runner_line(l) for l in orig], head = only the inserted vitest import lines.
    A syntax check only: it proves the text change, not the same runtime behaviour (M1, G3 and the $0 check cover that)."""
    a, b = orig.splitlines(), ported.splitlines()
    n = len(b) - len(a)
    body = [runner_line(l) for l in a]
    head = b[:n] if n >= 0 else []
    ok = (n >= 0 and b[n:] == body and len(set(head)) == len(head) and all(_HEAD_RE.fullmatch(h) for h in head)
          and orig.endswith('\n') == ported.endswith('\n'))
    bad = [h for h in head if not _HEAD_RE.fullmatch(h)] + [y for x, y in zip(body, b[max(n, 0):]) if x != y]
    diff = list(difflib.unified_diff(a, b, 'merge', 'tip', lineterm='', n=0))
    return {'ok': ok, 'diff': '\n'.join(diff), 'bad_lines': bad[:20], 'identical': a == b, 'head': n if ok else None,
            'kind': 'runner jest->vitest'}


# Failure parse (M3, H1, G2, G3). Titles: jest '● d › t'; vitest 'FAIL  file > d > t' and '× d > t 12ms'.
_HDR_JEST = re.compile(r'^\s*● (.+?)\s*$')
_HDR_VITEST = re.compile(r'^\s*FAIL\s+\S+\s+>\s+(.+?)\s*$')
_X_VITEST = re.compile(r'^\s*×\s+(.+?)\s*$', re.M)
_END = re.compile(r'^\s*(?:⎯{3,}|Test Suites:|Tests:|Test Files\s)')
_FRAME = re.compile(r'^\s*(?:at\s|❯\s).*?\(?(?:file://)?([^\s()]+?):(\d+):(\d+)\)?\s*$')
_ERR_OK = re.compile(r'^(?:AssertionError\b|expect\()')
_ERR_BAD = re.compile(r'snapshot|\[vitest\]|timed? ?out|timeout', re.I)


def _norm_title(x, dur=False):
    x = re.sub(r'\s*\(retry x\d+\)', '', x.strip())
    if dur:
        x = re.sub(r'(?:\s+\d+(?:\.\d+)?m?s)?$', '', x)
    return re.sub(r'\s*(?:›|>)\s*', ' > ', x).strip()


def _same_path(p, rel):
    p = re.sub(r'^\./', '', re.sub(r'^/repo/', '', p))
    return bool(rel) and (p == rel or rel.endswith('/' + p))


def _block_info(body, test_rel):
    ls = [l.strip() for l in body if l.strip()]
    head = ls[0] if ls else ''
    line = next((int(m.group(2)) for m in map(_FRAME.match, body) if m and _same_path(m.group(1), test_rel)), None)
    mt = re.match(r'expect\(.*?\)(?:\.\w+)*\.(\w+)\(', head)
    val = lambda k: next((m.group(1) for m in (re.match(rf'{k}(?: [a-z]+)*: (.*)$', l) for l in ls) if m), None)
    return {'err': head[:300], 'cls': 'assertion' if _ERR_OK.match(head) and not _ERR_BAD.search(head) else 'other', 'line': line,
            'matcher': mt.group(1) if mt else None, 'expected': (val('Expected') or '')[:300] or None,
            'received': (val('Received') or '')[:300] or None}


def fail_blocks(out, test_rel=None):
    """{title: {err, cls, line, matcher, expected, received}} per failing test. line = first stack frame in test_rel (None: no parse).
    Consecutive vitest FAIL headers share one error body. '● Console', titles that end in ':' and suite errors are skipped."""
    blocks, titles, body, started = {}, [], [], False

    def flush():
        info = _block_info(body, test_rel)
        for t in titles:
            blocks.setdefault(t, info)
    for l in out.splitlines():
        hj, hv = _HDR_JEST.match(l), _HDR_VITEST.match(l)
        if hj or hv:
            if started or hj:
                flush()
                titles, body, started = [], [], False
            t = _norm_title((hj or hv).group(1))
            if t and not (hj and (t in ('Test suite failed to run', 'Console') or t.endswith(':'))):
                titles.append(t)
        elif _END.match(l):
            flush()
            titles, body, started = [], [], False
        elif titles:
            body.append(l)
            started = started or bool(l.strip())
    flush()
    return blocks


def failed_titles(out):
    """Failing test titles (describe > test), the same form for jest and vitest output.
    f2: vitest prints a failing test twice, as 'FAIL file > d > t' (full title) and in the tree view as '× t 12ms' (leaf name
    only). A '×' name counts only if no full title equals it or ends with ' > ' + name (the full FAIL title is preferred)."""
    full = set(fail_blocks(out)) - {''}
    xs = {_norm_title(m.group(1), dur=True) for m in _X_VITEST.finditer(out)} - {''}
    return sorted(full | {x for x in xs if not any(f == x or f.endswith(' > ' + x) for f in full)})


def total_count(out):
    """G3: total test count (jest 'Tests: ... N total', vitest 'Tests  ... (N)'). None if not exactly one value."""
    v = {int(m.group(1)) for m in re.finditer(r'^\s*Tests:\s.*?(\d+) total\s*$', out, re.M)} | \
        {int(m.group(1)) for m in re.finditer(r'^\s*Tests\s+\d.*\((\d+)\)\s*$', out, re.M)}
    return v.pop() if len(v) == 1 else None


def failed_count(out):
    """F2-CHECK F1: failed test count from the summary (jest 'Tests: N failed', vitest 'Tests  N failed |'). None if not one value."""
    v = {int(m.group(1)) for m in re.finditer(r'^\s*Tests:?\s+(\d+) failed\b', out, re.M)}
    return v.pop() if len(v) == 1 else None


def same_signature(merge_sig, tip_sig):
    """Same failure: every assertion line of the merge signature is in the tip signature (diff lines are ignored)."""
    core = [s for s in merge_sig if not re.match(r'^[-+] ', s)] or list(merge_sig)
    return bool(core) and set(core) <= set(tip_sig)


def runner_change(tree, test_rel, cmd):
    """(merge runner, tip runner, tip command) when the package runner changed between merge and tip, else None.
    Detected from the package runner, never from a PR id."""
    from fa_verify import harness_cmd
    pd = R.pkg_of(tree, test_rel)
    tip_r = R.runner_of(tree, pd).get('runner') if pd else None
    cmd = cmd or ''
    merge_r = 'jest' if '/.bin/jest' in cmd else 'vitest' if '/.bin/vitest' in cmd else None
    if not tip_r or not merge_r or tip_r == merge_r:
        return None
    return merge_r, tip_r, harness_cmd(tree, test_rel)


PORTCHECK = HERE + 'fa-out/portcheck/result.json'   # written by fa_portcheck.py ($0 port check, RUNNERPORT-DECISION step 10)
SELF_SHA = hashlib.sha256(open(os.path.abspath(__file__), 'rb').read()).hexdigest()
_sha = lambda f: hashlib.sha256(open(HERE + f, 'rb').read()).hexdigest()
CODE_SHAS = {f: _sha(f) for f in ('fa_tip.py', 'fa_verify.py', 'run.py', 'fa_portcheck.py') if os.path.exists(HERE + f)}   # F5
OUT_KEEP = 6000   # output tail kept per run for the human read


def portcheck_state():
    """The $0 port check must be valid for this exact fa_tip.py; else every runner-port result -> STATUS UNKNOWN."""
    r = R.jload(PORTCHECK, {}) or {}
    st = {'file': PORTCHECK, 'valid': r.get('valid'), 'n_pass': r.get('n_pass'), 'same_code': r.get('fa_tip_sha') == SELF_SHA and r.get('code_shas') == CODE_SHAS}
    return r.get('valid') is True and st['same_code'], st


def tip_replay(files, test_rel, cmd, kind, merge_sig, port=None, tree=TIP_TREE, merge_tree=None, portcheck_gate=True):
    """files: {relpath: text} of the stored test files; test_rel: the test path in /repo; cmd: the merge command (/repo paths).
    port: optional {'from': old_rel, 'to': new_rel, 'text': ported text, 'cmd': new cmd} (paths and imports only).
    merge_tree: the PR's /repo tree; needed only for a runner port (the voted merge reference, $0 runs).
    portcheck_gate=False only for the positive controls of fa_portcheck.py."""
    from fa_verify import majority, sig8
    res = {'tip_sha': TIP_SHA, 'tree': tree, 'kind': kind, 'merge_sig': list(merge_sig)}
    if not os.path.exists(f'{tree}/.prep-ok'):
        return {**res, 'status': 'STATUS UNKNOWN', 'why': 'tip tree not prepared (fa_tip_prep.sh)'}
    if not cmd:
        return {**res, 'status': 'STATUS UNKNOWN', 'why': 'no merge command'}
    files = dict(files)
    rc_ = runner_change(tree, port['to'] if port else test_rel, cmd)   # L3: always checked
    if rc_ and port:
        return {**res, 'runner_change': f'{rc_[0]}->{rc_[1]}', 'status': 'STATUS UNKNOWN',
                'why': 'path port and runner change: no combined rule'}
    if rc_:
        return runner_replay(res, files, test_rel, cmd, merge_sig, rc_, tree, merge_tree, portcheck_gate)
    if port:
        pc = port_check(files.get(port['from'], ''), port['text'])
        res['port'] = pc
        if not pc['ok']:
            return {**res, 'status': 'STATUS UNKNOWN', 'why': 'port changes lines other than imports and paths'}
        files.pop(port['from'], None)
        files[port['to']] = port['text']
        test_rel, cmd = port['to'], port.get('cmd') or cmd
    else:
        res['port'] = {'ok': True, 'identical': True, 'diff': ''}
    if not merge_sig:
        return {**res, 'status': 'STATUS UNKNOWN', 'why': 'no merge failure signature'}

    def run1():
        rc, out = R.run_in_tree(tree, cmd, extra=files)
        return {'tip': R.classify(rc, out), 'tip_ran_ok': R.tests_ran_ok(out), 'tip_sig': sig8(out), 'tip_tail': out[-800:],
                'tip_titles': failed_titles(out)}

    def outcome(x):
        if x['tip'] == 'pass' and x['tip_ran_ok']:
            return 'pass'
        if x['tip'] == 'assertion':
            return 'same' if same_signature(merge_sig, x['tip_sig']) else 'different'
        return 'error'
    res['compare'] = 'failure signature'
    o, runs = majority([], outcome, run1, tie='error')   # D3: no 2-vote value -> error -> STATUS UNKNOWN
    status = {'same': 'OPEN', 'pass': 'CHANGED-LATER'}.get(o, 'STATUS UNKNOWN')
    why = {'different': 'fails at the tip with a different failure signature', 'error': 'load, build or other error at the tip'}.get(o)
    return {**res, 'status': status, 'why': why, 'outcome': o, 'test_rel': test_rel, 'cmd': cmd, 'n_runs': len(runs), 'runs': runs}


def runner_replay(res, files, test_rel, cmd, merge_sig, rc_, tree, merge_tree, portcheck_gate=True):
    """Runner-port branch of tip_replay (RUNNERPORT-DECISION). All text gates and port checks run before any docker run.
    OPEN (runner port): in every tip vote the failing-title set and the total count equal the voted merge reference, and per
    title the error is an assertion or matcher error at the mapped line (tip line - head lines == merge line). CHANGED-LATER
    (runner port): every tip vote passes with the merge total count. All else -> STATUS UNKNOWN."""
    from fa_verify import majority, sig8
    unk = lambda why, **kw: {**res, **kw, 'status': 'STATUS UNKNOWN', 'why': 'runner port: ' + why}
    merge_r, tip_r, tip_cmd = rc_
    res['runner_change'] = f'{merge_r}->{tip_r}'
    res['compare'] = 'runner port: titles, totals, error class, mapped line'
    if (merge_r, tip_r) != ('jest', 'vitest') or not tip_cmd:
        return unk(f'runner changed {merge_r}->{tip_r}: no port rule')
    if not merge_sig:
        return unk('no merge failure signature')
    if test_rel not in files:
        return unk('test file not in the stored files')
    ported, pcs, bad = {}, {}, []
    for rel, txt in sorted(files.items()):   # H2: port and gate every stored file
        if not PORT_EXT.search(rel):
            bad.append(f'{rel}: unsupported file type')
            continue
        t, why = runner_gate(txt)
        if why:
            bad += [f'{rel}: {w}' for w in why]
            continue
        pcs[rel] = port_check_runner(txt, t)
        if not pcs[rel]['ok']:
            bad.append(f'{rel}: port check failed')
        ported[rel] = t
    res['port'] = {'ok': not bad, 'kind': 'runner jest->vitest', 'files': pcs, 'reasons': bad}
    if bad:
        return unk('; '.join(bad[:5]))
    head = pcs[test_rel]['head']
    if not merge_tree or not os.path.exists(f'{merge_tree}/.prep-ok'):
        return unk('merge tree not available')
    if portcheck_gate:
        ok, res['portcheck'] = portcheck_state()
        if not ok:
            return unk('not validated by the $0 port check (fa_portcheck.py)')

    def mrun():   # M2: merge reference, original (unported) files, merge command
        rc, out = R.run_in_tree(merge_tree, cmd, extra=files)
        return {'merge': R.classify(rc, out), 'merge_sig': sig8(out), 'titles': failed_titles(out),
                'blocks': fail_blocks(out, test_rel), 'total': total_count(out), 'merge_out': out[-OUT_KEEP:]}
    mt, mruns = majority([], lambda x: frozenset(x['titles']), mrun, tie=None)
    res['merge_runs'] = mruns
    if not mt:
        return unk('no failing-title set with 2 votes at merge')
    if any(x['merge'] != 'assertion' or not same_signature(merge_sig, x['merge_sig']) for x in mruns):
        return unk('a merge vote does not show the merge failure signature')
    votes = [x for x in mruns if frozenset(x['titles']) == mt]
    ref = {}
    for t in sorted(mt):
        bs = [x['blocks'].get(t) for x in votes]
        if any(not b or b['cls'] != 'assertion' or b['line'] is None for b in bs) or len({b['line'] for b in bs}) != 1:
            return unk(f'merge failure of "{t}" is not one assertion at one line of the test file')
        ref[t] = bs[0]['line']
    totals = {x['total'] for x in votes}
    if len(totals) != 1 or None in totals:
        return unk('merge total test count not parsed or not stable')
    mtotal = totals.pop()
    res.update({'merge_titles': sorted(mt), 'merge_lines': ref, 'merge_total': mtotal, 'head_lines': head})
    files, cmd = ported, tip_cmd

    def run1():
        rc, out = R.run_in_tree(tree, cmd, extra=files)
        return {'tip': R.classify(rc, out), 'tip_ran_ok': R.tests_ran_ok(out), 'tip_sig': sig8(out), 'tip_tail': out[-800:],
                'tip_out': out[-OUT_KEEP:], 'tip_titles': failed_titles(out), 'tip_blocks': fail_blocks(out, test_rel),
                'tip_total': total_count(out), 'tip_failed': failed_count(out)}

    def compare(x):
        if x['tip'] == 'pass' and x['tip_ran_ok']:
            return ('pass', None) if x['tip_total'] == mtotal else ('different', 'total count differs')
        if x['tip'] != 'assertion':
            return 'error', x['tip']
        if set(x['tip_titles']) != set(mt):
            return 'different', 'failing-title set differs'
        if x['tip_failed'] != len(x['tip_titles']):   # F2-CHECK F1: a dropped '×' name must not hide a 2nd failing test
            return 'different', 'failed count differs from the title count'
        if x['tip_total'] != mtotal:
            return 'different', 'total count differs'
        for t in sorted(mt):
            b = x['tip_blocks'].get(t)
            if not b or b['cls'] != 'assertion':
                return 'different', f'"{t}": not an assertion or matcher error'
            if b['line'] is None or b['line'] - head != ref[t]:
                return 'different', f'"{t}": failing line does not map to the merge line'
        return 'same', None
    runs = [run1(), run1()]   # every vote must agree (H1, G3); a disagreement -> STATUS UNKNOWN
    for x in runs:
        x['outcome'], x['cmp'] = compare(x)
    outs = {x['outcome'] for x in runs}
    o = outs.pop() if len(outs) == 1 else 'unstable'
    status = {'same': 'OPEN (runner port)', 'pass': 'CHANGED-LATER (runner port)'}.get(o, 'STATUS UNKNOWN')
    why = {'different': 'runner port: ' + '; '.join(sorted({x['cmp'] for x in runs if x['cmp']})),
           'error': 'load, build or other error at the tip', 'unstable': 'runner port: tip votes disagree'}.get(o)
    res['g2'] = {t: {'merge': votes[0]['blocks'][t], 'tip': runs[0]['tip_blocks'].get(t)} for t in sorted(mt)}   # human read
    if o == 'same':
        res['human_read'] = 'required: same matcher, same expected value, same reason (merge vs tip) before "still present on n8n main"'
    return {**res, 'status': status, 'why': why, 'outcome': o, 'test_rel': test_rel, 'cmd': cmd, 'n_runs': len(runs), 'runs': runs}


def read_tree_diff(root):
    files = {}
    for side in ('repo', 'base'):
        r = f'{root}/{side}'
        for dp, _, fn in os.walk(r) if os.path.isdir(r) else []:
            for f in fn:
                rel = os.path.relpath(os.path.join(dp, f), r)
                if R.TESTFILE.search(rel) and not os.path.islink(os.path.join(dp, f)):
                    files.setdefault(rel, open(os.path.join(dp, f), errors='replace').read())
    return files


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, dflt=None: a[a.index(k) + 1] if k in a else dflt
    if a[0] == 'portcheck':
        print(json.dumps(port_check(open(a[1]).read(), open(a[2]).read()), indent=1))
    elif a[0] == 'verify-json':
        v = json.load(open(a[1]))
        rep = v['replay_merge']
        if not rep.get('reproduced'):
            raise SystemExit('not REPRODUCED at merge: no tip replay (FA-METHOD section 5, step 6)')
        from fa_verify import written_tests
        allf = written_tests(os.path.dirname(a[1]) + f"/keep/{v['role']}")
        want = v.get('replay_files') or rep.get('replay_files')   # D2/A1: the same files as the merge replay, no new selection
        assert want and all(k in allf for k in want), 'stored replay_files missing'
        files = {k: allf[k] for k in want}
        from fa_verify import SB
        v['tip'] = tip_replay(files, rep['test_rel'], rep['cmd'], rep['kind'], rep['signature'],
                              merge_tree=f"{SB.MX}{v['item']['pr']}/repo")
        R.jdump(v, a[1])
        print(v['tip']['status'], v['tip'].get('why'))
    elif a[0] == 'stored':
        root, tf, kind, sigf = a[1], a[2], a[3], a[4]
        files = read_tree_diff(root)
        rel = re.sub(r'^/(repo|base)/', '', os.path.normpath(tf))
        assert rel in files, f'{tf} not in {root}'
        port = None
        if opt('--port'):
            old, new = opt('--port').split('=', 1)
            port = {'from': old, 'to': new, 'text': open(opt('--port-file')).read() if opt('--port-file') else files[old],
                    'cmd': opt('--port-cmd')}
        r = tip_replay(files, rel, opt('--cmd'), kind, json.load(open(sigf)), port=port, merge_tree=opt('--merge-tree'))
        if opt('--out'):
            json.dump(r, open(opt('--out'), 'w'), indent=1)
        print(json.dumps({k: r.get(k) for k in ('status', 'why', 'outcome', 'n_runs')}))
        for x in r.get('runs', []):
            print(' run:', x['tip'], x['tip_ran_ok'], x['tip_sig'][:3])
    else:
        raise SystemExit(__doc__)
