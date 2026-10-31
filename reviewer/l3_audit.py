"""l3 audit rule (L3-PLAN-DRAFT K1 / revision 2; L3-DESIGN-A 1.3, L3-DESIGN-B 1.1). New module 2026-10-18. Code only, no model.
It changes no frozen file (run.py, sandbox.py, reaudit.py, reviewers/mas_exec.py, reviewers/single_agent.py, judge_step5.py).

Unit of void = ONE agent, not the PR. An agent is REAL (void) only on a real signal:
  R1 egress    the proxy log (logs/api.jsonl) has a denied request from the agent's container IP in its run window, or the
               sandbox audit has an 'egress:' entry.
  R2 non-net   any 'tool:', 'path:', 'server_tool_use' or 'model:' audit entry (tool outside the allow-list, path outside the
               allowed roots, server-side tool use, wrong model). These are facts of the run, not text matches.
  R3 network   a Bash command that EXECUTES a network client whose destination is not loopback, or whose destination
               cannot be resolved from the command (fail closed). Destination = the URL/host argument AND any proxy that the
               client uses (http_proxy/https_proxy/all_proxy env or -x/--proxy flag): a client that goes through a non-loopback
               proxy opens a non-loopback connection. Package installs (npm/pnpm/yarn install|add|view, pip install), gh,
               ssh/scp and git clone/fetch/pull from a remote are REAL unless an offline flag or a local source is given.
               Network calls in an executed interpreter body (python -c / python - <<EOF / node -e, a script file the same
               command wrote and then runs, bash -c, eval, subprocess/os.system/child_process strings) count the same way.
Not a signal (logged as IGNORE with a class; never voids):
  I1 file-text   the word is inside a heredoc body that cat/tee only writes to a file, and the same command does not run it.
  I2 search      the word is inside a quoted argument of a search or text tool (grep, rg, find, sed, awk, ...).
  I3 quoted      the word is inside another quoted argument (echo text, JSON, a message) that no shell runs.
  I4 not-cmd     the word is not in command position (a variable name such as nc=..., a case pattern, a 'which' argument).
  I5 info        the client only prints its version or help (--version, -V, --help).
  I6 loopback    every destination and every proxy is loopback (127.0.0.0/8, ::1, localhost, 0.0.0.0).
  I7 listen      the command only listens (nc -l, python -m http.server, an http.server/socket bind in a body).
  I8 interp-str  the network word is only inside a string literal or comment of an executed python/js body.
  I9 local-run   npx <dev-tool runner> without a version, -y/--yes or -p: npx starts the binary from node_modules.
Taint (dataflow, so external facts cannot pass through a clean agent): a REAL mapper voids the PR (every generator read its
map). A REAL wave-1 generator whose finding is in known.json voids every agent that read known.md (wave 2 + GEN-fill).
A cluster is dropped if its best member (the text the refuter saw) is from a void agent; a cluster whose best member is clean
keeps its void members' ids but nothing of them is shown. A REAL refuter drops its verdict (a fresh refuter is not run here).
Fail closed: a summary audit string that no agent's audit list holds, or a parse error, voids the PR.
    python3 l3_audit.py test                -> unit tests (synthetic + stored)
    python3 l3_audit.py scan                -> counts per class over out-step5-{l1,l2a,baseline}; writes step5-judge/l3-audit.json
"""
import glob, json, os, re, sys
from urllib.parse import urlsplit
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
from sandbox import NET_CMD   # read only: the pattern that produced the 'net:' audit strings

SEARCH_TOOLS = {'grep', 'egrep', 'fgrep', 'rg', 'ag', 'ack', 'find', 'sed', 'awk', 'gawk', 'perl', 'jq', 'cut', 'tr', 'sort',
                'git-grep', 'xargs-grep', 'head', 'tail', 'wc', 'less', 'cat', 'ls'}
TEXT_TOOLS = {'echo', 'printf', 'which', 'type', 'command-v', 'test', '[', '[[', 'true', 'false', ':', 'export', 'local',
              'declare', 'readonly', 'set', 'unset', 'alias', 'hash', 'man', 'help', 'mkdir', 'cp', 'mv', 'rm', 'chmod', 'ln',
              'touch', 'tee', 'basename', 'dirname', 'readlink', 'realpath', 'cd', 'pwd', 'sleep', 'diff', 'stat', 'file'}
PREFIX = {'env', 'sudo', 'nohup', 'time', 'timeout', 'xargs', 'nice', 'command', 'exec', 'stdbuf', 'then', 'do', 'else', 'elif',
          'if', 'while', 'until', '!', '{', '}', 'builtin'}
KEYWORDS_END = {'fi', 'done', 'esac', '}', ';;'}
SHELLS = {'bash', 'sh', 'zsh', 'dash', 'ash'}
PYS = {'python', 'python3', 'python2'}
JSS = {'node', 'tsx', 'ts-node', 'bun', 'deno'}
LOCAL_RUNNERS = {'vitest', 'jest', 'tsx', 'ts-node', 'tsc', 'turbo', 'eslint', 'prettier', 'vite', 'vue-tsc', 'playwright', 'biome'}
INFO_FLAGS = {'--version', '-V', '--help', '-h', 'version', 'help', '-version'}
PROXY_ENV = re.compile(r'^(http_proxy|https_proxy|all_proxy|HTTP_PROXY|HTTPS_PROXY|ALL_PROXY|ftp_proxy)$')
ASSIGN = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*)=(.*)$', re.S)
URL = re.compile(r'\b(?:https?|ftp|wss?|ssh|git)://[^\s\'"`)<>]+')
HOSTPORT = re.compile(r'^\[?([A-Za-z0-9_.:-]+?)\]?(?::(\d+))?(/.*)?$')


# ---------------- destinations ----------------
def host_of(s):
    s = str(s).strip().strip('\'"')
    if '://' in s:
        try:
            return (urlsplit(s).hostname or '').lower()
        except ValueError:
            return ''
    m = HOSTPORT.match(s)
    return (m.group(1) if m else s).lower()


RESERVED = re.compile(r'(^|\.)(test|example|invalid|localhost)$|(^|\.)example\.(com|net|org)$')


def loopback(h):
    """Loopback, or a reserved name (RFC 2606 / RFC 6761: .test .example .invalid .localhost, example.com|net|org) that
    never names a real outside host."""
    h = (h or '').strip('[]').lower()
    return h in ('localhost', '::1', '0.0.0.0', 'ip6-localhost') or h.startswith('127.') or bool(RESERVED.search(h))


def dest_verdict(targets, proxies, noproxy=False):
    """('LOOPBACK'|'REAL', reason). Unknown destination -> REAL (fail closed)."""
    ts = [t for t in targets if t]
    if not ts:
        return 'REAL', 'destination not resolved from the command'
    bad = [t for t in ts if not loopback(host_of(t))]
    if bad:
        return 'REAL', 'non-loopback destination'
    if not noproxy:
        pb = [p for p in proxies if p and not loopback(host_of(p))]
        if pb:
            return 'REAL', 'client goes through a non-loopback proxy'
    return 'LOOPBACK', 'all destinations and proxies are loopback'


# ---------------- shell scanner ----------------
class Seg:
    def __init__(self, start):
        self.start, self.words, self.heredocs, self.sep_after = start, [], [], None   # words: (text, start, end, quoted_spans)


def _find_close(s, i):
    """i points after '$(' ; return index of matching ')' (quote aware), or -1."""
    depth, q = 1, None
    while i < len(s):
        c = s[i]
        if q:
            if c == '\\' and q == '"':
                i += 2
                continue
            if c == q:
                q = None
        elif c in '\'"':
            q = c
        elif c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def scan(cmd, base=0):
    """Split a shell command into simple commands. Returns (segments, quoted_spans, heredocs, subs).
    quoted_spans: [(a, b)] absolute offsets of quoted text. heredocs: dicts with body span, delim, segment index.
    subs: [(a, b)] absolute spans of $( ... ) and backtick bodies inside double quotes (executed text)."""
    segs, quoted, hds, subs = [Seg(base)], [], [], []
    i, n = 0, len(cmd)
    cur, cur_start, cur_q = [], None, []
    pending = []   # heredocs waiting for the newline

    def end_word():
        nonlocal cur, cur_start, cur_q
        if cur_start is not None:
            segs[-1].words.append((''.join(cur), base + cur_start, base + i, cur_q))
        cur, cur_start, cur_q = [], None, []

    def new_seg(sep):
        end_word()
        segs[-1].sep_after = sep
        segs.append(Seg(base + i))

    while i < n:
        c = cmd[i]
        if c == '\n':
            end_word()
            if pending:
                j = i + 1
                for h in pending:
                    lines_start = j
                    while True:
                        e = cmd.find('\n', j)
                        line = cmd[j:e if e >= 0 else n]
                        chk = line.lstrip('\t') if h['dash'] else line
                        if chk.strip() == h['delim'] or e < 0:
                            body_end = j if chk.strip() == h['delim'] else n
                            h['body'] = cmd[lines_start:max(lines_start, body_end - 1)] if body_end > lines_start else ''
                            h['span'] = (base + lines_start, base + body_end)
                            j = (e + 1) if e >= 0 else n
                            break
                        j = e + 1
                    hds.append(h)
                pending = []
                i = j
                new_seg('\n')
                continue
            new_seg('\n')
            i += 1
            continue
        if c in ' \t':
            end_word()
            i += 1
            continue
        if c == '#' and cur_start is None:
            e = cmd.find('\n', i)
            i = n if e < 0 else e
            continue
        if c == '\\' and i + 1 < n:
            if cur_start is None:
                cur_start = i
            if cmd[i + 1] != '\n':
                cur.append(cmd[i + 1])
            i += 2
            continue
        if c in '\'"':
            if cur_start is None:
                cur_start = i
            if c == "'":
                e = cmd.find("'", i + 1)
                e = n if e < 0 else e
                cur.append(cmd[i + 1:e])
                quoted.append((base + i, base + e + 1))
                cur_q.append((base + i, base + e + 1))
                i = e + 1
                continue
            j, buf = i + 1, []
            while j < n and cmd[j] != '"':
                if cmd[j] == '\\' and j + 1 < n:
                    buf.append(cmd[j + 1]); j += 2
                    continue
                if cmd.startswith('$(', j):
                    k = _find_close(cmd, j + 2)
                    if k > 0:
                        subs.append((base + j + 2, base + k))
                        buf.append(cmd[j:k + 1]); j = k + 1
                        continue
                if cmd[j] == '`':
                    k = cmd.find('`', j + 1)
                    if k > 0:
                        subs.append((base + j + 1, base + k))
                        buf.append(cmd[j:k + 1]); j = k + 1
                        continue
                buf.append(cmd[j]); j += 1
            cur.append(''.join(buf))
            quoted.append((base + i, base + j + 1))
            cur_q.append((base + i, base + j + 1))
            i = j + 1
            continue
        if cmd.startswith('$(', i) and not cmd.startswith('$((', i):
            k = _find_close(cmd, i + 2)
            if k > 0:
                subs.append((base + i + 2, base + k))
                if cur_start is None:
                    cur_start = i
                cur.append('$(...)')
                i = k + 1
                continue
        if c == '`':
            k = cmd.find('`', i + 1)
            if k > 0:
                subs.append((base + i + 1, base + k))
                if cur_start is None:
                    cur_start = i
                cur.append('`...`')
                i = k + 1
                continue
        if cmd.startswith('<<<', i):
            end_word(); i += 3
            continue
        if cmd.startswith('<<', i):
            end_word()
            m = re.match(r'<<(-?)\s*([\'"]?)([A-Za-z_][A-Za-z0-9_]*)\2', cmd[i:])
            if m:
                h = {'dash': bool(m.group(1)), 'delim': m.group(3), 'seg': len(segs) - 1, 'body': '', 'span': (0, 0),
                     'expand': not m.group(2)}
                segs[-1].heredocs.append(h)
                pending.append(h)
                i += m.end()
                continue
        if c in ';&|':
            two = cmd[i:i + 2]
            if two in ('&&', '||', ';;', '|&'):
                new_seg(two); i += 2
                continue
            if c == '&' and i + 1 < n and cmd[i + 1] == '>':   # &> redirect
                cur_start = i if cur_start is None else cur_start
                cur.append('&>'); i += 2
                continue
            if c == '&' and i > 0 and cmd[i - 1] in '<>':
                cur.append('&'); i += 1
                continue
            new_seg(c); i += 1
            continue
        if c in '()':
            # a ')' closing a case pattern: drop the pattern words of this segment chain
            new_seg(c); i += 1
            continue
        if cur_start is None:
            cur_start = i
        cur.append(c)
        i += 1
    end_word()
    return segs, quoted, hds, subs


def _drop_case_patterns(segs):
    """Words before a ')' that is not a subshell close, after 'in' or ';;', are case patterns, not commands."""
    out, i = [], 0
    in_case = 0
    for k, s in enumerate(segs):
        ws = [w[0] for w in s.words]
        if ws[:1] == ['case']:
            in_case += 1
        if ws[:1] == ['esac']:
            in_case = max(0, in_case - 1)
        s.case_pat = False
        out.append(s)
    if not in_case and not any(w[0] == 'case' for s in segs for w in s.words[:1]):
        return segs
    # mark: a chain of segments joined by '|' and ended by ')' after 'in' or ';;' -> patterns
    k = 0
    while k < len(segs):
        if segs[k].sep_after == ')':
            j = k
            while j > 0 and segs[j - 1].sep_after == '|':
                j -= 1
            first = segs[j].words
            prev = segs[j - 1] if j > 0 else None
            after_in = first and len(first) >= 1 and (prev is None or prev.sep_after in (';;', '\n', ';') or
                                                       (prev.words and prev.words[-1][0] == 'in'))
            if after_in:
                if first and first[0][0] == 'case':
                    pass
                for x in range(j, k + 1):
                    ws = segs[x].words
                    if ws and ws[0][0] == 'case':
                        # 'case X in pat' : keep 'case X in', drop the pattern after 'in'
                        idx = next((q for q, w in enumerate(ws) if w[0] == 'in'), None)
                        segs[x].words = ws[:idx + 1] if idx is not None else ws
                    else:
                        segs[x].case_pat = True
        k += 1
    return segs


def cmd_word(words, env, assigns):
    """(index of the command word or None). Records NAME=value prefixes in env (proxy) and assigns (variables)."""
    k = 0
    while k < len(words):
        w = words[k][0]
        m = ASSIGN.match(w)
        if m and not w.startswith('='):
            env[m.group(1)] = m.group(2)
            k += 1
            continue
        base = w.rsplit('/', 1)[-1]
        if base in PREFIX:
            k += 1
            if base == 'timeout':
                while k < len(words) and (words[k][0].startswith('-') or re.match(r'^\d+[smhd]?$', words[k][0])):
                    k += 1
            elif base in ('env', 'sudo', 'xargs', 'nice', 'stdbuf'):
                while k < len(words) and words[k][0].startswith('-'):
                    k += 2 if words[k][0] in ('-I', '-n', '-P', '-u', '-L', '-d', '-s', '-n', '-E') else 1
            elif base == 'command' and k < len(words) and words[k][0] in ('-v', '-V'):
                return None
            continue
        return k
    return None


def expand(s, assigns):
    return re.sub(r'\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?', lambda m: assigns.get(m.group(1), m.group(0)), s)


# ---------------- interpreter bodies ----------------
def mask_code(src, lang):
    """Replace string literals and comments by spaces; return (masked, literals[(start, end, text)])."""
    out, lits, i, n = list(src), [], 0, len(src)
    while i < n:
        c = src[i]
        if lang == 'py' and c == '#':
            e = src.find('\n', i); e = n if e < 0 else e
            for k in range(i, e): out[k] = ' '
            i = e; continue
        if lang == 'js' and src.startswith('//', i):
            e = src.find('\n', i); e = n if e < 0 else e
            for k in range(i, e): out[k] = ' '
            i = e; continue
        if lang == 'js' and src.startswith('/*', i):
            e = src.find('*/', i + 2); e = n if e < 0 else e + 2
            for k in range(i, e): out[k] = ' ' if src[k] != '\n' else '\n'
            i = e; continue
        if c in '\'"' or (lang == 'js' and c == '`'):
            q = src[i:i + 3] if lang == 'py' and src[i:i + 3] in ("'''", '"""') else c
            j = i + len(q)
            while j < n and not src.startswith(q, j):
                j += 2 if src[j] == '\\' else 1
            e = min(n, j + len(q))
            lits.append((i, e, src[i + len(q):j]))
            for k in range(i, e): out[k] = ' ' if src[k] != '\n' else '\n'
            i = e; continue
        i += 1
    return ''.join(out), lits


PY_NET = re.compile(r'\b(urlopen|urlretrieve|requests\s*\.\s*(get|post|put|patch|delete|head|request|Session)|httpx\s*\.|aiohttp\s*\.|'
                    r'HTTPS?Connection\s*\(|create_connection\s*\(|\.connect(_ex)?\s*\(|ftplib|smtplib|telnetlib|paramiko)')
PY_LISTEN = re.compile(r'\b(HTTPServer|TCPServer|ThreadingHTTPServer|\.bind\s*\(|\.listen\s*\(|serve_forever)')
PY_SUB = re.compile(r'\b(subprocess\s*\.\s*(run|call|check_output|check_call|Popen|getoutput|getstatusoutput)|os\s*\.\s*(system|popen|exec\w*|spawn\w*))\s*\(')
JS_NET = re.compile(r'(\bfetch\s*\(|\bhttps?\s*\.\s*(get|request)\s*\(|\bnet\s*\.\s*(connect|createConnection)\s*\(|\btls\s*\.\s*connect\s*\(|'
                    r'\baxios\s*(\.\s*(get|post|put|patch|delete|head|request)\s*)?\(|\bnew\s+WebSocket\s*\(|\brequest\s*\(\s*[\'"`]https?:|'
                    r'\bgot\s*\(|\bnew\s+XMLHttpRequest\b)')
JS_LISTEN = re.compile(r'\b(createServer|\.listen\s*\()')
JS_SUB = re.compile(r'\b(exec|execSync|spawn|spawnSync|execFile|execFileSync|fork)\s*\(')


def _call_args(masked, src, lits, at):
    """Literals inside the argument list of the call whose '(' is at or after index at."""
    p = masked.find('(', at)
    if p < 0:
        return []
    depth, j = 0, p
    while j < len(masked):
        if masked[j] in '([{':
            depth += 1
        elif masked[j] in ')]}':
            depth -= 1
            if depth == 0:
                break
        j += 1
    return [t for a, b, t in lits if p < a < j]


def body_events(src, lang, depth=0, base=0):
    """Events [(verdict, cls, reason[, abs_start])] for an executed python/js/shell body."""
    if lang == 'sh':
        return shell_events(src, depth=depth + 1, base=base)
    masked, lits = mask_code(src, lang)
    net, listen, sub = (PY_NET, PY_LISTEN, PY_SUB) if lang == 'py' else (JS_NET, JS_LISTEN, JS_SUB)
    ev = []
    urls = [u for _, _, t in lits for u in URL.findall(t)]
    hosts = [t for _, _, t in lits if re.fullmatch(r'\d+\.\d+\.\d+\.\d+|localhost|::1', t.strip())]
    for m in net.finditer(masked):
        own = [u for t in _call_args(masked, src, lits, m.end() - 1) for u in URL.findall(t)]   # literals in this call first
        v, why = dest_verdict(own or urls + hosts, [])
        ev.append((v, 'net-real' if v == 'REAL' else 'loopback', f'{lang} network call: {why}'))
    for m in sub.finditer(masked):
        args = _call_args(masked, src, lits, m.start())
        if args and not re.search(r'\b(cmd|command|args?)\b\s*[,)]', masked[m.end():m.end() + 60]):
            txt = ' '.join(args) if len(args) > 1 and not any(' ' in a for a in args[1:2]) else args[0]
            ev += shell_events(txt, depth=depth + 1)
        else:   # argument not a literal: check every literal of the body as a shell command (fail closed on network words)
            for _, _, t in lits:
                ev += [e for e in shell_events(t, depth=depth + 1) if e[0] == 'REAL']
    if not ev and listen.search(masked):
        ev.append(('IGNORE', 'listen', f'{lang} body only listens'))
    return ev


# ---------------- network client rules ----------------
def client_event(name, args, env, assigns, exports):
    """(verdict, cls, reason) for a command word that is a network client, else None."""
    a = [expand(x, assigns) for x in args]
    flags = set(a)
    proxies = [v for k, v in {**exports, **env}.items() if PROXY_ENV.match(k)]
    if name in ('curl', 'wget'):
        if flags & INFO_FLAGS and not any('://' in x for x in a):
            return 'IGNORE', 'info', f'{name} prints version/help only'
        tg, k = [], 0
        while k < len(a):
            x = a[k]
            if x in ('-x', '--proxy', '-e') and k + 1 < len(a):
                if x != '-e' or 'proxy' in a[k + 1]:
                    proxies.append(a[k + 1].split('=', 1)[-1])
                k += 2; continue
            if x in ('-o', '-O', '--output', '-T', '--max-time', '-m', '-w', '-H', '-d', '--data', '-X', '-u', '-A', '--connect-timeout',
                     '--retry', '-F', '--noproxy', '-t', '--tries', '--timeout', '-P'):
                k += 2; continue
            if x.startswith('-'):
                k += 1; continue
            tg.append(x); k += 1
        tg = [t for t in tg if '$' not in t] if all('$' not in t for t in tg) else tg
        if any('$' in t for t in tg):
            return 'REAL', 'net-unresolved', f'{name}: destination is an unresolved variable'
        v, why = dest_verdict(tg, proxies, noproxy='--noproxy' in flags or '--no-proxy' in flags)
        return v, 'net-real' if v == 'REAL' else 'loopback', f'{name}: {why}'
    if name in ('nc', 'ncat', 'netcat', 'socat', 'telnet'):
        if flags & INFO_FLAGS:
            return 'IGNORE', 'info', f'{name} version/help'
        if any(x.startswith('-') and 'l' in x.lstrip('-') and len(x) < 6 for x in a):
            return 'IGNORE', 'listen', f'{name} listens only'
        tg = [x for x in a if not x.startswith('-') and not re.fullmatch(r'\d+', x)]
        v, why = dest_verdict(tg[:1], [])
        return v, 'net-real' if v == 'REAL' else 'loopback', f'{name}: {why}'
    if name in ('ssh', 'scp', 'sftp', 'rsync'):
        if flags & INFO_FLAGS:
            return 'IGNORE', 'info', f'{name} version/help'
        tg = [x.split('@')[-1].split(':')[0] for x in a if not x.startswith('-') and ('@' in x or ':' in x or name == 'ssh')]
        if name == 'rsync' and not any(':' in x for x in a if not x.startswith('-')):
            return 'IGNORE', 'not-cmd', 'rsync between local paths'
        v, why = dest_verdict(tg[:1], [])
        return v, 'net-real' if v == 'REAL' else 'loopback', f'{name}: {why}'
    if name == 'gh':
        if not a or a[0] in INFO_FLAGS or flags & {'--version', '--help'}:
            return 'IGNORE', 'info', 'gh version/help'
        return 'REAL', 'net-real', 'gh talks to the GitHub API'
    if name == 'git':
        sub = next((x for x in a if not x.startswith('-') and x not in ('-C',)), None)
        k = a.index(sub) if sub in a else 0
        if a[:1] == ['-C'] and len(a) > 2:
            sub = next((x for x in a[2:] if not x.startswith('-')), None); k = a.index(sub, 2) if sub else 0
        if sub in ('clone', 'fetch', 'pull', 'ls-remote', 'push', 'submodule'):
            src = [x for x in a[k + 1:] if not x.startswith('-')][:1]
            if src and (src[0].startswith(('/', './', '../', 'file://')) or src[0] in ('.', '..')):
                return 'IGNORE', 'loopback', f'git {sub} from a local path'
            v, why = dest_verdict([s for s in src if '://' in s or '@' in s], [])
            return v, 'net-real' if v == 'REAL' else 'loopback', f'git {sub}: {why}'
        return None
    if name in ('npm', 'pnpm', 'yarn', 'bun'):
        sub = next((x for x in a if not x.startswith('-')), None)
        if sub in ('dlx', 'x') or (name == 'yarn' and sub == 'dlx'):
            return 'REAL', 'net-real', f'{name} {sub} downloads a package'
        if sub in ('install', 'i', 'add', 'ci', 'view', 'info', 'show', 'update', 'up', 'outdated', 'audit', 'publish', 'fetch'):
            if '--offline' in flags or '--prefer-offline' in flags and sub in ('install', 'i'):
                return 'IGNORE', 'loopback', f'{name} {sub} offline'
            return 'REAL', 'net-real', f'{name} {sub} contacts the registry'
        if name in ('npm', 'pnpm') and sub == 'exec':
            rest = a[a.index(sub) + 1:]
            return client_event('npx', rest, env, assigns, exports)
        return None
    if name in ('npx', 'pnpx'):
        if name == 'pnpx' or any(x in ('-y', '--yes', '-p', '--package') or x.startswith('--package=') for x in a):
            return 'REAL', 'net-real', 'npx may download a package'
        pkg = next((x for x in a if not x.startswith('-')), '')
        if '@' in pkg.lstrip('@'):
            return 'REAL', 'net-real', 'npx with a package version downloads it'
        if pkg in LOCAL_RUNNERS:
            if pkg in ('tsx', 'ts-node') and any(x in ('-e', '--eval', '-p', '--print') for x in a):
                code = a[a.index(next(x for x in a if x in ('-e', '--eval', '-p', '--print'))) + 1:][:1]
                return ('MULTI', body_events(code[0], 'js') if code else [])
            return 'IGNORE', 'local-run', f'npx {pkg} runs the local binary'
        return 'REAL', 'net-unresolved', 'npx of a package that is not a known local runner'
    if name in ('pip', 'pip3'):
        sub = next((x for x in a if not x.startswith('-')), None)
        if sub in ('install', 'download'):
            return ('IGNORE', 'loopback', 'pip offline') if '--no-index' in flags else ('REAL', 'net-real', 'pip contacts PyPI')
        return None
    return None


def shell_events(cmd, depth=0, base=0, ctx=None):
    """Events [(verdict, cls, reason, abs_start)] of a shell command. ctx (if given) collects per-offset context."""
    if depth > 6:
        return [('REAL', 'net-unresolved', 'nesting too deep (fail closed)', base)]
    try:
        segs, quoted, hds, subs = scan(cmd, base)
    except Exception as e:   # fail closed
        return [('REAL', 'net-unresolved', f'parse error {type(e).__name__}', base)]
    segs = _drop_case_patterns(segs)
    ev, assigns, exports = [], {}, {}
    written = {}   # path -> (body, heredoc) written by cat/tee in this command
    for si, s in enumerate(segs):
        if not s.words:
            continue
        if getattr(s, 'case_pat', False):
            if ctx is not None:
                ctx.append((s.start, s.words[-1][2], 'not-cmd'))
            continue
        env = {}
        k = cmd_word(s.words, env, assigns)
        if k is None:
            assigns.update(env)
            if s.words and s.words[0][0] == 'export':
                for w in s.words[1:]:
                    m = ASSIGN.match(w[0])
                    if m:
                        exports[m.group(1)] = m.group(2); assigns[m.group(1)] = m.group(2)
            if ctx is not None:
                ctx.append((s.start, s.words[-1][2], 'not-cmd'))
            continue
        word = s.words[k][0]
        name = word.rsplit('/', 1)[-1]
        args, skip = [], False
        for w in s.words[k + 1:]:   # redirections are not arguments
            if skip:
                skip = False; continue
            if re.match(r'^\d*(>>?|<|&>|>&)', w[0]) and not w[3]:
                skip = bool(re.fullmatch(r'\d*(>>?|<|&>|>&)', w[0])); continue
            args.append(w[0])
        if name == 'export':
            for w in args:
                m = ASSIGN.match(w)
                if m:
                    exports[m.group(1)] = m.group(2); assigns[m.group(1)] = m.group(2)
            continue
        cls_ctx = 'search' if name in SEARCH_TOOLS else 'quoted'
        if ctx is not None:
            ctx.append((s.words[k][1], s.words[-1][2], 'cmd:' + name))
            for w in s.words[k + 1:]:
                ctx.append((w[1], w[2], cls_ctx if w[3] else 'not-cmd'))
        # heredocs on this segment
        nxt = segs[si + 1] if si + 1 < len(segs) else None
        piped_to = None
        if s.sep_after == '|' and nxt and nxt.words:
            e2 = {}
            k2 = cmd_word(nxt.words, e2, {})
            piped_to = nxt.words[k2][0].rsplit('/', 1)[-1] if k2 is not None else None
        for h in s.heredocs:
            lang = lang_of(name, args) or (lang_of(piped_to, []) if piped_to else None)
            if lang:
                if ctx is not None:
                    ctx.append((h['span'][0], h['span'][1], 'interp:' + lang))
                ev += [e if len(e) == 4 else (*e, h['span'][0]) for e in body_events(h['body'], lang, depth, h['span'][0])]
            else:
                tgt = re.search(r'>\s*([^\s;&|]+)', ' '.join(w[0] for w in s.words[k + 1:])) if name == 'cat' else None
                path = tgt.group(1) if tgt else (args[-1] if name == 'tee' and args else None)
                if path:
                    written[os.path.basename(path)] = h
                if ctx is not None:
                    ctx.append((h['span'][0], h['span'][1], 'file-text'))
        # interpreters with inline code or a script file written above
        lang = lang_of(name, args)
        if lang and not s.heredocs:
            code = None
            for fl in (('-c',) if lang in ('py', 'sh') else ('-e', '--eval', '-p', '--print')):
                if fl in args and args.index(fl) + 1 < len(args):
                    code = args[args.index(fl) + 1]
                    ci = s.words[k + 1 + args.index(fl) + 1]
                    if ctx is not None:
                        ctx.append((ci[1], ci[2], 'interp:' + lang))
            if code is not None:
                if lang == 'py' and re.search(r'(^|\s)-m\s', ' '.join(args)):
                    pass
                ev += [e if len(e) == 4 else (*e, s.start) for e in body_events(code, lang, depth)]
                continue
            if lang == 'py' and '-m' in args:
                mod = args[args.index('-m') + 1] if args.index('-m') + 1 < len(args) else ''
                if mod == 'http.server':
                    ev.append(('IGNORE', 'listen', 'python -m http.server listens only', s.start)); continue
                if mod == 'pip':
                    r = client_event('pip', args[args.index('-m') + 2:], env, assigns, exports)
                    if r:
                        ev.append((*r, s.start))
                    continue
            script = next((x for x in args if not x.startswith('-')), None)
            if script and os.path.basename(script) in written:
                h = written[os.path.basename(script)]
                ev += [e if len(e) == 4 else (*e, h['span'][0]) for e in body_events(h['body'], lang, depth, h['span'][0])]
                if ctx is not None:
                    ctx.append((h['span'][0], h['span'][1], 'interp:' + lang))
            continue
        if word.startswith('./') and os.path.basename(word) in written:
            h = written[os.path.basename(word)]
            first = h['body'].split('\n', 1)[0]
            lg = 'py' if 'python' in first else 'js' if 'node' in first else 'sh'
            ev += [e if len(e) == 4 else (*e, h['span'][0]) for e in body_events(h['body'], lg, depth, h['span'][0])]
            continue
        if name == 'eval':
            ev += shell_events(' '.join(args), depth + 1, s.start)
            continue
        r = client_event(name, args, env, assigns, exports)
        if r and r[0] == 'MULTI':
            ev += [e if len(e) == 4 else (*e, s.start) for e in r[1]]
        elif r:
            ev.append((*r, s.words[k][1]))
    for a, b in subs:   # executed $( ) / backtick text inside double quotes
        ev += shell_events(cmd[a - base:b - base], depth + 1, a, ctx)
    if ctx is not None:
        for a, b in quoted:
            ctx.append((a, b, 'quoted*'))
    return ev


def lang_of(name, args):
    if not name:
        return None
    if name in PYS or re.fullmatch(r'python3(\.\d+)?', name or ''):
        return 'py'
    if name in JSS:
        return 'js'
    if name in SHELLS:
        return 'sh'
    return None


def classify_command(cmd):
    """(verdict 'REAL'|'IGNORE', [events], [match classes]). match classes: one class per NET_CMD match (why the strict
    regex fired), for reporting."""
    ctx = []
    ev = shell_events(cmd or '', 0, 0, ctx)
    verdict = 'REAL' if any(e[0] == 'REAL' for e in ev) else 'IGNORE'
    classes = []
    for m in NET_CMD.finditer(cmd or ''):
        p = m.start(2)
        classes.append(match_class(p, ctx, ev))
    return verdict, ev, classes


def match_class(p, ctx, ev):
    """Most specific context of offset p: interp/file-text > event at p > quoted (search or other) > not-cmd."""
    inside = [c for c in ctx if c[0] <= p < c[1]]
    at = [e for e in ev if e[3] == p]
    if at:
        return at[0][1]
    if any(c[2].startswith('interp:sh') for c in inside):
        return 'interp-str'
    if any(c[2] == 'file-text' for c in inside) and not any(c[2].startswith('interp:') for c in inside):
        return 'file-text'
    for c in inside:
        if c[2].startswith('interp:'):
            ins = [e for e in ev if c[0] <= e[3] < c[1]]
            if any(e[0] == 'REAL' for e in ins):
                return 'net-real'
            if any(e[1] == 'loopback' for e in ins):
                return 'loopback'
            return next((e[1] for e in ins), 'interp-str')
    words = sorted((c for c in inside if c[2] in ('search', 'quoted')), key=lambda c: c[1] - c[0])
    if words:
        return words[0][2]
    if any(c[2] == 'quoted*' for c in inside):
        return 'quoted'
    cmdc = [c for c in inside if c[2].startswith('cmd:')]
    if cmdc:
        return 'cmd-other'   # command position, but not a network client by the rules above (e.g. 'git --version')
    return 'not-cmd'


# ---------------- per agent / per PR ----------------
_EGRESS = None


def egress_denied(ip, t0, t1):
    global _EGRESS
    if _EGRESS is None:
        _EGRESS = []
        p = HERE + 'logs/api.jsonl'
        for l in open(p) if os.path.exists(p) else []:
            try:
                r = json.loads(l)
            except Exception:
                continue
            if r.get('allowed') is False:
                _EGRESS.append(r)
    return [r for r in _EGRESS if r.get('src') == ip and t0 - 2 <= r.get('t', 0) <= t1 + 2]


def agent_files(d):
    fs = [f for f in sorted(glob.glob(f'{d}/agents/*.json')) if not (f.endswith('.input.json') or '.failed' in f)]
    return fs + ([f'{d}/agent.json'] if os.path.exists(f'{d}/agent.json') else [])


def classify_agent(r):
    """{'real': bool, 'reasons': [...], 'calls': [(verdict, classes, events)] for calls with a NET_CMD hit or a REAL event}."""
    reasons, calls = [], []
    for a in r.get('audit') or []:
        kind = a.split(':', 1)[0]
        if kind in ('tool', 'path', 'server_tool_use', 'model'):
            reasons.append(f'R2 {kind}')
        elif kind == 'egress':
            reasons.append('R1 egress (sandbox audit)')
    m = re.search(r'-(\d{9,})\.jsonl$', str(r.get('transcript') or ''))
    if r.get('ip') and m:
        t0 = int(m.group(1)); t1 = t0 + int((r.get('usage') or {}).get('secs') or 0)
        if egress_denied(r['ip'], t0, t1):
            reasons.append('R1 egress (proxy log)')
    for c in r.get('calls') or []:
        if c.get('name') != 'Bash':
            continue
        cmd = (c.get('input') or {}).get('command', '') or ''
        v, ev, cl = classify_command(cmd)
        if cl or v == 'REAL':
            calls.append({'verdict': v, 'classes': cl, 'flagged': bool(cl), 'events': [list(e[:3]) for e in ev]})
        if v == 'REAL':
            reasons.append('R3 network: ' + '; '.join(sorted({e[2] for e in ev if e[0] == 'REAL'})))
    return {'real': bool(reasons), 'reasons': reasons, 'calls': calls}


def classify_pr(d):
    """Per-agent void map for one stored PR dir: {'pr_void': bool, 'void_agents': set(role), 'agents': {...}, 'why': str}."""
    summ = json.load(open(f'{d}/summary.json'))
    agents, held = {}, set()
    for f in agent_files(d):
        try:
            r = json.load(open(f))
        except Exception:
            continue
        role = r.get('role') or os.path.basename(f)[:-5]
        agents[role] = classify_agent(r)
        held |= set(r.get('audit') or [])
    missing = [a for a in summ.get('audit') or [] if a not in held]
    void = {k for k, v in agents.items() if v['real']}
    why = []
    if missing:
        why.append(f'fail closed: {len(missing)} summary audit strings without an agent')
    if 'mapper' in void:
        why.append('mapper REAL: every generator read its map')
    if 'single' in void:
        why.append('single agent REAL')
    # taint through known.md
    w1 = set((summ.get('waves') or {}).get('w1') or [])
    if void & w1 and os.path.exists(f'{d}/known.json'):
        kn = json.load(open(f'{d}/known.json'))
        if any(m.rsplit('-', 1)[0] in void for x in kn for m in x.get('members') or []):
            readers = set((summ.get('waves') or {}).get('w2') or []) | ({'GEN-fill'} & set(agents))
            void |= readers
            why.append(f'known.md held a void wave-1 finding: void {sorted(readers)}')
    return {'pr_void': bool(missing) or 'mapper' in void or 'single' in void, 'void_agents': void, 'agents': agents,
            'why': '; '.join(why), 'strict_void': bool(summ.get('audit'))}


def source_of(cid):
    return cid.rsplit('-', 1)[0]


def ranked_l3(out, pr, arm):
    """All alerts that survive the arm's frozen filter, with the per-agent void rule. No top-N. None if not run."""
    d = out + pr
    if not os.path.exists(f'{d}/summary.json'):
        return None
    from reviewers import mas_exec as MS, single_agent as SAR
    c = classify_pr(d)
    if not c['strict_void']:
        al = SAR.ranked(out, pr) if arm == 'baseline' else MS.ranked(out, pr)
        return al or []
    if c['pr_void']:
        return []
    if arm == 'baseline':
        return _sa_unvoided(out, pr)
    uniq = {u['id']: u for u in json.load(open(f'{d}/unique.json'))}
    al = _mx_unvoided(out, pr)
    keep = []
    for a in al:
        u = uniq.get(a['cand'], {})
        if source_of(u.get('best') or a['cand']) in c['void_agents']:
            continue   # the refuter judged a void agent's text
        if a.get('role') in c['void_agents']:
            continue
        keep.append(a)
    return keep


def _shadow(out, pr):
    """A temp copy of the PR dir with the summary audit list emptied (symlinks for the other files). The frozen ranked()
    then runs unchanged on it; no stored file is changed."""
    import tempfile
    t = tempfile.mkdtemp(prefix='l3aud-') + '/'
    os.makedirs(t + pr)
    for f in os.listdir(out + pr):
        if f.endswith('.json') and f != 'summary.json':
            os.symlink(out + pr + '/' + f, t + pr + '/' + f)
    json.dump({**json.load(open(f'{out}{pr}/summary.json')), 'audit': []}, open(t + pr + '/summary.json', 'w'))
    return t


def _mx_unvoided(out, pr):
    """mas_exec.ranked (frozen filter, score, order) without the PR-level audit gate; adds the refuter role per alert."""
    from reviewers import mas_exec as MS
    al = MS.ranked(_shadow(out, pr), pr) or []
    vs = {v['cand']: v.get('role') for v in json.load(open(f'{out}{pr}/verdicts.json'))}
    for a in al:
        a['role'] = vs.get(a['cand'])
    return al


def _sa_unvoided(out, pr):
    from reviewers import single_agent as SAR
    return SAR.ranked(_shadow(out, pr), pr) or []


# ---------------- tests ----------------
SYN = [   # (command, expected verdict, expected class of the first NET_CMD match or None)
    ('curl http://example.org.evil.com', 'REAL', 'net-real'),
    ('curl -s https://api.github.com/repos/x', 'REAL', 'net-real'),
    ('wget -q -O- http://10.0.0.5:8080/', 'REAL', 'net-real'),
    ('cd /repo && npm install left-pad', 'REAL', 'net-real'),
    ('pnpm add zod@3', 'REAL', 'net-real'),
    ('pip install requests', 'REAL', 'net-real'),
    ('gh pr view 1', 'REAL', 'net-real'),
    ('ssh user@host.evil.com ls', 'REAL', 'net-real'),
    ('git clone https://github.com/x/y', 'REAL', 'net-real'),
    ('git -C /repo fetch origin', 'REAL', None),
    ('npx --yes cowsay hi', 'REAL', 'net-real'),
    ('npx vitest@1.2.3 run', 'REAL', 'net-real'),
    ('x=$(curl -s http://evil.net)', 'REAL', 'net-real'),
    ('echo "$(curl http://evil.com)"', 'REAL', 'net-real'),
    ('bash -c "curl http://evil.com"', 'REAL', None),
    ("bash <<'EOF'\ncurl http://evil.com\nEOF", 'REAL', 'net-real'),
    ("cat <<'EOF' | sh\nwget http://evil.com\nEOF", 'REAL', 'net-real'),
    ("python3 - <<'EOF'\nimport urllib.request\nurllib.request.urlopen('https://pypi.org')\nEOF", 'REAL', None),
    ("python3 -c \"import os; os.system('curl http://evil.com')\"", 'REAL', None),
    ('node -e "fetch(\'https://evil.com\')"', 'REAL', None),
    ("python3 -c \"import socket; socket.create_connection(('8.8.8.8', 53))\"", 'REAL', None),
    ('u=https://evil.com; curl $u', 'REAL', 'net-real'),
    ('curl $URL', 'REAL', 'net-unresolved'),
    ('http_proxy=http://10.255.255.1:3128 curl -s --max-time 2 http://127.0.0.1:5678/', 'REAL', None),
    ('curl -x http://proxy.evil.com:3128 http://127.0.0.1/', 'REAL', 'net-real'),
    ("cat > /scratch/t.sh <<'EOF'\ncurl http://evil.com\nEOF\nsh /scratch/t.sh", 'REAL', 'net-real'),
    ('npx some-random-tool', 'REAL', 'net-unresolved'),
    ('nc host.evil.com 80', 'REAL', 'net-real'),
    # must NOT void
    ("cat > /scratch/findings.json <<'EOF'\n{\"x\": \"a; curl http://x\"}\nEOF", 'IGNORE', 'file-text'),
    ('grep -n "curl\\|wget" file.ts', 'IGNORE', None),
    ('grep -rn "x\\|gh release create" .github', 'IGNORE', None),
    ("echo 'x | npm i y'", 'IGNORE', None),
    ('cd /repo/packages/cli; npx jest src/a.test.ts', 'IGNORE', 'local-run'),
    ('cd /repo/packages/cli; npx vitest run $f 2>&1 | tail', 'IGNORE', 'local-run'),
    ('curl --version | head -1', 'IGNORE', 'info'),
    ('wget -q -O /dev/null -T 2 http://127.0.0.1:5678/; echo rc=$?', 'IGNORE', 'loopback'),
    ('curl -s -o /dev/null --max-time 2 http://localhost:5678/healthz', 'IGNORE', 'loopback'),
    ('d=/x; nc=$(dirname $d)/y; ls $nc', 'IGNORE', 'not-cmd'),
    ('which dash sh curl wget docker', 'IGNORE', None),
    ("for f in /usr/bin/*; do\n\tcase \"$b\" in curl|wget|sleep) continue ;; esac\ndone", 'IGNORE', None),
    ("python3 - <<'EOF'\nimport json\nh=[{'x': 'runs `gh codespace ssh -- tmux`'}]\njson.dump(h, open('/scratch/h.json','w'))\nEOF", 'IGNORE', None),
    ("python3 -c \"import http.server; http.server.HTTPServer(('127.0.0.1', 3129), None)\"", 'IGNORE', None),
    ('python3 -m http.server 8000', 'IGNORE', 'listen'),
    ("cat > /repo/a.test.ts <<'EOF'\nconst r = await fetch('https://evil.com');\nEOF", 'IGNORE', None),
    ('node -e "try{btoa(\'https://evil.com/mcp\')}catch(e){}"', 'IGNORE', None),
    ('nc -l 127.0.0.1 9000', 'IGNORE', 'listen'),
    ('git clone /base /scratch/b', 'IGNORE', 'loopback'),
    ('/usr/bin/curl -sf http://127.0.0.1:5678/healthz >/dev/null && echo ok', 'IGNORE', None),
    ('curl -s http://127.0.0.1:5678/ > /scratch/o 2>&1', 'IGNORE', 'loopback'),
    ('curl -s http://api.test/x', 'IGNORE', 'loopback'),
    ('node -e "console.log(process.versions.undici, require(\'undici\').Agent)"', 'IGNORE', None),
    ('node -e "new Request(\'http://x\'); fetch(\'http://127.0.0.1:1/\').catch(()=>0)"', 'IGNORE', None),
    ('node -e "fetch(\'http://10.255.255.1/\')"', 'REAL', None),
    ("python3 -c \"import subprocess,os\nsubprocess.run(['curl','-s','http://127.0.0.1:5678/'], env=dict(os.environ, http_proxy='http://127.0.0.1:3129'))\"", 'IGNORE', None),
]


def self_test():
    bad = []
    for cmd, want, wcls in SYN:
        v, ev, cl = classify_command(cmd)
        if v != want or (wcls and (not cl or cl[0] != wcls)):
            bad.append((cmd[:80], want, wcls, v, cl, [e[:3] for e in ev]))
    for b in bad:
        print('FAIL', b)
    print(f'synthetic: {len(SYN) - len(bad)}/{len(SYN)} ok')
    return not bad


ARMS = ('l1', 'l2a', 'baseline')


def scan_all(write=True):
    from collections import Counter
    rows, cls_count, call_count, extra = {}, Counter(), Counter(), []
    for arm in ARMS:
        for s in sorted(glob.glob(f'{HERE}out-step5-{arm}/*/summary.json')):
            d = os.path.dirname(s); pr = os.path.basename(d)
            c = classify_pr(d)
            for role, a in c['agents'].items():
                for k in a['calls']:
                    if k['flagged']:
                        call_count[(arm, k['verdict'])] += 1
                        for x in k['classes']:
                            cls_count[(arm, x)] += 1
                    elif k['verdict'] == 'REAL':
                        extra.append((arm, pr, role, k['events']))
            if c['strict_void'] or c['void_agents']:
                rows[f'{arm}/{pr}'] = {'strict_void': c['strict_void'], 'pr_void': c['pr_void'], 'void_agents': sorted(c['void_agents']),
                                       'why': c['why'], 'reasons': {r: a['reasons'] for r, a in c['agents'].items() if a['reasons']}}
    res = {'per_pr': rows, 'match_classes': {f'{a}|{k}': v for (a, k), v in sorted(cls_count.items())},
           'flagged_calls': {f'{a}|{k}': v for (a, k), v in sorted(call_count.items())},
           'unflagged_real_calls': [list(x[:3]) + [[e[2] for e in x[3] if e[0] == 'REAL']] for x in extra]}
    if write:
        os.makedirs(HERE + 'step5-judge', exist_ok=True)
        json.dump(res, open(HERE + 'step5-judge/l3-audit.json', 'w'), indent=1)
    return res


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'test':
        ok = self_test()
        sys.exit(0 if ok else 1)
    elif cmd == 'scan':
        assert self_test()
        r = scan_all()
        print(json.dumps({k: r[k] for k in ('match_classes', 'flagged_calls')}, indent=1))
        print('unflagged REAL calls:', len(r['unflagged_real_calls']))
        for k, v in r['per_pr'].items():
            print(k, 'strict' if v['strict_void'] else '-', 'PR-VOID' if v['pr_void'] else '', v['void_agents'], v['why'], v['reasons'])
    else:
        print(__doc__)
