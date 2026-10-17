"""Reverse proxy for the review agents (the only exit of docker network mx-internal).
Agents get ANTHROPIC_BASE_URL=http://mx-egress:8080 and a DUMMY token; this proxy swaps in the real OAuth token, so the token never
enters an agent container. It forwards only to https://api.anthropic.com and refuses any request that asks for server-side tools
(web search, web fetch, code execution, MCP connectors), so no agent can reach the web through the API.
Every request is logged (path, size, verdict) as one JSON line.   python3 api_proxy.py <token-file> <log>"""
import http.client, http.server, json, socketserver, ssl, sys, threading, time

TOKEN = [l.split('=', 1)[1].strip() for l in open(sys.argv[1]) if l.startswith('CLAUDE_CODE_OAUTH_TOKEN=')][0]
LOG = sys.argv[2]
UP = 'api.anthropic.com'
BLOCK = ('web_search', 'web_fetch', 'code_execution', 'computer_', 'bash_2', 'text_editor_', 'mcp')
lock = threading.Lock()
CTX = ssl.create_default_context()


def log(**kw):
    with lock, open(LOG, 'a') as f:
        f.write(json.dumps({'t': round(time.time(), 1), **kw}) + '\n')


def forbidden(body):
    try:
        d = json.loads(body or b'{}')
    except Exception:
        return None
    if d.get('mcp_servers'):
        return 'mcp_servers'
    for t in d.get('tools') or []:
        ty = str(t.get('type') or '')
        if ty and ty != 'custom' and any(b in ty for b in BLOCK):
            return ty
    return None


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def handle_any(self):
        n = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(n) if n else b''
        path = self.path.split('?')[0]
        bad = None
        if path not in ('/api/hello', '/v1/messages', '/v1/messages/count_tokens'):
            bad = f'path {path}'
        elif self.headers.get('Content-Encoding'):
            bad = 'content-encoding'
        elif self.command == 'POST':
            try:
                json.loads(body or b'{}')
            except Exception:
                bad = 'non-json body'
            bad = bad or forbidden(body)
        src = self.client_address[0]
        if bad:
            log(src=src, method=self.command, path=self.path, allowed=False, why=str(bad))
            msg = json.dumps({'type': 'error', 'error': {'type': 'permission_error', 'message': f'blocked by sandbox: {bad}'}}).encode()
            self.send_response(403); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(msg)))
            self.end_headers(); self.wfile.write(msg)
            return
        hdr = {k: v for k, v in self.headers.items() if k.lower() not in ('host', 'authorization', 'x-api-key', 'content-length', 'connection',
                                                                           'proxy-connection', 'accept-encoding')}
        hdr['Authorization'] = f'Bearer {TOKEN}'
        hdr['Host'] = UP
        if body:
            hdr['Content-Length'] = str(len(body))
        try:
            c = http.client.HTTPSConnection(UP, 443, context=CTX, timeout=900)
            c.request(self.command, self.path, body=body or None, headers=hdr)
            r = c.getresponse()
        except Exception as e:
            log(src=src, method=self.command, path=self.path, allowed=True, error=str(e)[:200])
            self.send_response(502); self.send_header('Content-Length', '0'); self.end_headers()
            return
        log(src=src, method=self.command, path=self.path.split('?')[0], allowed=True, status=r.status, req_bytes=len(body))
        self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() not in ('transfer-encoding', 'connection', 'content-length', 'content-encoding'):
                self.send_header(k, v)
        self.send_header('Transfer-Encoding', 'chunked')
        self.send_header('Connection', 'close')
        self.end_headers()
        while True:
            chunk = r.read1(65536) if hasattr(r, 'read1') else r.read(65536)
            if not chunk:
                break
            self.wfile.write(b'%x\r\n%s\r\n' % (len(chunk), chunk)); self.wfile.flush()
        self.wfile.write(b'0\r\n\r\n'); self.wfile.flush()
        self.close_connection = True
        c.close()

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = handle_any


class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


S(('0.0.0.0', 8080), H).serve_forever()
