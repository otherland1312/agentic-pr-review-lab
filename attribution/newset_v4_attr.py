"""Attribution v4 driver (DESIGN-V4.md). v3 files are imported, never changed. Blind: v4 gets only the fix.
Arguments (both required): --set <folder with candidates.jsonl> --name <set name>. The driver reads the set through these
arguments only, so it can run on a set that the designer never opened.
Input rule (as v3): kept fixes with >= 1 SZZ candidate merged on/after SINCE.
Files: v4 WRITES only results-v4-* (see cascade_v4.py) and v4-* reports in this folder; it never writes results-v3-*
or results-p3-* names and never writes into the set folder. With --reuse-v3 it READS (read-only) the v3 judge, agent
and hunt rows of the same --name and runs only what is missing.
Stages (PAID ones only with --run; each is chunked, guarded and retried once):
  gate    gate_v4 on every kept fix (rule first, model only when the rule does not decide)
  judge   judge_v3 runs 1-2 (+ run 3 where unsettled) on gate-kept fixes
  agent   agent_p3 where the judge has NO majority pick
  hunt    v3 trigger hunt (unchanged rule)
  verify  verify_v4 run 1 (sonnet) on every proposal in the window; run 2 (opus, other evidence order) where run 1 accepts
  report  v4-attribution / v4-report / v4-check-items / v4-check-key files ($0)
Modes:
    python3 newset_v4_attr.py --set ../newset --name newset --reuse-v3 --replay     $0 routing on stored rows
    python3 newset_v4_attr.py --set ../newset --name newset --reuse-v3 --dry [N]    $0 prompt build and sizes
    python3 newset_v4_attr.py --set <dir> --name <name> [--reuse-v3] --report       $0 report from stored rows
    python3 newset_v4_attr.py --set <dir> --name <name> [--reuse-v3] --run [--stage S] [--cap USD]   PAID
Guards (copied from newset_attr.py): no ANTHROPIC_* env var; quota reading before every chunk (stop at W >= 0.78; wait
for the 5-hour reset at H >= 0.55); hard stop when the summed usd of all v4 result files of this name >= --cap."""
import collections, glob, json, os, random, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
BASE = os.path.dirname(HERE.rstrip('/')) + '/'
MAS = BASE + 'mas-exec/'
SINCE = '2026-07-01'
CHUNK = 30
W_STOP, H_STOP = 0.78, 0.55
WORKERS = 3


def arg(k, d=None):
    return sys.argv[sys.argv.index(k) + 1] if k in sys.argv and sys.argv.index(k) + 1 < len(sys.argv) else d


CAP_USD = float(arg('--cap', '150'))
REUSE = '--reuse-v3' in sys.argv
NAME = SETDIR = None
ROWS, KEPT, FIXES = {}, {}, []


def setup(setdir, name):
    """load one set (called by __main__, or by tests with an explicit folder)"""
    global NAME, SETDIR, ROWS, KEPT, FIXES
    NAME, SETDIR = name, os.path.abspath(setdir) + '/'
    ROWS = {str(r['fix_pr']): r for r in map(json.loads, open(SETDIR + 'candidates.jsonl'))}
    KEPT = {f: r for f, r in ROWS.items() if not r['excluded'] and any(c['date'][:10] >= SINCE for c in r.get('candidates', []))}
    FIXES = sorted(KEPT)
    for f, r in KEPT.items():
        H.SZZ[f] = {'sha': r['merge_commit'], 'parent': H.git('rev-parse', r['merge_commit'] + '^1').strip()}
    meta_new = SETDIR + 'prmeta-new.json'
    if os.path.exists(meta_new):   # same injection as newset_attr.add_meta(): missing keys only
        M = H.load_meta()
        for k, v in json.load(open(meta_new)).items():
            M.setdefault(str(k), {'title': v.get('title', ''), 'body': v.get('body') or '', 'mergedAt': v.get('mergedAt')})


import gate_v4 as G
import verify_v4 as V
import cascade_v4 as C4

sha = lambda f: H.SZZ[f]['sha']
par = lambda f: H.SZZ[f]['parent']


def merged(f, pr):
    """merge date of pr, as v3 (newset_attr.outputs): PR metadata mergedAt first, else the commit date. '' = not in
    the fix parent's ancestry."""
    s = H.ancestry_map(par(f)).get(pr)
    if not s:
        return ''
    return ((H.load_meta().get(pr, {}).get('mergedAt')) or H.git('log', '-1', '--format=%cI', s).strip())[:10]


def skip_fn(f, pick):
    """no verifier call for a pick outside the fix parent's ancestry, or (without --verify-older) older than SINCE"""
    d = merged(f, pick)
    if not d:
        return 'not_ancestor'
    if d < SINCE and '--verify-older' not in sys.argv:
        return 'older_origin'
    return None


# ---------- guards (copied from newset_attr.py; spend sums the v4 result files only) ----------
def spend():
    tot = 0.0
    for fn in glob.glob(HERE + f'results-v4-*{NAME}*.jsonl'):
        for l in open(fn):
            try:
                tot += json.loads(l).get('usd', 0) or 0
            except Exception:
                pass
    return tot


def quota():
    os.makedirs('/tmp/llm-worker-empty', exist_ok=True)
    out = MAS + 'transcripts/quota-probe-' + time.strftime('%Y%m%d%H%M%S') + '.jsonl'
    with open(out, 'w') as fh:
        subprocess.run(['claude', '-p', 'reply ok', '--model', 'claude-haiku-4-5-20251001', '--output-format', 'stream-json',
                        '--verbose', '--max-turns', '1'], stdout=fh, stderr=subprocess.DEVNULL, cwd='/tmp/llm-worker-empty', timeout=300)
    q = json.loads(subprocess.run(['python3', 'quota.py', '--json'], capture_output=True, text=True, cwd=MAS).stdout)
    print(f"QUOTA W {q['W']:.2f} H {q['H']:.2f} status {q['status']} spend ${spend():.2f}", flush=True)
    return q


def guard():
    """block until it is safe to start the next chunk; exit at a hard stop"""
    while True:
        if spend() >= CAP_USD:
            sys.exit(f'HARD STOP: spend ${spend():.2f} >= ${CAP_USD}')
        q = quota()
        if (q['W'] or 0) >= W_STOP:
            sys.exit(f"STOP: W {q['W']:.2f} >= {W_STOP}")
        if (q['H'] or 0) >= H_STOP:
            wait = max(60, (q.get('H_resetsAt') or time.time()) - time.time() + 120)
            print(f'H {q["H"]:.2f} >= {H_STOP}: waiting {wait / 60:.0f} min for the 5-hour reset', flush=True)
            time.sleep(wait)
            continue
        return


RETRY_NOTES = ('unparsed', 'no final answer')


def is_error(r):
    return bool(r) and (r.get('note') in RETRY_NOTES or str(r.get('note', '')).startswith('error'))


def stage(fn, items, call, key=lambda x: x, pause=120):
    """resumable stage; an error row is retried ONCE; later rows win when the file is read"""
    from concurrent.futures import ThreadPoolExecutor
    for attempt in range(2):
        done = C4._load(fn)
        todo = [x for x in items if key(x) not in done or (attempt and is_error(done[key(x)]))]
        if attempt:
            todo = [x for x in items if key(x) in done and is_error(done[key(x)]) and not done[key(x)].get('retried')]
        if not todo:
            return
        if attempt:
            print(f'{fn}: retrying {len(todo)} once', flush=True)
            time.sleep(pause)
        def work(x):
            try:
                r = call(x)
            except Exception as e:
                r = {'fix': key(x), 'origin': None, 'note': f'error {e}', 'usd': 0}
            if attempt:
                r['retried'] = True
            with open(HERE + fn, 'a') as fh:
                fh.write(json.dumps(r) + '\n')
        with ThreadPoolExecutor(WORKERS) as ex:
            list(ex.map(work, todo))


def chunked(fn, items, call, key=lambda x: x):
    done = C4._load(fn)
    todo = [x for x in items if key(x) not in done]
    for i in range(0, len(todo), CHUNK):
        guard()
        stage(fn, todo[i:i + CHUNK], call, key)
    if any(is_error(C4._load(fn).get(key(x))) for x in items):
        guard()
        stage(fn, items, call, key)


# ---------- stages ----------
def run(only):
    if any(k.startswith('ANTHROPIC') for k in os.environ):
        sys.exit('ANTHROPIC_* env var set: subscription only, stop')
    os.makedirs('/tmp/llm-worker-empty', exist_ok=True)
    import judge_v3 as J
    import agent_p3 as A
    import cascade_v3 as C3   # needs_hunt() only (git); it reads no result file
    go = lambda st: only in (st, 'all')
    if go('gate'):
        chunked(C4.write_name('gate', NAME), FIXES, lambda f: G.gate(f, sha(f), par(f)))
    GA = C4.load('gate', NAME)
    keep = [f for f in FIXES if not G.not_a_fix(GA.get(f))]
    if go('judge'):
        for k in (1, 2):
            have = C4.load('judge', NAME, REUSE, k)
            chunked(C4.write_name('judge', NAME, k), [f for f in keep if f not in have], lambda f, k=k: J.judge(f, (), k))
        R1, R2 = C4.load('judge', NAME, REUSE, 1), C4.load('judge', NAME, REUSE, 2)
        have3 = C4.load('judge', NAME, REUSE, 3)
        need3 = [f for f in keep if f in R1 and f in R2 and not J.settled(R1[f], R2[f]) and f not in have3]
        chunked(C4.write_name('judge', NAME, 3), need3, lambda f: J.judge(f, (), 3))
    R = {k: C4.load('judge', NAME, REUSE, k) for k in (1, 2, 3)}
    runs = {f: [R[k][f] for k in (1, 2, 3) if f in R[k]] for f in keep}
    if go('agent'):
        have = C4.load('agent', NAME, REUSE)
        todo = [f for f in keep if runs[f] and not C4.majority_any(runs[f]) and f not in have]
        chunked(C4.write_name('agent', NAME), todo, lambda f: A.run(f, (), 1))
    if go('hunt'):
        have = C4.load('hunt', NAME, REUSE)
        hunt = {}
        for f in keep:
            o = rules_high(runs[f])
            if o and f not in have and C3.needs_hunt(f, {'origin': o, 'writer_only': C4.writer_only(runs[f], o)}):
                hunt[f] = o
        chunked(C4.write_name('hunt', NAME), sorted(hunt), lambda f: A.run(f, (), 1, hunt_pick=hunt[f]))
    if go('verify'):
        T = C4.verify_targets(NAME, keep, REUSE, skip_fn)
        for src in C4.SRCS:
            items = [(f, p) for f, p, s in T if s == src]
            chunked(C4.write_name('verify', NAME, 1, src), items,
                    lambda x, src=src: V.verify(x[0], sha(x[0]), par(x[0]), x[1], src, run=1), key=lambda x: x[0])
            V1 = C4.load('verify', NAME, k=1, src=src)
            again = [(f, p) for f, p in items if V1.get(f, {}).get('pick') == p and V.accepted(V1[f])]
            chunked(C4.write_name('verify', NAME, 2, src), again,
                    lambda x, src=src: V.verify(x[0], sha(x[0]), par(x[0]), x[1], src, run=2), key=lambda x: x[0])
    if go('report'):
        report()


def rules_high(runs):
    import rules
    return rules.RULES['majority_one_high'](runs)


# ---------- report ($0) ----------
def v3_answers():
    """v3 answers of this set: <set>/attribution.jsonl when it exists (read-only), else the v3 cascade on reused rows"""
    p = SETDIR + 'attribution.jsonl'
    if os.path.exists(p):
        return {r['fix_pr']: (r['answer'] if r['answer'] != 'abstain' else None) for r in map(json.loads, open(p))}
    if REUSE:
        import cascade_v3 as C3
        return {f: o for f, (o, _) in C3.final(NAME, 'full').items()}
    return {}


def report(write=True):
    res = C4.final(NAME, FIXES, REUSE, '2run', skip_fn)
    res1 = C4.final(NAME, FIXES, REUSE, 'run1', skip_fn)
    final = {}
    for f in FIXES:
        o, st, why = res[f]
        if st == 'pending':                      # leftover after the retries: abstain with a reason
            o, st, why = None, 'abstain', 'verify_missing'
        final[f] = (o, st, why)
    ans = lambda o: o if o and o != 'not_a_fix' else None
    inwin = lambda f, o: bool(o) and merged(f, o) >= SINCE
    v3 = v3_answers()
    n_all = len(FIXES)
    removed = [f for f in FIXES if final[f][1] == 'gate']
    n_gate = n_all - len(removed)
    answered = [f for f in FIXES if ans(final[f][0])]
    a_in = [f for f in answered if inwin(f, final[f][0])]
    run1_only = [f for f in FIXES if res1[f][1] == 'verified' and final[f][1] != 'verified']
    NEW = [(f, final[f][0]) for f in FIXES if ans(final[f][0]) and not v3.get(f)]
    LOST = [(f, v3[f]) for f in FIXES if v3.get(f) and not ans(final[f][0])]
    CHG = [(f, v3[f], final[f][0]) for f in FIXES if v3.get(f) and ans(final[f][0]) and v3[f] != final[f][0]]
    GATE_CHECK = [(f, v3[f]) for f in removed if v3.get(f)]
    R1ONLY = [(f, res1[f][0]) for f in run1_only if not v3.get(f)]
    rep = {
        'name': NAME, 'reuse_v3_rows': REUSE,
        'coverage_full_denominator': {'denominator': n_all, 'answered': len(answered), 'answered_in_window': len(a_in),
                                      'share_in_window': round(len(a_in) / max(1, n_all), 3)},
        'coverage_gate_denominator': {'denominator': n_gate, 'answered_in_window': len(a_in),
                                      'share_in_window': round(len(a_in) / max(1, n_gate), 3)},
        'stages': dict(collections.Counter(s for _, s, _ in final.values())),
        'abstain_reasons': dict(collections.Counter(w for _, s, w in final.values() if s in ('abstain', 'older_origin'))),
        'verified_2run': sum(1 for v in final.values() if v[1] == 'verified'),
        'verified_run1_only_extra': len(run1_only),
        'NEW': len(NEW), 'LOST': len(LOST), 'CHANGED': len(CHG), 'gate_removed': len(removed),
        'gate_removed_v3_answered': len(GATE_CHECK), 'spend_usd_v4_files': round(spend(), 2),
    }
    if not write:
        return rep, final
    with open(HERE + f'v4-attribution-{NAME}.jsonl', 'w') as fh:
        for f in FIXES:
            o, st, why = final[f]
            fh.write(json.dumps({'fix_pr': f, 'answer': o or 'abstain', 'stage': st, 'reason': why,
                                 'out_of_window': bool(ans(o)) and not inwin(f, o), 'v3_answer': v3.get(f),
                                 'run1_alone': res1[f][0] if res1[f][1] == 'verified' else None}) + '\n')
    check_items(NEW, LOST, CHG, GATE_CHECK, R1ONLY)
    json.dump(rep, open(HERE + f'v4-report-{NAME}.json', 'w'), indent=1)
    print(json.dumps(rep, indent=1))
    return rep, final


def check_items(NEW, LOST, CHG, GATE_CHECK, R1ONLY, seed=20261026):
    """pairs for the blind code check: shuffled items with neutral ids (no kind, no version) + a separate key file.
    Decoys: about 1 per 3 real pairs, a PR from the same fix's judge pool that no version named."""
    J1 = C4.load('judge', NAME, REUSE, 1)
    real = [('NEW', f, p) for f, p in NEW] + [('LOST_v3', f, p) for f, p in LOST] + \
           [('CHANGED_v3', f, a) for f, a, b in CHG] + [('CHANGED_v4', f, b) for f, a, b in CHG] + \
           [('GATE_REMOVED_v3_answer', f, p) for f, p in GATE_CHECK] + [('NEW_RUN1_ONLY', f, p) for f, p in R1ONLY]
    rnd = random.Random(seed)
    named = collections.defaultdict(set)
    for _, f, p in real:
        named[f].add(p)
    decoys = []
    fixes = sorted({f for _, f, _ in real})
    rnd.shuffle(fixes)
    for f in fixes[:max(1, len(real) // 3)] if real else []:
        pool = [p for p in (J1.get(f, {}).get('pool') or []) if p not in named[f]]
        if pool:
            decoys.append(('DECOY', f, rnd.choice(pool)))
    items = real + decoys
    rnd.shuffle(items)
    key = {}
    with open(HERE + f'v4-check-items-{NAME}.jsonl', 'w') as fh:
        for i, (kind, f, p) in enumerate(items):
            iid = f'I{i + 1:03d}'
            key[iid] = {'kind': kind, 'fix_pr': f, 'bug_pr': p}
            fh.write(json.dumps({'id': iid, 'fix_pr': f, 'bug_pr': p}) + '\n')
    json.dump({'note': 'key for v4-check-items; do not show to reviewers', 'items': key},
              open(HERE + f'v4-check-key-{NAME}.json', 'w'), indent=1)


def replay():
    rep, final = report(write=False)
    T = C4.verify_targets(NAME, FIXES, REUSE, skip_fn)
    rule_out = [f for f in FIXES if G.rule(sha(f))]
    print(json.dumps({k: rep[k] for k in ('coverage_full_denominator', 'stages', 'abstain_reasons')}))
    print(f'verifier run-1 targets in window: {len(T)} by source {dict(collections.Counter(s for _, _, s in T))}')
    print(f'gate rule (tooling/test only, $0) removes: {len(rule_out)} {rule_out}')
    return T


def dry(n):
    T = replay()
    sizes = collections.defaultdict(list)
    for f in FIXES[:n]:
        sizes['gate'].append(len(G.prompt(f, sha(f), par(f))))
    for f, p, s in T[:n]:
        for v in (1, 2):
            t, _, _ = V.evidence(f, sha(f), par(f), p, variant=v)
            sizes[f'verify{v}'].append(len(t or ''))
    for k, xs in sizes.items():
        print(f'{k}: {len(xs)} prompts built, chars mean {sum(xs) / len(xs):.0f} max {max(xs)} (~{sum(xs) / len(xs) / 3.5:.0f} tokens)')


if __name__ == '__main__':
    if not arg('--set') or not arg('--name'):
        sys.exit(__doc__)
    setup(arg('--set'), arg('--name'))
    if '--replay' in sys.argv:
        replay()
    elif '--dry' in sys.argv:
        n = arg('--dry')
        dry(int(n) if n and n.isdigit() else 10)
    elif '--report' in sys.argv:
        report()
    elif '--run' in sys.argv:
        run(arg('--stage', 'all'))
    else:
        print(__doc__)
