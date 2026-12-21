#!/usr/bin/env python3
"""mas-service: our multi-agent reviewer (MAS l1) and the FA reproduction as a small local HTTP service for n8n.

    python3 mas_service.py [--allow-paid] [--stub] [--socket PATH] [--tcp 127.0.0.1:8093]

It listens on a Unix socket (default: n8n/mas-service/run/mas.sock). The compose service "mas-relay" forwards
http://mas-relay:8093 in the compose network to this socket. No port is published on the host.
Without --allow-paid every job is a $0 dry run (fetch, prep, S0, plan; no agent). --stub gives fixed answers (for n8n tests).
One job at a time. Each job is a subprocess: research/.../mas-exec/prcheck_run.py (quota gate; cap $40 for l1, $14 for l3.1).

  POST /review     {"pr": 41069, "reviewer": "l1", "operatorW": 0.5}  -> 202 {"id", "status"} | 409 busy | 429 quota | 400
                   reviewer: "l1" (default, as before) or "l3.1" (prcheck_l3v1.py, cap $14); "variant" is the old name
  GET  /review/<id>                                                    -> status, phase, cost, top-3 alerts
  POST /reproduce  {"pr": 41069, "alert_index": 1, "operatorW": 0.5}   -> 202 {"id"} | 409 | 429 | 400 (key of the last done review)
  GET  /reproduce/<id>                                                 -> status, FA result
  GET  /health                                                         -> mode, busy job, quota gate
"""
import json, os, re, socketserver, subprocess, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
MAS = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/v3/mas-exec/'
RUNNER = MAS + 'prcheck_run.py'
JOBS = HERE + 'jobs/'
DONE = ('done', 'dry-done', 'skipped', 'failed', 'refused', 'stopped')
L1 = MAS + 'prcheck-out/l1/'
OUT_OF = {'l1': L1, 'l3.1': MAS + 'prcheck-out/l3v1/'}   # agent spend per reviewer (usd_so_far)
REVIEWERS = tuple(OUT_OF)
LOCK = threading.Lock()
CFG = {'paid': False, 'stub': False}
sys.path.insert(0, MAS)


def jload(p, default=None):
    try:
        return json.load(open(p)) if os.path.exists(p) else default
    except json.JSONDecodeError:
        return default


def jdump(o, p):
    t = f'{p}.tmp'
    with open(t, 'w') as fh:
        json.dump(o, fh, indent=1)
    os.replace(t, p)


def gate(w):
    import prcheck_run as PR   # stdlib + quota.py only; run.py is not imported here
    return PR.gate(w)


def busy():
    """The running job, or None. A job is running while its worker process lives."""
    for f in sorted(os.listdir(JOBS)):
        if not f.endswith('.json') or f.endswith('.result.json'):
            continue
        j = jload(JOBS + f) or {}
        if j.get('status') in DONE:
            continue
        pid = j.get('pid')
        if pid and os.path.exists(f'/proc/{pid}'):
            return j
        if not CFG['stub'] and j.get('status') == 'running':   # worker gone without a result: close the job
            finish(j['id'], None)
    return None


def spent(key, out=L1):
    a = f"{out}{key}/agents" if key else None
    tot = 0.0
    for f in os.listdir(a) if a and os.path.isdir(a) else []:
        if f.endswith('.json') or '.failed' in f:
            try:
                tot += (json.load(open(f'{a}/{f}')).get('usage') or {}).get('usd') or 0
            except Exception:
                pass
    return round(tot, 2)


def finish(jid, rc):
    j = jload(f'{JOBS}{jid}.json')
    r = jload(f'{JOBS}{jid}.result.json')
    j['finished'] = time.strftime('%F %T')
    j['rc'] = rc
    if r:
        j.update({k: v for k, v in r.items() if k not in ('id', 'job', 'pid')})
    else:
        j['status'] = 'failed'
        j['error'] = 'worker ended without a result: ' + log_tail(jid, 2)
    jdump(j, f'{JOBS}{jid}.json')


def log_tail(jid, n=3):
    p = f'{JOBS}{jid}.log'
    if not os.path.exists(p):
        return ''
    lines = [l for l in open(p, errors='replace').read().splitlines() if l.strip() and not l.startswith('RESULT ')]
    return ' | '.join(l[:200] for l in lines[-n:])


def start(kind, args, rec):
    jid = f"{kind[:3]}-{rec['pr']}-{time.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4]}"
    rec.update({'id': jid, 'job': kind, 'status': 'running', 'phase': 'started', 'started': time.strftime('%F %T'),
                'paid': CFG['paid'], 'stub': CFG['stub']})
    if CFG['stub']:
        jdump(rec, f'{JOBS}{jid}.json')
        return rec
    cmd = [sys.executable, RUNNER, kind, *args, '--result', f'{JOBS}{jid}.result.json'] + (['--go'] if CFG['paid'] else [])
    if rec.get('operatorW') is not None:
        cmd += ['--w-now', str(rec['operatorW'])]
    log = open(f'{JOBS}{jid}.log', 'w')
    p = subprocess.Popen(cmd, cwd=MAS, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    rec['pid'] = p.pid
    jdump(rec, f'{JOBS}{jid}.json')
    threading.Thread(target=lambda: finish(jid, p.wait()), daemon=True).start()
    return rec


STUB_ALERTS = [
    {'rank': 1, 'cand': 'GEN-1-0', 'claim': 'STUB: null mapped value skips validation also for required fields',
     'file': 'packages/core/src/execution-engine/node-execution-context/utils/validate-value-against-schema.ts', 'line': 42,
     'score': 75.0, 'families': 2, 'verdict': 'CONFIRMED_BY_EXECUTION', 'confirmed_by_execution': True,
     'rerun': {'ok': True, 'why': None, 'kind': 'regression'}, 'trigger': 'STUB trigger', 'wrong_outcome': 'STUB outcome'},
    {'rank': 2, 'cand': 'L-logic-1', 'claim': 'STUB: second claim', 'file': 'packages/core/src/x.ts', 'line': 7, 'score': 60.0,
     'families': 1, 'verdict': 'UNREFUTED', 'confirmed_by_execution': False, 'rerun': None, 'trigger': 't', 'wrong_outcome': 'w'}]
STUB_L3V1 = {
    'reviewer': 'l3.1', 'usd': 0.0, 'secs': 1, 'n_ideas': 9, 'n_alerts_all': 4, 'n_shown': 3, 'lenses': ['DTO'],
    'capped_agents': [], 'prompt_sha': 'stub', 'code_sha': 'stub', 'cap_usd': 14.0, 'n_tested': 1, 'n_untested': 3,
    'alerts': [{'rank': 1, 'iid': 'Istub0001', 'tier': 'T', 'state': 'SHOWN-T',
                'file': 'packages/core/src/execution-engine/node-execution-context/utils/validate-value-against-schema.ts',
                'line': 42, 'problem': 'STUB: When a required field maps to null, the run goes on instead of a validation error.',
                'evidence': 'test: /repo/packages/core/src/x.test.ts (regression; harness replay: fails on the PR tree, passes on the base tree)',
                'impact': 'user-facing', 'test_file': '/repo/packages/core/src/x.test.ts', 'test_rel': 'packages/core/src/x.test.ts',
                'test_code': "it('STUB', () => {\n  expect(validate(null)).toThrow();\n});", 'test_lines': 3, 'kind': 'regression',
                'replay': 'fails on PR, passes on base (2 runs per side)', 'signature': ['Expected: throw', 'Received: undefined'],
                'merged_iids': []}],
    'untested': [{'iid': 'Istub0002', 'tier': 'U', 'state': 'SHOWN-U', 'file': 'packages/core/src/y.ts', 'line': 7,
                  'problem': 'STUB: second finding', 'evidence': 'test (not fully proven): ...', 'why': 'in the top 3, but no tier-T test'},
                 {'iid': 'Istub0003', 'tier': 'R', 'state': 'SHOWN-R', 'file': 'packages/core/src/z.ts', 'line': 9,
                  'problem': 'STUB: traced finding', 'evidence': 'trace: 4 steps, quotes checked by code', 'why': 'in the top 3, but no tier-T test'},
                 {'iid': 'Istub0004', 'tier': 'T', 'state': 'SHOWN-T / CAPPED', 'file': 'packages/core/src/w.ts', 'line': 3,
                  'problem': 'STUB: fourth finding', 'evidence': 'test: ...', 'why': 'below the top 3'}]}


def view(jid):
    j = jload(f'{JOBS}{jid}.json')
    if not j:
        return None
    if CFG['stub'] and j['status'] == 'running':
        if j['job'] == 'review' and j.get('reviewer') == 'l3.1':
            j.update({'status': 'done', **STUB_L3V1, 'key': f"{j['pr']}-stub0000", 'note': 'STUB - not a real run'})
        elif j['job'] == 'review':
            j.update({'status': 'done', 'usd': 0.0, 'secs': 1, 'lenses': ['GEN-1', 'GEN-2', 'L-contracts', 'L-logic'],
                      'n_candidates': 5, 'n_unique': 4, 'n_alertable': 2, 'verdict_counts': {'REFUTED': 2, 'UNREFUTED': 1,
                      'CONFIRMED_BY_EXECUTION': 1}, 'capped': [], 'audit': [], 'void_by_audit': False, 'prompt_sha': 'stub',
                      'run_sha': 'stub', 'key': f"{j['pr']}-stub0000", 'alerts': STUB_ALERTS, 'cap_usd': 40.0, 'agent_usd': 6.0,
                      'note': 'STUB - not a real run'})
        else:
            j.update({'status': 'done', 'usd': 0.0, 'verifier_result': 'REPRODUCED', 'kind': 'regression', 'reproduced': True,
                      'n_runs': 2, 'signature': ['Expected: "x"', 'Received: undefined'], 'oracle_ok': True,
                      'criteria': {'a_reproduced': True, 'b_oracle_ok': True, 'c_entry_point': True, 'd_tier_t1_t2': True},
                      'tip_run': False, 'tip_status': None, 'note': 'STUB - not a real run'})
        j['finished'] = time.strftime('%F %T')
        jdump(j, f'{JOBS}{jid}.json')
    if j['status'] == 'running':
        j['phase'] = log_tail(jid, 1) or j.get('phase')
        if j['job'] == 'review':
            out = OUT_OF.get(j.get('reviewer') or 'l1', L1)
            keys = sorted((os.path.getmtime(out + k), k) for k in os.listdir(out) if k.startswith(f"{j['pr']}-")) \
                if os.path.isdir(out) else []   # newest by mtime
            j['usd_so_far'] = spent(keys[-1][1], out) if keys else 0.0
    j.pop('pid', None)
    return j


def last_review(pr):
    rs = [jload(JOBS + f) for f in sorted(os.listdir(JOBS)) if f.startswith(f'rev-{pr}-') and f.endswith('.json')
          and not f.endswith('.result.json')]
    rs = [r for r in rs if r and r.get('status') == 'done' and (r.get('reviewer') or 'l1') == 'l1']   # FA: l1 reviews only
    return rs[-1] if rs else None


class Handler(BaseHTTPRequestHandler):
    def address_string(self):
        return 'unix'

    def log_message(self, fmt, *a):
        sys.stderr.write(time.strftime('%F %T ') + (fmt % a) + '\n')

    def send(self, code, obj):
        b = json.dumps(obj, default=str).encode()
        self.send_response(code)
        self.send_header('content-type', 'application/json')
        self.send_header('content-length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get('content-length') or 0)
        if n > 100_000:
            return None
        try:
            return json.loads(self.rfile.read(n) or b'{}')
        except Exception:
            return None

    def do_GET(self):
        m = re.fullmatch(r'/(review|reproduce)/([A-Za-z0-9-]{1,80})', self.path)
        if self.path == '/health':
            ok, why, info = (True, 'stub', {}) if CFG['stub'] else gate(None)
            b = busy()
            return self.send(200, {'ok': True, 'paid': CFG['paid'], 'stub': CFG['stub'], 'busy': b and b['id'],
                                   'quota_gate': {'ok': ok, 'why': why}})
        if m:
            j = view(m.group(2))
            if not j or j['job'] != m.group(1):
                return self.send(404, {'error': 'no such job'})
            return self.send(200, j)
        self.send(404, {'error': 'not found'})

    def do_POST(self):
        b = self.body()
        if not isinstance(b, dict) or not re.fullmatch(r'\d{1,7}', str(b.get('pr', ''))):
            return self.send(400, {'error': 'body must be JSON with "pr" (a number)'})
        pr = str(int(b['pr']))
        w = b.get('operatorW')
        if w is not None and not (isinstance(w, (int, float)) and 0 <= w <= 1):
            return self.send(400, {'error': 'operatorW must be a number from 0 to 1'})
        with LOCK:
            run = busy()
            if run:
                return self.send(409, {'error': f"busy: job {run['id']} runs (one PR at a time)", 'status': 'refused'})
            if not CFG['stub'] and CFG['paid']:
                ok, why, info = gate(w)
                if not ok:
                    return self.send(429, {'error': why, 'quota': info, 'status': 'refused'})
            if self.path == '/review':
                rv = b.get('reviewer', b.get('variant', 'l1'))
                rv = {'v1': 'l1', 'v4': 'l3.1'}.get(rv, rv)   # public names
                if rv not in REVIEWERS:
                    return self.send(400, {'error': f'reviewer must be one of {", ".join(REVIEWERS)}'})
                rec = start('review', [pr, '--reviewer', rv], {'pr': pr, 'reviewer': rv, 'variant': rv, 'operatorW': w})
            elif self.path == '/reproduce':
                k = b.get('alert_index', 1)
                if not isinstance(k, int) or not 1 <= k <= 3:
                    return self.send(400, {'error': 'alert_index must be 1, 2 or 3'})
                lr = last_review(pr)
                if not CFG['stub'] and not (lr and lr.get('key')):
                    return self.send(409, {'error': f'no finished review for PR {pr}', 'status': 'refused'})
                key = lr['key'] if lr and lr.get('key') else f'{pr}-stub0000'
                rec = start('reproduce', [key, str(k)], {'pr': pr, 'key': key, 'alert_index': k, 'operatorW': w})
            else:
                return self.send(404, {'error': 'not found'})
        self.send(202, {'id': rec['id'], 'status': rec['status'], 'paid': CFG['paid'], 'stub': CFG['stub']})


class UnixHTTPServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):
        req, _ = super().get_request()
        return req, ('unix', 0)


class TCPServer(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True


def main(a):
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
    CFG['paid'], CFG['stub'] = '--allow-paid' in a, '--stub' in a
    import prcheck_run as PR
    PR.env_check()   # F2: no ANTHROPIC_* key, token or base URL in the service environment (the worker and dedup inherit it)
    global JOBS
    JOBS = opt('--jobs', JOBS)
    os.makedirs(JOBS, exist_ok=True)
    sock = opt('--socket', HERE + 'run/mas.sock')
    servers = []
    if sock != 'none':
        os.makedirs(os.path.dirname(sock), exist_ok=True)
        if os.path.exists(sock):
            os.remove(sock)
        servers.append(UnixHTTPServer(sock, Handler))
        os.chmod(sock, 0o660)
    if opt('--tcp'):
        host, port = opt('--tcp').rsplit(':', 1)
        assert host in ('127.0.0.1', 'localhost'), 'TCP only on the loopback address'
        servers.append(TCPServer((host, int(port)), Handler))
    print(f"mas-service: paid={CFG['paid']} stub={CFG['stub']} socket={sock} tcp={opt('--tcp')} jobs={JOBS}", flush=True)
    for s in servers[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    servers[0].serve_forever()


if __name__ == '__main__':
    main(sys.argv[1:])
