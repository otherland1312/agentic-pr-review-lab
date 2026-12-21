"""mas-relay: forwards TCP :8093 in the compose network to the mas-service Unix socket on the host (bind mount).
The host firewall drops traffic from containers to the host, so n8n cannot reach a host port. A Unix socket in a
mounted folder needs no firewall change and no published port."""
import asyncio, os

SOCK = os.environ.get('MAS_SOCKET', '/run/mas/mas.sock')
PORT = int(os.environ.get('PORT', '8093'))


async def pipe(r, w):
    try:
        while data := await r.read(65536):
            w.write(data)
            await w.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        try:
            if w.can_write_eof():
                w.write_eof()   # half-close: the answer can still come back on the other direction
        except Exception:
            pass


async def handle(cr, cw):
    try:
        ur, uw = await asyncio.open_unix_connection(SOCK)
    except OSError:
        body = b'{"error": "mas-service is not running on the host"}'
        cw.write(b'HTTP/1.1 503 Service Unavailable\r\ncontent-type: application/json\r\ncontent-length: '
                 + str(len(body)).encode() + b'\r\nconnection: close\r\n\r\n' + body)
        await cw.drain()
        cw.close()
        return
    await asyncio.gather(pipe(cr, uw), pipe(ur, cw))
    for w in (uw, cw):
        w.close()


async def main():
    srv = await asyncio.start_server(handle, '0.0.0.0', PORT)
    print(f'mas-relay: :{PORT} -> {SOCK}', flush=True)
    async with srv:
        await srv.serve_forever()


asyncio.run(main())
