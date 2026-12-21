"""Owner deviation 2026-10-17 (STE): the owner approved a cap raise for the last PR.
The l1 cap ($300, F3) stopped bug PR 34041 in all 3 arms. This wrapper raises the effective cap of every arm to $340 at runtime (cap_of) and runs
34041 as one pair batch (l1, then l2a and baseline on it). run_step5.py stays unchanged (F3 hash stays equal).
Usage: python3 step5_capraise.py <w_now>
"""
import sys

import run_step5 as S

PR = '34041'
CAP = 340.0

import os
import time

# the old INFRA marker comes from the cap block (no agent ran); keep it as INFRA.<time>, as F1 does for FAILED
d = f'out-step5-l1/{PR}'
if not os.path.exists(f'{d}/summary.json') and os.path.exists(f'{d}/INFRA'):
    os.rename(f'{d}/INFRA', f"{d}/INFRA.capblock-{time.strftime('%Y%m%d-%H%M%S')}")

S.cap_of = lambda arm: CAP   # effective cap only; CAP_USD (F3 state) stays $300, so the F3 check stays equal
S.OPS['w_now'] = float(sys.argv[1])
rc = {}
rc['l1'] = S.run('l1', True, 2, [PR])
if S.done('l1', PR):
    S.IN_BATCH['on'] = True
    for arm in ('l2a', 'baseline'):
        rc[arm] = S.run(arm, True, 2, [PR])
miss = [a for a in S.ARMS if not S.done(a, PR)]
print('CAPRAISE', PR, 'rc', rc, 'missing', miss, flush=True)
sys.exit(4 if miss else 0)
