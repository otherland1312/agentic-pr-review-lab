"""Block runner for the ITER validation round (VALREC-DECISION section 3; M2, M3, M4, R4). New ops script, 2026-10-11.
Each block = the same 4 ITER PRs for l1, then c1 (MX_REUSE_MAPPER=out-l1), then the single agent. Blocks are drawn by seed
20261013 (sort both lists, shuffle bugs then clean; odd blocks 3 bug + 1 clean, even blocks 2 + 2) and must equal the
adjudicator's table (checked at import). Pause rules Q1-Q5, D1, D2 and R are applied by code with quota.py (W = seven-day,
H = five-hour utilization from the newest rate_limit_event) and the run summaries.
No peeking (M4): this script reads only cost, W/H, audit counts, infra markers and "PR done". It never reads alerts or judge data.
Run log: logs/blocks-runlog.jsonl, one line per arm step: block, arm, PRs, times, W/H at start and end, $ (CLI list price),
lost $ of failed agents, image ID, CLI versions and model IDs (from the transcripts' init events and the summaries' modelUsage),
audit and infra counts, exit code.
    python3 blocks.py table                     -> the block table and the draw check
    python3 blocks.py status [--base 290]       -> quota, PRs done per block and arm, spent
    python3 blocks.py run [--go] [--base 290] [--blocks 1-8] [--no-single] [--wait]
        without --go: prints each check and the commands, starts nothing ($0). With --go: PAID (owner choice 2 needed).
        --wait: wait for the 5-hour reset when Q2 fails (else stop). --no-single: owner choice 3 / no pilot (blocks l1 + c1).
    python3 blocks.py selftest                  -> rule checks on synthetic readings ($0)"""
import glob, json, os, random, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
import quota as Q
import eval_sets as ES

SEED = 20261013
TABLE = ES.blocks_table()   # evaluation sets are not published (SETS_FILE, see eval_sets.py)
IMAGE = 'agentic-pr-pilot-claude-bridge'
CAP, D2_STOP, BLOCK_EXP, S4_UPPER = 1800.0, 1700.0, 132.0, 105.0
Q1_W, Q2_H, Q3_W, Q5_USD, Q5_W, R_MAX = 0.72, 0.55, 0.85, 200.0, 0.15, 0.10
Q4_HOURS_BEFORE_RESET, BLOCK_MAX_H = 12, 24
LOG = HERE + 'logs/blocks-runlog.jsonl'
OUTS = {'l1': HERE + 'out-l1/', 'c1': HERE + 'out-c1/', 'single': HERE + 'out-single/'}


def draw():
    spl = json.load(open(HERE + 'splits.json'))['ITER']
    b, c = sorted(spl['bugs']), sorted(spl['clean'])
    rnd = random.Random(SEED)
    rnd.shuffle(b); rnd.shuffle(c)
    out, ib, ic = {}, 0, 0
    for k in range(1, 9):
        nb, nc = (3, 1) if k % 2 else (2, 2)
        out[k] = (b[ib:ib + nb], c[ic:ic + nc]); ib += nb; ic += nc
    return out


assert draw() == TABLE, 'block draw differs from the VALREC-DECISION table'


def cmd(arm, prs):
    env = {k: v for k, v in os.environ.items() if k not in ('MX_VARIANT', 'MX_REUSE_MAPPER', 'MX_OUT_TAG', 'SA_OUT_TAG')}
    if arm == 'l1':
        return ['python3', 'run.py', *prs, '--parallel', '3'], {**env, 'MX_VARIANT': 'l1'}
    if arm == 'c1':
        return ['python3', 'run.py', *prs, '--parallel', '3'], {**env, 'MX_VARIANT': 'c1', 'MX_REUSE_MAPPER': 'out-l1'}
    return ['python3', 'single_agent.py', 'run', *prs, '--go', '--parallel', '3'], {**env, 'MX_VARIANT': 'l1'}


def done(arm, pr):
    return os.path.exists(f'{OUTS[arm]}{pr}/summary.json')


def step_usd(arm, prs):
    """$ of finished PRs (l1/c1: usd_new, so a reused mapper is not counted twice) and lost $ of failed agent calls."""
    usd = lost = 0.0
    for pr in prs:
        s = f'{OUTS[arm]}{pr}/summary.json'
        if os.path.exists(s):
            j = json.load(open(s))
            usd += j.get('usd_new', j.get('usd')) or 0
        for f in glob.glob(f'{OUTS[arm]}{pr}/agents/*.failed*') + glob.glob(f'{OUTS[arm]}{pr}/agent.json.failed*'):
            try:
                lost += ((json.load(open(f)).get('usage') or {}).get('usd')) or 0
            except Exception:
                pass
    return round(usd, 2), round(lost, 2)


def step_health(arm, prs):
    """Counts only (M4): PRs done, audit-hit PRs, INFRA markers, FAILED files, model IDs."""
    out = {'done': 0, 'audit_prs': 0, 'infra_prs': [], 'failed_prs': [], 'models': set()}
    for pr in prs:
        d = f'{OUTS[arm]}{pr}'
        if os.path.exists(f'{d}/summary.json'):
            j = json.load(open(f'{d}/summary.json'))
            out['done'] += 1
            out['audit_prs'] += bool(j.get('audit'))
            out['models'] |= set(j.get('models') or [])
        if os.path.exists(f'{d}/INFRA'):
            out['infra_prs'].append(pr)
        if os.path.exists(f'{d}/FAILED'):
            out['failed_prs'].append(pr)
    out['models'] = sorted(out['models'])
    return out


def cli_versions(t0, t1):
    v, m = set(), set()
    for f in Q.files(t0, t1):
        try:
            e = json.loads(open(f, errors='replace').readline())
        except Exception:
            continue
        if e.get('type') == 'system':
            v.add(e.get('claude_code_version')); m.add(e.get('model'))
    return sorted(x for x in v if x), sorted(x for x in m if x)


def image_id():
    r = subprocess.run(['docker', 'image', 'inspect', '--format', '{{.Id}}', IMAGE], capture_output=True, text=True)
    return r.stdout.strip()[7:19] if r.returncode == 0 else None


def runlog():
    return [json.loads(l) for l in open(LOG)] if os.path.exists(LOG) else []


def spent(base):
    return round(base + sum(x.get('usd', 0) + x.get('lost_usd', 0) for x in runlog() if x.get('go')), 2)


def notify(title, msg, go):
    print(f'NOTIFY {title}: {msg}', flush=True)
    if go and os.path.exists(HERE + 'notify.sh'):
        subprocess.run([HERE + 'notify.sh', title, msg], capture_output=True)


# ---------------- rules (pure functions; selftest uses them) ----------------
def rule_block_start(q, now, spent_, blocks_left, mean_block):
    """Q1, Q3, Q4, D1, D2 before a block. Returns (ok, reason)."""
    if q is None:
        return False, 'no quota reading'
    if q['status'] != 'allowed' or q['W'] >= Q3_W:
        return False, f"Q3: W {q['W']:.2f} status {q['status']}"
    if q['W'] > Q1_W:
        return False, f"Q1: W {q['W']:.2f} > {Q1_W}; wait for the weekly reset"
    if q.get('W_resetsAt') and q['W_resetsAt'] - Q4_HOURS_BEFORE_RESET * 3600 <= now < q['W_resetsAt']:
        return False, f'Q4: less than {Q4_HOURS_BEFORE_RESET} h before the weekly reset'
    if spent_ >= D2_STOP:
        return False, f'D2: spent ${spent_:.0f} >= ${D2_STOP:.0f}'
    proj = spent_ + blocks_left * max(BLOCK_EXP, mean_block or 0) + S4_UPPER
    if proj > CAP:
        return False, f'D1: projection ${proj:.0f} > ${CAP:.0f}; apply owner choice 3'
    return True, f"W {q['W']:.2f} H {q['H']:.2f}; projection ${proj:.0f}"


def rule_arm_start(q):
    """Q2 and Q3 before each arm step."""
    if q is None:
        return False, 'no quota reading'
    if q['status'] != 'allowed' or q['W'] >= Q3_W:
        return False, f"Q3: W {q['W']:.2f} status {q['status']}"
    if q['H'] > Q2_H:
        return False, f"Q2: H {q['H']:.2f} > {Q2_H}"
    return True, f"H {q['H']:.2f}"


def rule_block_end(usd, w0, w1):
    """Q5 and R after a block. Returns (stop, notes)."""
    notes, stop = [], False
    if usd > Q5_USD or (w0 is not None and w1 is not None and w1 - w0 > Q5_W):
        stop = True; notes.append(f'Q5: block ${usd:.0f} or W +{(w1 or 0) - (w0 or 0):.2f}')
    if usd > 0 and w0 is not None and w1 is not None:
        r = (w1 - w0 + 0.01) * 100 / usd
        notes.append(f'r_W {r:.3f} %/$')
        if r > R_MAX:
            notes.append(f'R: r_W > {R_MAX} %/$; recompute the W need of the round')
    return stop, notes


# ---------------- runner ----------------
def run_step(block, arm, prs, go, wait):
    todo = [p for p in prs if not done(arm, p)]
    if not todo:
        return 0
    while True:
        ok, why = rule_arm_start(Q.newest())
        if ok or not wait or why.startswith('Q3') or not go:
            break
        q = Q.newest()
        until = (q or {}).get('H_resetsAt') or time.time() + 1800
        notify('blocks', f'block {block} {arm}: {why}; waiting until the 5-hour reset', go)
        time.sleep(max(60, until - time.time() + 120))
    print(f'block {block} {arm}: {why}', flush=True)
    if not ok:
        notify('blocks', f'block {block} {arm}: stop ({why})', go)
        return 2
    c, env = cmd(arm, todo)
    print('  ' + ('RUN ' if go else 'DRY ') + ' '.join(f'{k}={env[k]}' for k in ('MX_VARIANT', 'MX_REUSE_MAPPER') if k in env) + ' ' + ' '.join(c), flush=True)
    if not go:
        return 0
    t0 = time.time()
    q0 = Q.newest()
    with open(HERE + f'logs/block{block}-{arm}.log', 'a') as fh:
        rc = subprocess.run(c, cwd=HERE, env=env, stdout=fh, stderr=subprocess.STDOUT).returncode
    t1 = time.time()
    win = Q.window(t0, t1)
    usd, lost = step_usd(arm, prs)
    h = step_health(arm, prs)
    v, m = cli_versions(t0, t1)
    rec = {'go': True, 'block': block, 'arm': arm, 'prs': prs, 't0': t0, 't1': t1, 'rc': rc, 'usd': usd, 'lost_usd': lost,
           'W0': (win or {}).get('first', {}).get('W') if win else (q0 or {}).get('W'), 'W1': (win or {}).get('last', {}).get('W') if win else None,
           'H0': (win or {}).get('first', {}).get('H') if win else (q0 or {}).get('H'), 'H1': (win or {}).get('last', {}).get('H') if win else None,
           'not_allowed_events': (win or {}).get('not_allowed'), 'image': image_id(), 'cli_versions': v, 'init_models': m,
           'model_usage_ids': h['models'], 'done': h['done'], 'audit_prs': h['audit_prs'], 'infra_prs': h['infra_prs'],
           'failed_prs': h['failed_prs'], 'date': time.strftime('%F %T')}
    with open(LOG, 'a') as fh:
        fh.write(json.dumps(rec) + '\n')
    line = f"block {block} {arm}: rc {rc}, ${usd} (+${lost} lost), done {h['done']}/{len(prs)}, audit PRs {h['audit_prs']}, infra {h['infra_prs']}, W {rec['W0']}->{rec['W1']}, H {rec['H0']}->{rec['H1']}"
    notify('blocks', line, go)
    return 3 if rc == 3 else (0 if rc == 0 else 1)


def blocks_arg(a):
    s = a[a.index('--blocks') + 1] if '--blocks' in a else '1-8'
    lo, _, hi = s.partition('-')
    return list(range(int(lo), int(hi or lo) + 1))


def run(a):
    go, wait = '--go' in a, '--wait' in a
    base = float(a[a.index('--base') + 1]) if '--base' in a else 290.0
    arms = ['l1', 'c1'] + ([] if '--no-single' in a else ['single'])
    sel = blocks_arg(a)
    import hashlib
    hv = json.load(open(HERE + 'VALIDATION-HASHES.json'))
    ra = hashlib.sha256(open(HERE + 'reaudit.py', 'rb').read()).hexdigest()
    if ra != hv['new_files'].get('mas-exec/reaudit.py'):
        raise SystemExit('reaudit.py sha256 differs from VALIDATION-HASHES.json (VALREC R2 condition 1)')
    for k in sel:
        prs = TABLE[k][0] + TABLE[k][1]
        if all(done(arm, p) for arm in arms for p in prs):
            continue
        blk = [x for x in runlog() if x.get('go')]
        per_block = {}
        for x in blk:
            per_block[x['block']] = per_block.get(x['block'], 0) + x['usd'] + x.get('lost_usd', 0)
        mean = sum(per_block.values()) / len(per_block) if per_block else 0
        left = sum(1 for j in sel if j >= k)
        ok, why = rule_block_start(Q.newest(), time.time(), spent(base), left, mean)
        print(f'=== block {k} ({" ".join(prs)}): {why}', flush=True)
        if not ok:
            notify('blocks', f'block {k} not started: {why}', go)
            return
        q0, t0 = Q.newest(), time.time()
        for arm in arms:
            rc = run_step(k, arm, prs, go, wait)
            if rc == 3:
                notify('blocks', f'QUOTA STOP in block {k} {arm}; re-run after the window resets (PROTOCOL §7.4)', go)
                return
            if rc == 2:
                return
        if not go:
            continue
        q1 = Q.newest()
        usd = sum(x['usd'] + x.get('lost_usd', 0) for x in runlog() if x.get('go') and x['block'] == k)
        stop, notes = rule_block_end(usd, (q0 or {}).get('W'), (q1 or {}).get('W'))
        split = bool(q0 and q0.get('W_resetsAt') and time.time() > q0['W_resetsAt'])
        long_ = time.time() - t0 > BLOCK_MAX_H * 3600
        notify('blocks', f'block {k} done: ${usd:.0f}; ' + '; '.join(notes) + ('; SPLIT (crossed the weekly reset)' if split else '') +
               ('; longer than 24 h' if long_ else '') + f'; spent ${spent(base):.0f}', go)
        if stop:
            return


def status(a):
    base = float(a[a.index('--base') + 1]) if '--base' in a else 290.0
    q = Q.newest()
    print('quota:', q and {k: q[k] for k in ('W', 'H', 'status')}, '| spent (base + logged steps):', spent(base))
    for k, (b, c) in TABLE.items():
        print(f'block {k}:', {arm: sum(done(arm, p) for p in b + c) for arm in OUTS}, 'of 4')


def selftest():
    now = 1792000000
    q = lambda W, H, st='allowed', reset=now + 3 * 86400: {'W': W, 'H': H, 'status': st, 'W_resetsAt': reset}
    assert rule_block_start(q(0.50, 0.2), now, 400, 8, 0)[0]
    assert not rule_block_start(q(0.73, 0.2), now, 400, 8, 0)[0]                     # Q1
    assert 'Q3' in rule_block_start(q(0.50, 0.2, 'rejected'), now, 400, 8, 0)[1]      # Q3
    assert 'Q4' in rule_block_start(q(0.50, 0.2, reset=now + 6 * 3600), now, 400, 8, 0)[1]
    assert 'D2' in rule_block_start(q(0.50, 0.2), now, 1700, 1, 0)[1]
    assert 'D1' in rule_block_start(q(0.50, 0.2), now, 600, 8, 140)[1]                # 600 + 8 x 140 + 105 > 1800
    assert rule_block_start(q(0.50, 0.2), now, 600, 8, 120)[0]                        # 600 + 8 x 132 + 105 = 1761
    assert rule_arm_start(q(0.5, 0.55))[0] and not rule_arm_start(q(0.5, 0.56))[0] and not rule_arm_start(q(0.85, 0.1))[0]
    assert rule_block_end(201, 0.5, 0.55)[0] and rule_block_end(100, 0.5, 0.66)[0] and not rule_block_end(130, 0.5, 0.58)[0]
    assert any('R:' in n for n in rule_block_end(100, 0.50, 0.60)[1])                  # (0.10 + 0.01) x 100 / 100 = 0.11 %/$
    assert cmd('c1', ['1'])[1]['MX_REUSE_MAPPER'] == 'out-l1' and cmd('l1', ['1'])[1]['MX_VARIANT'] == 'l1'
    assert sum(len(b) for b, _ in TABLE.values()) == 20 and sum(len(c) for _, c in TABLE.values()) == 12
    print('blocks self-test ok; draw equals the VALREC table')


if __name__ == '__main__':
    a = sys.argv[1:]
    c = a[0] if a else ''
    if c == 'table':
        for k, (b, cl) in TABLE.items():
            print(k, ' '.join(b), '|', ' '.join(cl))
        print('draw check: equal (seed 20261013)')
    elif c == 'status':
        status(a)
    elif c == 'run':
        run(a)
    elif c == 'selftest':
        selftest()
    else:
        print(__doc__)
