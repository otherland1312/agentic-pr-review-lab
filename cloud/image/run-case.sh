#!/bin/bash
# Run the stored test of one case on each prepared tree, REPEATS times, in a pod without network.
#   run-case.sh <case dir>
# <case dir>/case.json: {"case": id, "sides": [names], "repeats": n, "cmd": shell command with /repo paths,
#                        "timeout": seconds, "files": {path in /repo: text}}
# <case dir>/<side>.tar.zst: the prepared tree of each side.
# Prints one line "LABRESULT {json}" for each run. /repo must be an empty writable volume.
set -u
C=$1
python3 - "$C" <<'EOF'
import json, os, shutil, subprocess, sys, time
import socket
c = sys.argv[1]
k = json.load(open(f'{c}/case.json'))


def open_to_outside():
    # The NetworkPolicy can start to work some seconds after the pod. Before that, the pod can reach the internet.
    for host, port in (('1.1.1.1', 443), ('8.8.8.8', 53), ('140.82.112.3', 443)):
        try:
            socket.create_connection((host, port), timeout=2).close()
            return f'{host}:{port}'
        except OSError:
            pass
    return None


deadline = time.time() + int(os.environ.get('NET_WAIT', '90'))
reached = open_to_outside()
while reached and time.time() < deadline:
    time.sleep(2)
    reached = open_to_outside()
if reached:                                             # never run a test with network: fail closed
    for side in k['sides']:
        for rep in range(1, int(k.get('repeats', 1)) + 1):
            print('LABRESULT ' + json.dumps({'case': k['case'], 'side': side, 'repeat': rep, 'rc': None, 'secs': 0,
                                              'unpack_secs': 0, 'out': f'NETWORK OPEN: reached {reached}'}), flush=True)
    sys.exit(3)
for side in k['sides']:
    for rep in range(1, int(k.get('repeats', 1)) + 1):
        for e in os.listdir('/repo'):                      # a fresh tree for each run, as in reviewer/run.py run_in_tree
            p = f'/repo/{e}'
            shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.remove(p)
        t0 = time.time()
        x = subprocess.run(f'set -o pipefail; zstd -q -d -c {c}/{side}.tar.zst | tar -x --no-overwrite-dir --no-same-owner -C /repo',
                           shell=True, executable='/bin/bash', capture_output=True, text=True)   # /repo itself belongs to root
        unpack = round(time.time() - t0, 1)
        if x.returncode != 0:
            print('LABRESULT ' + json.dumps({'case': k['case'], 'side': side, 'repeat': rep, 'rc': None, 'secs': 0,
                                              'unpack_secs': unpack, 'out': 'UNPACK FAILED ' + x.stderr[-1500:]}), flush=True)
            continue
        for rel, text in (k.get('files') or {}).items():
            dst = os.path.normpath(f'/repo/{rel}')
            if not dst.startswith('/repo/'):
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, 'w').write(text)
        t0 = time.time()
        try:
            p = subprocess.run(['bash', '-c', k['cmd']], cwd='/repo', capture_output=True, text=True, timeout=int(k.get('timeout', 600)))
            rc, out = p.returncode, p.stdout + p.stderr
        except subprocess.TimeoutExpired:
            rc, out = 124, 'TIMEOUT'
        print('LABRESULT ' + json.dumps({'case': k['case'], 'side': side, 'repeat': rep, 'rc': rc, 'secs': round(time.time() - t0, 1),
                                          'unpack_secs': unpack, 'out': out[-20000:]}), flush=True)
EOF
