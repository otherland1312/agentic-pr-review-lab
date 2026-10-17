"""Allow-list HTTPS proxy: the only exit of the review agents' internal docker network.
CONNECT to ALLOW hosts on port 443 is tunnelled; everything else gets 403 and is logged (one JSON line per request)."""
import json, select, socket, sys, threading, time

ALLOW = {'api.anthropic.com'}
LOG = sys.argv[1] if len(sys.argv) > 1 else '/log/egress.jsonl'
lock = threading.Lock()


def log(**kw):
    with lock, open(LOG, 'a') as f:
        f.write(json.dumps({'t': round(time.time()), **kw}) + '\n')


def pipe(a, b):
    socks = [a, b]
    try:
        while True:
            r, _, x = select.select(socks, [], socks, 600)
            if x or not r:
                return
            for s in r:
                d = s.recv(65536)
                if not d:
                    return
                (b if s is a else a).sendall(d)
    finally:
        a.close(); b.close()


def handle(c, addr):
    try:
        head = b''
        while b'\r\n\r\n' not in head and len(head) < 65536:
            d = c.recv(4096)
            if not d:
                return c.close()
            head += d
        line = head.split(b'\r\n', 1)[0].decode('latin-1')
        parts = line.split()
        method, target = (parts + ['', ''])[:2]
        host, _, port = target.partition(':')
        ok = method == 'CONNECT' and host in ALLOW and port == '443'
        log(src=addr[0], method=method, target=target, allowed=ok)
        if not ok:
            c.sendall(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n')
            return c.close()
        u = socket.create_connection((host, 443), timeout=30)
        c.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
        pipe(c, u)
    except Exception as e:
        log(src=addr[0], error=str(e)[:200])
        c.close()


s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('0.0.0.0', 3128))
s.listen(128)
while True:
    c, a = s.accept()
    threading.Thread(target=handle, args=(c, a), daemon=True).start()
