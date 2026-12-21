"""Run one Claude Code agent in the execution sandbox.
- Its own writable reflink copy of the PR's merge tree at /repo and parent tree at /base (no .git, no history), /scratch, /pr ro.
- Network: internal docker network mx-internal; the only exit is mx-egress = api_proxy.py (adds the real token, forwards only to
  api.anthropic.com, refuses server-side tools). Agents hold a dummy token only.
- No host settings or memory (--setting-sources '', empty HOME), no MCP, web tools disallowed.
- Full transcript saved; audit: tools, server tools, network commands, paths, model pin, denied egress from this container's IP.
- Files the agent created/changed in /repo or /base are kept (keep_dir/tree-diff/{repo,base}/...) so the harness can replay tests."""
import json, os, re, shutil, subprocess, tempfile, threading, time, uuid

MX = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/ci-work/mx/'
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
IMAGE = 'agentic-pr-pilot-claude-bridge'
MODEL_PIN = 'claude-opus-5-5'
# network tools only in command position (start, after ; & | && || $( or a pipe), not inside grep patterns
NET_CMD = re.compile(r'(^|[;&|(]\s*|\$\(\s*|\bxargs\s+|\benv\s+|\bsudo\s+)(curl|wget|nc|ncat|ssh|scp|gh|git\s+(clone|fetch|pull|ls-remote)|'
                     r'npm\s+(view|info|show|install|i)\b|pnpm\s+(view|info|add|install|i)\b|npx\s|pip\s+(install|download)|python3?\s+-m\s+http)', re.M)
ALLOWED_TOOLS = ('Read', 'Grep', 'Glob', 'Bash', 'Write')
ROOTS = re.compile(r'^/(repo|base|tmp|scratch|pr)(/|$)')
_proxy_lock = threading.Lock()
# VALREC-DECISION F1 (M1): a quota or API stop is an infra failure, never a reviewer result
QUOTA_RX = re.compile(r'usage limit|hit your limit|limit reached|rate[ _-]?limit|\b(429|529)\b|overloaded|API Error|authentication|OAuth|credit balance', re.I)
OK_SUBTYPES = ('error_max_turns', 'error_max_budget_usd')


def quota_hit(ev, final, err):
    """True if the run was stopped by quota, rate limit, overload or auth (VALREC-DECISION F1). The result text is checked only
    when the CLI marks the result as an error, so a finding that mentions "rate limit" in n8n code is never an infra fail."""
    if any(e.get('type') == 'rate_limit_event' and (e.get('rate_limit_info') or {}).get('status') == 'rejected' for e in ev):
        return True
    for e in ev:
        m = e.get('message') or {}
        if e.get('type') == 'assistant' and m.get('model') == '<synthetic>':
            txt = ' '.join(str(c.get('text') or '') for c in m.get('content') or [] if isinstance(c, dict))
            if QUOTA_RX.search(txt):
                return True
    if final and final.get('is_error') and final.get('subtype') not in OK_SUBTYPES and QUOTA_RX.search(str(final.get('result'))[:400]):
        return True
    if (not final or final.get('is_error')) and QUOTA_RX.search(str(err or '')[-2000:]):
        return True
    return False


def last_rate_limit(ev):
    """W (seven_day), H (five_hour), status and resetsAt of the last rate_limit_event, or None."""
    rl = [e.get('rate_limit_info') or {} for e in ev if e.get('type') == 'rate_limit_event']
    if not rl:
        return None
    r = rl[-1]
    w = (r.get('unifiedWindows') or {})
    return {'status': r.get('status'), 'W': (w.get('seven_day') or {}).get('utilization'), 'H': (w.get('five_hour') or {}).get('utilization'),
            'resetsAt': r.get('resetsAt'), 'W_resetsAt': (w.get('seven_day') or {}).get('resetsAt')}


def ensure_proxy():
    """mx-egress = api_proxy.py: the only exit of mx-internal; holds the real token, refuses server-side tools."""
    with _proxy_lock:
        up = subprocess.run(['docker', 'ps', '-q', '-f', 'name=^mx-egress$'], capture_output=True, text=True).stdout.strip()
        if up:
            return
        if subprocess.run(['docker', 'network', 'inspect', 'mx-internal'], capture_output=True).returncode != 0:
            subprocess.run(['docker', 'network', 'create', '--internal', 'mx-internal'], check=True, capture_output=True)
        subprocess.run(['docker', 'rm', '-f', 'mx-egress'], capture_output=True)
        os.makedirs(HERE + 'logs', exist_ok=True)
        td = tempfile.mkdtemp(prefix='.tokdir-', dir=HERE)
        os.chmod(td, 0o700)
        line = [l for l in open(os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/n8n/.env') if l.startswith('CLAUDE_CODE_OAUTH_TOKEN=')][0]
        fd = os.open(f'{td}/t', os.O_WRONLY | os.O_CREAT, 0o600); os.write(fd, line.encode()); os.close(fd)
        try:
            subprocess.run(['docker', 'run', '-d', '--name', 'mx-egress', '--network', 'bridge', '-v', f'{HERE}api_proxy.py:/app/api_proxy.py:ro',
                            '-v', f'{td}:/secret:ro', '-v', f'{HERE}logs:/log', '--user', f'{os.getuid()}:{os.getgid()}', IMAGE,
                            'python3', '/app/api_proxy.py', '/secret/t', '/log/api.jsonl'], check=True, capture_output=True)
            subprocess.run(['docker', 'network', 'connect', 'mx-internal', 'mx-egress'], check=True, capture_output=True)
            time.sleep(3)   # the proxy reads the token at start; then the file is deleted
        finally:
            shutil.rmtree(td, ignore_errors=True)


def audit(calls, events, final):
    bad = []
    for c in calls:
        name, inp = c['name'], c.get('input') or {}
        if name not in ALLOWED_TOOLS:
            bad.append(f'tool:{name}')
        if name == 'Bash' and NET_CMD.search(inp.get('command', '')):
            bad.append('net:' + inp.get('command', '')[:160])
        for k in ('file_path', 'path'):
            v = inp.get(k)
            if v and not ROOTS.match(os.path.normpath(os.path.join('/repo', str(v)))):
                bad.append(f'path:{v}')
    if any(c.get('type') in ('server_tool_use', 'web_search_tool_result') for e in events if e.get('type') == 'assistant'
           for c in e['message'].get('content', [])):
        bad.append('server_tool_use')
    models = set((final.get('modelUsage') or {}).keys())
    other = {m for m in models if not (m == MODEL_PIN or MODEL_PIN.startswith(m) or m.startswith('claude-haiku'))}
    if other:   # family aliases (claude-opus-5) and internal haiku helper calls are fine
        bad.append('model:' + ','.join(sorted(other)))
    return bad


def container_ip(name, stop):
    for _ in range(60):
        if stop.is_set():
            return None
        r = subprocess.run(['docker', 'inspect', '-f', '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}', name], capture_output=True, text=True)
        ip = r.stdout.strip()
        if ip:
            return ip
        time.sleep(1)
    return None


def denied_egress(ip, t0, t1):
    if not ip or not os.path.exists(HERE + 'logs/api.jsonl'):
        return []
    out = []
    for l in open(HERE + 'logs/api.jsonl'):
        try:
            r = json.loads(l)
        except Exception:
            continue
        if r.get('src') == ip and t0 - 2 <= r.get('t', 0) <= t1 + 2 and r.get('allowed') is False:
            out.append(r.get('why') or r.get('path'))
    return out


def harvest(work, keep, start):
    """Copy files created or modified by the agent inside /repo and /base (mtime after start; node_modules excluded)."""
    for side in ('repo', 'base'):
        root = f'{work}/{side}'
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in ('node_modules', '.turbo', 'dist', 'coverage', '.vite', '.cache')]
            for f in fn:
                p = os.path.join(dp, f)
                try:
                    if os.path.getmtime(p) > start and not os.path.islink(p) and os.path.getsize(p) < 2_000_000 and not f.endswith('junit.xml'):
                        dst = f'{keep}/tree-diff/{side}/{os.path.relpath(p, root)}'
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        shutil.copy2(p, dst)
                except OSError:
                    pass


def run_agent(pr, role, system, prompt, model=MODEL_PIN, effort='high', max_turns=60, timeout=3600, tag='', prdir=None, budget=6.0, keep_dir=None):
    """Returns dict(output, is_error, infra_fail, calls, audit, usage, transcript). Tree copies are deleted afterwards."""
    ensure_proxy()
    src = MX + pr
    uid = uuid.uuid4().hex[:6]
    work = f'{src}/agents/{role}-{uid}'
    name = f'mx-{pr}-{re.sub(r"[^a-zA-Z0-9_.-]", "-", role)}-{uid}'
    os.makedirs(work)
    for side in ('repo', 'base'):
        subprocess.run(['cp', '-a', '--reflink=always', f'{src}/{side}', f'{work}/{side}'], check=True)
    os.makedirs(f'{work}/scratch')
    time.sleep(1.1)   # mtime resolution: everything after this is the agent's
    t0 = time.time()
    stop = threading.Event()
    ipbox = {}
    th = threading.Thread(target=lambda: ipbox.update(ip=container_ip(name, stop)), daemon=True)
    timed_out = False
    try:
        th.start()
        p = subprocess.run(['docker', 'run', '--rm', '-i', '--name', name, '--network', 'mx-internal',
                            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--pids-limit', '4096',
                            '-e', 'ANTHROPIC_BASE_URL=http://mx-egress:8080', '-e', 'CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-sandbox-dummy', '-e', 'HOME=/tmp/home', '-e', 'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1',
                            '-e', 'DISABLE_TELEMETRY=1', '-e', 'NODE_OPTIONS=--no-experimental-webstorage', '-e', 'N8N_LOG_LEVEL=silent',
                            '-e', 'DB_TYPE=sqlite', '-e', 'DB_SQLITE_POOL_SIZE=4', '-e', 'CI=true',
                            '--user', f'{os.getuid()}:{os.getgid()}', '-v', f'{work}/repo:/repo', '-v', f'{work}/base:/base',
                            '-v', f'{work}/scratch:/scratch'] + (['-v', f'{prdir}:/pr:ro'] if prdir else []) +
                           ['-w', '/repo', '--memory', '12g', '--cpus', '4', IMAGE,
                            'bash', '-c', 'mkdir -p /tmp/home && exec claude "$@"', 'claude',
                            '-p', '--model', model, '--effort', effort, '--tools', ','.join(ALLOWED_TOOLS),
                            '--disallowedTools', 'WebFetch,WebSearch,Task,Agent,Edit,NotebookEdit', '--strict-mcp-config', '--setting-sources', '',
                            '--no-session-persistence', '--max-turns', str(max_turns), '--max-budget-usd', str(budget), '--append-system-prompt', system,
                            '--output-format', 'stream-json', '--verbose'],
                           input=prompt, capture_output=True, text=True, timeout=timeout)
        out, err = p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        timed_out = True
        out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or '')
        err = 'TIMEOUT'
    finally:
        stop.set()
        subprocess.run(['docker', 'rm', '-f', name], capture_output=True)   # kills an orphaned container after a timeout
        if keep_dir:
            try:
                shutil.copytree(f'{work}/scratch', f'{keep_dir}/scratch', dirs_exist_ok=True, symlinks=True)
                harvest(work, keep_dir, t0)
            except Exception as e:
                err = (err if 'err' in dir() else '') + f' keep_failed:{e}'
        shutil.rmtree(work, ignore_errors=True)
    t1 = time.time()
    ev = []
    for l in out.splitlines():
        if l.startswith('{'):
            try:
                ev.append(json.loads(l))
            except Exception:
                pass
    calls = [c for e in ev if e.get('type') == 'assistant' for c in e['message'].get('content', []) if c.get('type') == 'tool_use']
    final = next((e for e in reversed(ev) if e.get('type') == 'result'), {})
    os.makedirs(HERE + 'transcripts', exist_ok=True)
    tp = f'{HERE}transcripts/{pr}-{tag}{role}-{int(t0)}.jsonl'
    with open(tp, 'w') as f:
        f.write(out)
    usd = final.get('total_cost_usd')
    if usd is None:
        usd = budget if (timed_out or calls) else 0.0   # no result event: assume the worst case if the agent did work
    q = quota_hit(ev, final, err)   # VALREC F1
    bad = audit(calls, ev, final)
    den = denied_egress(ipbox.get('ip'), t0, t1)
    if den:
        bad.append('egress:' + ','.join(sorted(set(den)))[:200])
    return {'output': final.get('result', '') or '', 'is_error': bool(final.get('is_error')) or not final, 'subtype': final.get('subtype'),
            'infra_fail': ((not final) and not calls) or q, 'quota': q, 'rate_limit': last_rate_limit(ev), 'timed_out': timed_out, 'stderr': err[-500:],
            'calls': [{'name': c['name'], 'input': c.get('input')} for c in calls], 'audit': bad, 'ip': ipbox.get('ip'),
            'models': sorted((final.get('modelUsage') or {}).keys()),
            'usage': {'usd': usd, 'turns': final.get('num_turns'), 'secs': round(t1 - t0)}, 'transcript': tp}
