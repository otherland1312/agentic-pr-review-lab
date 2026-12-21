"""Paired A/B runner for l3.3 (DESIGN-L3V3.md sections 7-8, adjudicated; review/L3V3-ADJ.md). New file 2026-10-29. It
changes no frozen file. Arm A = frozen l3.1 (l3v1.py), arm B = l3.1 + repo explorer (l3v3.py, P0b on in the arm-B dir only).
Parts:
  - set 3: newset_run.py patched in memory (run dir newset3-run-v3/, set source newset3/). This file does not read set-3
    data at import; build-set reads it.
  - shared P0 (7.1): P0 runs one time per PR in the arm-A dir; code copies p0.json, s0.json, s0/, pub/, dossier/ to the
    arm-B dir before P0b. P0 runs before the first arm, also when B goes first.
  - arm order per PR (7.1): int(sha256("20261029-l3v3|<pr>"), 16) % 2 == 0 -> A first, else B first. Both arms of a PR
    run in sequence (same session window). An infra stop resumes only the stopped arm, from its cache.
  - start gate: each PR in flight holds 2 x (CAP_PR + DUP_RESERVE) + EXPLORER_USD; spent = l3 agents of both arms + judge
    ledger + explorer files (also .failed). Quota guards as l3 (W stop W_STOP, H pause).
  - leak guard: no .git in /repo or /base of a PR before its first arm.
  - judge (7.2): the frozen judge text and model (judge_step5 / evaluate), on alerts-all.json of each arm. Blind: one
    batch for both arms, items under a hashed tag in a seeded random order, no arm name in the prompt. The words
    "Repo context brief", "explorer" and "brief" in alert text are masked before the judge (count per arm in the report).
    Null control: judge_step5.null_pairs (same wrong fix for both arms), flagged PRs only.
  - report (7.3) and decision (7.4): hits k of n with Clopper-Pearson, paired table, exact one-sided McNemar, guards
    G1-G4, outcome ADOPT / NOT SHOWN (direction positive) / REJECT, n < 20 -> descriptive. Decision code is hashed in
    FREEZE-L3V3.json (decision_sha256).
  - go/no-go (8): explorer only on the 6 set-2 REPO PRs (ceiling/RESULT.md); one blind Opus judge call per PR (fix text +
    brief): does the brief contain a fact that the fix needed (yes / partial / no)? "yes" on fewer than 2 of 6 -> NO-GO.
    Stdout has states and verdicts only (no judge reason, no fix text).
Subscription only (refuses ANTHROPIC_*). Paid commands need --go. Run paid commands through run_w92.py (stop line W 0.92).
    python3 fresh_run_v3.py plan                         -> $0: configuration, arm order, hashes
    python3 fresh_run_v3.py build-set | null-pairs       -> $0 (set 3; not before set 3 is final)
    python3 fresh_run_v3.py go [--parallel P] [--go]     -> PAID: prep, shared P0, both arms per PR, delete trees
    python3 fresh_run_v3.py status                       -> $0
    python3 fresh_run_v3.py judge [--null] [--go]        -> PAID with --go: blind judge of both arms (one batch)
    python3 fresh_run_v3.py report                       -> $0: newset3-run-v3/report-v3.json + outcome line
    python3 fresh_run_v3.py gonogo [--go]                -> PAID with --go: go/no-go check on set 2 (explorer + judge)
    python3 fresh_run_v3.py gonogo-report                -> $0: states, verdicts, decision
    python3 fresh_run_v3.py freeze --by NAME             -> $0: FREEZE-L3V3.json (refused once a go/no-go call exists)
    python3 fresh_run_v3.py check                        -> $0: freeze check"""
import glob, hashlib, inspect, json, math, os, random, re, shutil, subprocess, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
ROOT = os.path.dirname(HERE.rstrip('/')) + '/'
PROJECT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/'
sys.path.insert(0, HERE)
if any(k.startswith('ANTHROPIC_') for k in os.environ):
    raise SystemExit('fresh_run_v3.py: subscription only; unset ANTHROPIC_*')
import l3v3 as V3          # noqa: E402  (imports l3v1: l3_run is l3.1; adds P0b)
import l3_run as L         # noqa: E402

W_STOP = 0.78              # run_w92.py v3run sets 0.92 in memory (owner decision, newset3/AMEND-W92.md)
ARM_SEED = '20261029-l3v3'
ORDER_SEED = '20261029-l3v3-order'
JUDGE_SEED = '20261029-l3v3-judge'
TAG = {'A': 'v3a', 'B': 'v3b'}
NR = HERE + 'newset3-run-v3/'
NS3 = ROOT + 'newset3/'
TOTAL_CAP = 520.0          # 25 PRs x (arm A about $8.4 + arm B about $9.8) + judge + null, with room (design 6: about 30 %W)
MIN_FREE_GB = 12.0
MASK = re.compile(r'repo context brief|explorer|brief', re.I)
MASK_TO = '[context]'
FREEZE_F = HERE + 'FREEZE-L3V3.json'
# go/no-go (8)
GONOGO_PRS = ('36716', '40337', '36558', '39919', '39169', '40547')   # ceiling/RESULT.md, row REPO (PR list only)
GONOGO_TAG = 'v3gonogo'
GONOGO_SET = HERE + 'newset2-run-v1/newset-set.json'
GONOGO_META = ROOT + 'newset2/prmeta-new.json'
GONOGO_MIN_YES = 2
GONOGO_SYS = """ROLE JUDGE. You get two parts.
1. A "repo context brief": facts that an agent collected from a code repository at the time of a pull request (PR),
   before any fix. Each entry has a code place (path:line), a quoted line and a short description.
2. One or more later fix PRs for a bug that this PR caused: title, description and diff.
Question: does the brief contain a fact that the fix needed? A "needed fact" is a code place, contract, caller, callee
behaviour, test, other use of the same name, or other side of a boundary that a reviewer must know to see this bug or
to make this fix, and that the fix depends on.
- "yes": at least one brief entry states such a fact: it points to the code place or behaviour that the fix depends on,
  and its quote or description carries the part that matters.
- "partial": an entry names the right place or symbol, but not the part that matters.
- "no": no entry does this. General text, or a place with no link to the fix, is "no".
Judge only the brief text. Do not give credit for what a reader could guess.
End with ONLY this JSON: {"verdict": "yes|partial|no", "entry": "<the brief line that carries the fact, or empty>",
"reason": "<one sentence>"}"""
NOT_SHOWN_LINE = ('If the explorer has no effect, this outcome comes in about 4 of 10 runs (P(b > c) = 0.37-0.43 at '
                  'n = 25).')
DECISION_N_MIN = 20


def sha_s(s):
    return hashlib.sha256(s.encode()).hexdigest()


def sha_f(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


jload, jdump = L.jload, L.jdump


def no_api_env():
    bad = sorted(k for k in os.environ if k.startswith('ANTHROPIC_'))
    if bad:
        raise SystemExit(f'subscription only: unset {bad}')


# ---------------- arm order (7.1) ----------------
def arm_order(pr):
    return ('A', 'B') if int(sha_s(f'{ARM_SEED}|{pr}'), 16) % 2 == 0 else ('B', 'A')


def arm_dir(arm, pr):
    return L.out_dir(TAG[arm]) + pr


# ---------------- set 3 (newset_run in memory) ----------------
_N = {}


def N_():
    """newset_run patched for set 3 (memory only). Imported on first use; the module globals point to newset3-run-v3/."""
    if _N:
        return _N['N']
    import newset_run as N
    N.NS, N.NR = NS3, NR
    N.SEED = ORDER_SEED
    N.NULL_SEED_NS = ORDER_SEED + '|null'
    N.order_key = lambda pr: N.sha_s(f'{N.SEED}|{pr}')
    N.SET_F, N.FREEZE_F = NR + 'newset-set.json', NR + 'FREEZE-RUN.json'
    N.REMOVED_F = NR + 'REMOVED.json'   # owner removal list for set 3 (written by the set-3 build, not by this file)
    N.NULL_F, N.ATT_F, N.PLAN_F = NR + 'null-pairs.json', NR + 'attempts.json', HERE + 'DESIGN-L3V3.md'
    N.NS_TOTAL_CAP = TOTAL_CAP
    N.NS_W_STOP = W_STOP
    N.TAGS = tuple(TAG.values())
    N.OWN = ('newset_run.py', 'newset_analysis.py', 'fresh_run_v3.py')
    _N['N'] = N
    return N


def install():
    """newset_run.install for set 3, then the arm flag: P0b only in the arm-B run dir."""
    N = N_()
    I = N.install(TAG['A'])
    V3.configure(explorer=True, roots=[L.out_dir(TAG['B'])])
    L.W_STOP = W_STOP
    return I


def total_spent():
    """Both arms (l3 agents incl. old and .failed, via the patched l3 total) + judge ledger + explorer files."""
    return round(L.total_spent() + V3.explorer_total(TAG['B']), 2)


def start_need(n_inflight):
    return (2 * (L.CAP_PR + L.DUP_RESERVE) + V3.EXPLORER_USD) * (n_inflight + 1)


# ---------------- shared P0 (7.1) ----------------
def p0_shared(pr):
    """P0 one time in the arm-A dir (l3.1 P0; arm off there), then the copy into the arm-B dir (only when the arm-B dir has
    no p0.json yet: a resume keeps its own p0.json with the 'v3' record)."""
    a, b = arm_dir('A', pr), arm_dir('B', pr)
    assert not V3.arm_on(a) and V3.arm_on(b), 'arm flag: P0b must be on in the arm-B dir only'
    os.makedirs(a, exist_ok=True)
    if not os.path.exists(f'{a}/p0.json'):
        L.patch_run()
        L.install_harness_env()
        L.stage_p0(pr, a)
    if not os.path.exists(f'{b}/p0.json'):
        V3.share_p0(a, b)
    return jload(f'{a}/p0.json')


def pub_equal_except_dossier(pr):
    """$0 check: sha256 of every pub/ file equal in both arm dirs, except dossier.md; dossier.md of B minus the brief = A."""
    a, b = arm_dir('A', pr) + '/pub', arm_dir('B', pr) + '/pub'
    fa = {os.path.relpath(p, a): sha_f(p) for p in glob.glob(a + '/**', recursive=True) if os.path.isfile(p)}
    fb = {os.path.relpath(p, b): sha_f(p) for p in glob.glob(b + '/**', recursive=True) if os.path.isfile(p)}
    diff = sorted(k for k in set(fa) | set(fb) if fa.get(k) != fb.get(k))
    ok = diff in ([], ['dossier.md'])
    if 'dossier.md' in diff:
        ok = ok and V3.strip_brief(open(b + '/dossier.md').read()) == open(a + '/dossier.md').read()
    return ok, diff


# ---------------- paired run ----------------
def att_key(arm, pr):
    return f'{arm}:{pr}'


def pr_complete(arm, pr):
    d = arm_dir(arm, pr)
    return os.path.exists(f'{d}/summary.json') and os.path.exists(f'{d}/alerts.json') and not os.path.exists(f'{d}/FAILED')


def run_arm(pr, arm, paid):
    """One arm of one PR, with the newset_run attempt rule (key 'A:<pr>' / 'B:<pr>')."""
    N = N_()
    key = att_key(arm, pr)
    if pr_complete(arm, pr) or (paid and not N.may_run(N.attempts(), key)):
        return 'complete' if pr_complete(arm, pr) else 'skip'
    t0 = time.time()
    L.safe_review(pr, TAG[arm], None)
    res = 'complete' if pr_complete(arm, pr) else ('quota' if L.R.QUOTA_STOP.is_set() else ('needgo' if not paid else 'infra'))
    if paid:
        with _att_lock:
            att = N.attempts()
            row = {'start': time.strftime('%F %T', time.localtime(t0)), 'end': time.strftime('%F %T'), 'result': res}
            if res == 'infra':
                row['error_type'] = N.failed_type(arm_dir(arm, pr))
            att.setdefault(key, []).append(row)
            jdump(att, N.ATT_F)
    N.log(f'{pr} arm {arm} ({TAG[arm]}): {res}')
    return res


_att_lock = threading.Lock()


def run_pair(pr, paid):
    leak = V3.git_leak([pr])
    assert not leak, f'.git in a tree of {pr}'
    p0 = p0_shared(pr)
    if (p0 or {}).get('skipped'):
        N_().log(f'{pr}: P0 skipped ({p0.get("skipped")}); both arms skip')
    out = {}
    for arm in arm_order(pr):
        if L.R.QUOTA_STOP.is_set():
            break
        out[arm] = run_arm(pr, arm, paid)
    return out


def go(parallel, paid):
    """Prep in set order (disk guard), then each PR: leak guard, shared P0, both arms in the hashed order; trees are deleted
    when both arms are complete or final."""
    from concurrent.futures import ThreadPoolExecutor
    no_api_env()
    I = install()
    N, S = N_(), I['S']
    if paid:
        N.require_freeze()
        require_freeze()
        L.GO['on'] = True
    stop, gate, inflight = threading.Event(), threading.Lock(), set()

    def done(pr):
        cl = N.classify_attempts(N.attempts())
        return all(pr_complete(a, pr) or cl.get(att_key(a, pr)) == 'infra-final' for a in 'AB')

    def one(pr):
        if stop.is_set() or L.R.QUOTA_STOP.is_set() or done(pr):
            return
        if not N.prepped(pr):
            N.prep([pr], 1, MIN_FREE_GB)
        if not N.prepped(pr):
            N.log(f'{pr}: trees not ready; not started')
            return
        if paid:
            with gate:
                need, spent = start_need(len(inflight)), total_spent()
                if spent + need > TOTAL_CAP:
                    N.log(f'total cap: spent ${spent} + ${need} > ${TOTAL_CAP}; {pr} not started')
                    stop.set()
                    return
                if not L.quota_gate():
                    stop.set()
                    return
                inflight.add(pr)
        try:
            run_pair(pr, paid)
        finally:
            with gate:
                inflight.discard(pr)
        if done(pr):
            drop_tree(pr)
    with ThreadPoolExecutor(parallel) as ex:
        list(ex.map(one, list(S['order'])))
    print(json.dumps({'complete_pairs': sum(all(pr_complete(a, p) for a in 'AB') for p in S['order']),
                      'spent': total_spent(), 'quota_stop': L.R.QUOTA_STOP.is_set()}))


def drop_tree(pr):
    d = f'{L.SB.MX}{pr}'
    for side in ('repo', 'base'):
        shutil.rmtree(f'{d}/{side}', ignore_errors=True)


def status():
    I = install()
    N = N_()
    cl = N.classify_attempts(N.attempts())
    rows = {pr: {a: 'complete' if pr_complete(a, pr) else cl.get(att_key(a, pr), 'not run') for a in 'AB'} | {'order': ''.join(arm_order(pr))}
            for pr in I['S']['order']}
    print(json.dumps({'per_pr': rows, 'spent': total_spent()}, indent=1))


# ---------------- judge (7.2) ----------------
def mask(text):
    """(masked text, count): the words 'Repo context brief', 'explorer', 'brief' (any case) -> MASK_TO."""
    n = len(MASK.findall(text or ''))
    return MASK.sub(MASK_TO, text or ''), n


def judge_alerts(arm, pr):
    """All alerts of one arm (alerts-all.json, before the cap), in the judge_l3 form, masked. (alerts, mask count)."""
    al = jload(f'{arm_dir(arm, pr)}/alerts-all.json')
    if al is None:
        return None, 0
    out, n = [], 0
    for a in al:
        p, k = mask(a.get('problem'))
        n += k
        out.append({'file': a.get('file'), 'line': a.get('line'), 'problem': p, 'severity': 'major', 'confidence': 'medium',
                    'cand': a.get('iid')})
    return out, n


def item_tag(arm, pr, fx, null=False):
    return sha_s(f'{JUDGE_SEED}|{arm}|{pr}|{fx}|{int(null)}')[:16]


def build_judge_items(prs, fixes_of, judge_prompt, null_pairs=None):
    """One batch for both arms. Returns (items, keymap, masks). items: [{'id': hashed tag, 'prompt'}] in a seeded random
    order; keymap: tag -> (arm, pr, fx, null); masks: {arm: count}. No arm name is in an id or a prompt."""
    items, keymap, masks = [], {}, {'A': 0, 'B': 0}
    for pr in prs:
        for arm in 'AB':
            al, n = judge_alerts(arm, pr)
            if al is None:
                continue
            masks[arm] += n
            if null_pairs is not None:
                if not al:
                    continue   # null control: flagged PRs only
                fxs, nul = [null_pairs[pr][1]], True
            else:
                fxs, nul = fixes_of(pr), False
            if not al:
                continue       # no alert: grade 0, no call
            for fx in fxs:
                t = item_tag(arm, pr, fx, nul)
                keymap[t] = (arm, pr, fx, nul)
                items.append({'id': t, 'prompt': judge_prompt(pr, al, fx)})
    random.Random(JUDGE_SEED + ('|null' if null_pairs is not None else '')).shuffle(items)
    return items, keymap, masks


def judge(null, paid):
    no_api_env()
    I = install()
    J, S, N = I['J'], I['S'], N_()
    prs = [p for p in S['order'] if all(pr_complete(a, p) for a in 'AB')]
    np_ = None
    if null:
        nf = jload(N.NULL_F)
        assert nf, 'run null-pairs first'
        np_ = {p: tuple(v) for p, v in J.null_pairs(S).items()}
        assert {p: list(v) for p, v in np_.items()} == nf['pairs'], 'null pairs differ from null-pairs.json'
    items, keymap, masks = build_judge_items(prs, lambda pr: S['bugs'][pr]['fixes'], J.judge_prompt, np_)
    jd = NR + 'judge/'
    cache = jload(jd + 'cache.json', {}) or {}
    ck = 'null' if null else 'main'
    cache.setdefault(ck, {})
    todo = [{'id': it['id'], 'system': J.E_().JUDGE, 'prompt': it['prompt']} for it in items
            if J.sha16(it['prompt']) not in cache[ck]]
    print(json.dumps({'pairs': len(prs), 'items': len(items), 'todo': len(todo), 'est_usd': round(len(todo) * 0.10, 2),
                      'masked': masks}))
    if not paid:
        return None
    require_freeze()
    N.require_freeze()
    if total_spent() + len(todo) * 0.10 > TOTAL_CAP:
        raise SystemExit('total cap')
    if not L.quota_mid():
        raise SystemExit(f'quota stop (W >= {L.W_STOP})')
    usd = 0.0
    if todo:
        job = f"ev-l3v3-{'null' if null else 'judge'}-{J.sha16(chr(10).join(sorted(t['id'] + chr(0) + t['prompt'] for t in todo)))[:10]}"
        got, usd = J.default_call(job, todo)
        miss = [t['id'] for t in todo if t['id'] not in got]
        if miss:
            raise SystemExit(f'{len(miss)} judge items without an answer; run again')
        for t in todo:
            cache[ck][J.sha16(t['prompt'])] = got[t['id']]
        jdump(cache, jd + 'cache.json')
    per = {'A': {}, 'B': {}}
    for it in items:
        arm, pr, fx, _ = keymap[it['id']]
        rec = per[arm].setdefault(pr, {'fixes': {}})
        rec['fixes'][fx] = {**J.parse(cache[ck][J.sha16(it['prompt'])]), 'tag': it['id']}
    for arm in 'AB':
        for pr in prs:
            rec = per[arm].setdefault(pr, {'fixes': {}})
            rec['grade'] = max((v['grade'] for v in rec['fixes'].values()), default=0)
    res = {'null': null, 'per': per, 'masked': masks, 'usd_new': round(usd, 4), 'n_new': len(todo), 'date': time.strftime('%F %T'),
           'judge_sha': sha_s(J.E_().JUDGE)[:12], 'judge_model': J.E_().JUDGE_MODEL}
    jdump(res, jd + ('null.json' if null else 'judge.json'))
    led = jload(NR + 'l3-judge/spend.json', {}) or {}
    led['null' if null else 'judge'] = round(led.get('null' if null else 'judge', 0) + usd, 4)
    jdump(led, NR + 'l3-judge/spend.json')
    print(json.dumps({arm: sum(v['grade'] == 2 for v in per[arm].values()) for arm in 'AB'} | {'usd_new': res['usd_new']}))
    return res


# ---------------- decision code (7.3 / 7.4; hashed in FREEZE-L3V3.json) ----------------
def binom_tail_ge(b, n):
    """P(X >= b), X ~ Binomial(n, 1/2)."""
    return sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n if n else 1.0


def mcnemar_p(b, c):
    """Exact one-sided McNemar (B > A): P(X >= b | b + c discordant pairs, p = 1/2)."""
    return binom_tail_ge(b, b + c)


def paired_table(hit_a, hit_b, prs):
    a = sum(hit_a[p] and hit_b[p] for p in prs)
    b = sum(hit_b[p] and not hit_a[p] for p in prs)
    c = sum(hit_a[p] and not hit_b[p] for p in prs)
    return {'a': a, 'b': b, 'c': c, 'd': len(prs) - a - b - c}


def guards(m):
    """G1-G4 of 7.4. m: null_yes_A/B, usd_A (mean usd of A), usd_B (mean usd_total of B), alerts_A/B (mean all-alerts per
    PR), b3, c3."""
    return {'G1_null': m['null_yes_B'] <= m['null_yes_A'] + 1,
            'G2_cost': m['usd_B'] <= m['usd_A'] + 3.0,
            'G3_alerts': m['alerts_B'] <= 1.3 * m['alerts_A'],
            'G4_top3': m['c3'] - m['b3'] <= 1}


def decide(n, b, c, m):
    """Outcome of 7.4. n = PRs that complete both arms. Returns {'outcome', 'p', 'guards', 'line'}."""
    g = guards(m)
    p = mcnemar_p(b, c)
    if n < DECISION_N_MIN:
        return {'outcome': 'DESCRIPTIVE ONLY', 'p': p, 'guards': g, 'line': f'n = {n} < {DECISION_N_MIN}: no decision (7.1).'}
    if b - c >= 2 and p <= 0.10 and all(g.values()):
        return {'outcome': 'ADOPT', 'p': p, 'guards': g, 'line': 'l3.3 becomes the frozen version.'}
    if b > c and all(g.values()):
        return {'outcome': 'NOT SHOWN (direction positive)', 'p': p, 'guards': g,
                'line': 'l3.1 stays frozen. No claim of a gain. ' + NOT_SHOWN_LINE}
    why = 'b <= c' if b <= c else 'guard failed: ' + ', '.join(k for k, v in g.items() if not v)
    return {'outcome': 'REJECT', 'p': p, 'guards': g, 'line': f'Keep l3.1 ({why}).'}


def gonogo_decide(verdicts):
    """8: 'yes' on fewer than GONOGO_MIN_YES of the PRs -> NO-GO (no A/B run). verdicts: {pr: 'yes'|'partial'|'no'}."""
    k = sum(v == 'yes' for v in verdicts.values())
    if k < GONOGO_MIN_YES:
        return {'decision': 'NO-GO', 'yes': k, 'n': len(verdicts), 'line': 'brief does not carry the needed facts; no A/B run'}
    return {'decision': 'GO', 'yes': k, 'n': len(verdicts),
            'line': 'go (weak evidence: in-sample; no gain claim from this check)'}


DECISION_CODE = (binom_tail_ge, mcnemar_p, paired_table, guards, decide, gonogo_decide)
DECISION_CONST = {'DECISION_N_MIN': DECISION_N_MIN, 'GONOGO_MIN_YES': GONOGO_MIN_YES, 'NOT_SHOWN_LINE': NOT_SHOWN_LINE,
                  'ARM_SEED': ARM_SEED, 'JUDGE_SEED': JUDGE_SEED, 'MASK': MASK.pattern, 'GONOGO_PRS': list(GONOGO_PRS),
                  'GONOGO_SYS': GONOGO_SYS}


def decision_sha():
    src = ''.join(inspect.getsource(f) for f in DECISION_CODE) + json.dumps(DECISION_CONST, sort_keys=True)
    return sha_s(src)


# ---------------- report ($0) ----------------
def brief_refs(d):
    """Kept brief entries of an arm-B dir: (set of 'file:line' strings with +-3 lines, list of normalised quotes)."""
    b = jload(f'{d}/explorer/brief.json') or {}
    locs, quotes = set(), []
    for blk in b.get('blocks') or []:
        for e in blk.get('entries') or []:
            for k in range(-V3.QUOTE_WIN, V3.QUOTE_WIN + 1):
                locs.add(f"{e['file']}:{e['line'] + k}")
            for ql in str(e.get('quote') or '').splitlines():
                q = L.norm(ql)
                if len(q) >= V3.QUOTE_MIN:
                    quotes.append(q)
    return locs, quotes


def linked(text, locs, quotes):
    t = str(text or '')
    if any(x in t for x in locs):
        return True
    n = L.norm(t)
    return any(q in n for q in quotes)


def attribution(prs, hit_iids):
    """7.3 idea level ($0, a description): idea text (p2.json) + alert evidence of the same iid, against the arm-B brief
    entries of the same PR, for both arms (arm A = base rate). hit_iids: {arm: {pr: set(iid)}}."""
    out = {}
    for arm in 'AB':
        n = nl = h = hl = 0
        for pr in prs:
            locs, quotes = brief_refs(arm_dir('B', pr))
            if not locs and not quotes:
                continue
            ev = {a.get('iid'): json.dumps(a.get('evidence')) for a in jload(f'{arm_dir(arm, pr)}/alerts-all.json', []) or []}
            for it in (jload(f'{arm_dir(arm, pr)}/p2.json') or {}).get('ideas') or []:
                txt = json.dumps(it) + ' ' + ev.get(it.get('iid'), '')
                lk = linked(txt, locs, quotes)
                n += 1
                nl += lk
                if it.get('iid') in hit_iids[arm].get(pr, set()):
                    h += 1
                    hl += lk
        out[arm] = {'ideas': n, 'brief_linked': nl, 'share': round(nl / n, 3) if n else None, 'hit_ideas': h,
                    'hit_ideas_linked': hl}
    return out


def report():
    import newset_analysis as NA
    I = install()
    S = I['S']
    jr, nr = jload(NR + 'judge/judge.json'), jload(NR + 'judge/null.json')
    assert jr, 'run judge first'
    prs = [p for p in S['order'] if all(pr_complete(a, p) for a in 'AB')]
    left = {p: {a: 'complete' if pr_complete(a, p) else 'not complete' for a in 'AB'} for p in S['order'] if p not in prs}
    hit = {arm: {p: (jr['per'][arm].get(p) or {}).get('grade') == 2 for p in prs} for arm in 'AB'}
    part = {arm: sum((jr['per'][arm].get(p) or {}).get('grade') == 1 for p in prs) for arm in 'AB'}
    hit_iids, top3 = {'A': {}, 'B': {}}, {'A': {}, 'B': {}}
    alerts_n, shown_n, usd, st = {'A': [], 'B': []}, {'A': [], 'B': []}, {'A': [], 'B': []}, {}
    for arm in 'AB':
        for p in prs:
            d = arm_dir(arm, p)
            alla = jload(f'{d}/alerts-all.json', []) or []
            shown = {a['iid'] for a in jload(f'{d}/alerts.json', []) or []}
            idx = [v.get('finding_index') for v in ((jr['per'][arm].get(p) or {}).get('fixes') or {}).values() if v.get('grade') == 2]
            iids = {alla[i]['iid'] for i in idx if isinstance(i, int) and 0 <= i < len(alla)}
            hit_iids[arm][p] = iids
            top3[arm][p] = bool(iids & shown)
            alerts_n[arm].append(len(alla))
            shown_n[arm].append(len(shown))
            s = jload(f'{d}/summary.json') or {}
            usd[arm].append(s.get('usd_total', s.get('usd')) if arm == 'B' else s.get('usd'))
            if arm == 'B':
                st[s.get('explorer_state')] = st.get(s.get('explorer_state'), 0) + 1
    mean = lambda xs: round(sum(x or 0 for x in xs) / max(1, len(xs)), 3)
    t = paired_table(hit['A'], hit['B'], prs)
    t3 = paired_table(top3['A'], top3['B'], prs)
    nul = {arm: sum(v.get('grade') == 2 for v in ((nr or {}).get('per') or {}).get(arm, {}).values()) for arm in 'AB'}
    m = {'null_yes_A': nul['A'], 'null_yes_B': nul['B'], 'usd_A': mean(usd['A']), 'usd_B': mean(usd['B']),
         'alerts_A': mean(alerts_n['A']), 'alerts_B': mean(alerts_n['B']), 'b3': t3['b'], 'c3': t3['c']}
    dec = decide(len(prs), t['b'], t['c'], m)
    res = {'n_pairs': len(prs), 'left_out': left,
           'hits_all_alerts': {arm: {'k': sum(hit[arm].values()), 'n': len(prs),
                                     'cp95': list(NA.clopper_pearson(sum(hit[arm].values()), len(prs)))} for arm in 'AB'},
           'paired': t, 'mcnemar_one_sided_p': round(dec['p'], 4), 'top3_hits': {arm: sum(top3[arm].values()) for arm in 'AB'},
           'paired_top3': t3, 'partial': part, 'comments_per_pr': {'all': {a: mean(alerts_n[a]) for a in 'AB'},
                                                                   'top3': {a: mean(shown_n[a]) for a in 'AB'}},
           'null_yes': nul, 'usd_mean': {'A': m['usd_A'], 'B_total': m['usd_B']}, 'explorer_states': st,
           'masked_words': jr.get('masked'), 'attribution': attribution(prs, hit_iids), 'guard_values': m,
           'decision': dec, 'decision_sha256': decision_sha(), 'null_judged': nr is not None,
           'power_note': ('At n = 20-30 the test can show only a large effect. NOT SHOWN also comes in about 4 of 10 runs '
                          'with no effect. A REJECT does not show that the explorer has no value.')}
    jdump(res, NR + 'report-v3.json')
    print(json.dumps({k: v for k, v in res.items() if k not in ('attribution', 'left_out')}, indent=1))
    print(f"OUTCOME: {dec['outcome']}. {dec['line']}")
    return res


# ---------------- go/no-go on set 2 (8) ----------------
def gonogo_dir(pr):
    return L.out_dir(GONOGO_TAG) + pr


def gonogo_set():
    s = jload(GONOGO_SET)
    assert s and all(p in s['bugs'] for p in GONOGO_PRS), 'go/no-go PRs must be set-2 bug PRs'
    return s


def gonogo_prep(pr, s, log):
    """prep.sh for one set-2 PR (disk guard MIN_FREE_GB)."""
    if V3.prepped(pr):
        return True
    fg = shutil.disk_usage(L.SB.MX).free / 1e9
    if fg < MIN_FREE_GB:
        log(f'{pr}: not prepped: disk free {fg:.1f} GB < {MIN_FREE_GB} GB')
        return False
    p = subprocess.run([HERE + 'prep.sh', pr, s['bugs'][pr]['sha']], capture_output=True, text=True)
    log(f"{pr}: prep {' | '.join((p.stdout + p.stderr).strip().splitlines()[-2:])[:300]}")
    return V3.prepped(pr)


def gonogo_explore(paid):
    """Explorer only (no P1-P5) on the 6 PRs: copy the stored set-2 l3.1 P0 output, run P0b, delete the trees."""
    s = gonogo_set()
    out = L.out_dir(GONOGO_TAG)
    os.makedirs(out, exist_ok=True)
    log = lambda m: (print(m, flush=True), open(out + 'gonogo.log', 'a').write(f"{time.strftime('%F %T')} {m}\n"))
    V3.configure(explorer=True, roots=[out])
    L.W_STOP = W_STOP
    if paid:
        L.GO['on'] = True
    for pr in GONOGO_PRS:
        d = gonogo_dir(pr)
        b = jload(f'{d}/explorer/brief.json') or {}
        if b.get('state') and b.get('state') != 'INFRA':
            continue
        if L.R.QUOTA_STOP.is_set():
            log('quota stop')
            break
        src = V3.SET2 + pr
        assert os.path.isdir(f'{src}/dossier') and os.path.exists(f'{src}/p0.json'), f'{pr}: not a stored set-2 PR'
        if not paid:
            log(f'{pr}: needs --go')
            continue
        if not gonogo_prep(pr, s, log):
            continue
        leak = V3.git_leak([pr])
        assert not leak, f'.git in a tree of {pr}'
        if not os.path.exists(f'{d}/p0.json'):
            V3.share_p0(src, d)
        try:
            V3.stage_p0b(pr, d, jload(f'{d}/p0.json'))
        except L.NeedGo as e:
            log(f'{pr}: {e}')
            continue
        except RuntimeError as e:
            log(f'{pr}: {e}')
            continue
        b = jload(f'{d}/explorer/brief.json') or {}
        log(f"{pr}: explorer state {b.get('state')} kept {b.get('n_kept')} usd {round(V3.explorer_spent(d), 2)}")
        drop_tree(pr)


def gonogo_items():
    """One item per PR with an OK brief: fix text of all its fixes + the brief section. PRs without a brief: verdict 'no'
    by code (no call)."""
    s = gonogo_set()
    import judge_step5 as J
    E = J.E_()
    prep_mod = sys.modules['prep']
    meta = jload(GONOGO_META, {}) or {}
    for fx, fs in s['fix_sha'].items():   # as newset_run.install: set-2 fix texts (title, body, diff)
        if fx not in prep_mod.META:
            prep_mod.META[fx] = {'title': (meta.get(fx) or {}).get('title', ''), 'body': (meta.get(fx) or {}).get('body') or ''}
        prep_mod.FIXSHA.setdefault(fx, fs)
    items, states = [], {}
    for pr in GONOGO_PRS:
        b = jload(f'{gonogo_dir(pr)}/explorer/brief.json') or {}
        states[pr] = b.get('state')
        if b.get('state') == 'OK' and b.get('section'):
            fx = ''.join(E.fix_text(f) for f in s['bugs'][pr]['fixes'])
            items.append({'id': pr, 'system': GONOGO_SYS, 'prompt': f"# Part 1\n{b['section']}\n\n# Part 2\n{fx}"})
    return items, states, E


def gonogo_parse(out):
    m = re.findall(r'"verdict"\s*:\s*"(yes|partial|no)"', out or '')
    return m[-1] if m else 'no'


def gonogo_judge(paid):
    no_api_env()
    items, states, E = gonogo_items()
    jd = L.out_dir(GONOGO_TAG) + 'judge/'
    res = jload(jd + 'result.json', {}) or {}
    todo = [it for it in items if it['id'] not in (res.get('verdicts') or {})]
    print(json.dumps({'states': states, 'judge_items': len(items), 'todo': len(todo)}))
    if not paid or not todo:
        return
    L.W_STOP = W_STOP
    if not L.quota_mid():
        raise SystemExit(f'quota stop (W >= {L.W_STOP})')
    job = f"ev-l3v3-gonogo-{sha_s(chr(10).join(sorted(t['id'] + chr(0) + t['prompt'] for t in todo)))[:10]}"
    got = E.run_job(job, todo, E.JUDGE_MODEL, E.JUDGE_EFFORT)
    rows = E.load(job)
    usd = sum(((rows.get(t['id']) or {}).get('usage') or {}).get('listUsd', 0) or 0 for t in todo)
    res.setdefault('verdicts', {})
    res.setdefault('outputs', {})   # judge reasons: stored for audit, never printed
    for t in todo:
        if t['id'] in got:
            res['verdicts'][t['id']] = gonogo_parse(got[t['id']])
            res['outputs'][t['id']] = got[t['id']]
    res.update({'judge_model': E.JUDGE_MODEL, 'judge_effort': E.JUDGE_EFFORT, 'judge_sha': sha_s(GONOGO_SYS)[:12],
                'usd': round((res.get('usd') or 0) + usd, 4), 'date': time.strftime('%F %T')})
    os.makedirs(jd, exist_ok=True)
    jdump(res, jd + 'result.json')


def gonogo_report():
    """States, verdicts (no reason) and the decision. A PR with no OK brief counts as 'no'."""
    res = jload(L.out_dir(GONOGO_TAG) + 'judge/result.json', {}) or {}
    rows, verdicts, usd_ex = {}, {}, 0.0
    for pr in GONOGO_PRS:
        d = gonogo_dir(pr)
        b = jload(f'{d}/explorer/brief.json') or {}
        st = b.get('state')
        v = (res.get('verdicts') or {}).get(pr) if st == 'OK' else ('no' if st else None)
        ue = round(V3.explorer_spent(d), 2)
        usd_ex += ue
        rows[pr] = {'state': st, 'verdict': v, 'targets': len(b.get('targets') or []), 'kept': b.get('n_kept'),
                    'targets_with_entry': b.get('n_targets_with_entry'), 'bytes': b.get('bytes'), 'usd_explorer': ue,
                    'quote_pass': round(b['n_quote_ok'] / b['n_checked'], 3) if b.get('n_checked') else None}
        if v is not None:
            verdicts[pr] = v
    out = {'per_pr': rows, 'usd_explorer': round(usd_ex, 2), 'usd_judge': res.get('usd'),
           'complete': len(verdicts) == len(GONOGO_PRS)}
    if out['complete']:
        out['decision'] = gonogo_decide(verdicts)
    print(json.dumps(out, indent=1))
    if out['complete']:
        jdump(out, L.out_dir(GONOGO_TAG) + 'GONOGO.json')
    return out


# ---------------- freeze (8: after the smoke, before the go/no-go) ----------------
def freeze_files():
    """l3v3 files, this file, the new tests, and every local module that l3v3 and this file import (l3.1 and l3)."""
    import judge_step5 as J
    J.E_()
    own = ['l3v3.py', 'prompts_l3v3.py', 'tests_l3v3.py', 'fresh_run_v3.py', 'tests_fresh_v3.py', 'run_w92.py',
           'newset_run.py', 'newset_analysis.py', 'judge_l3.py', 'judge_step5.py', 'l3v1.py', 'prompts_l3v1.py', 'tests_l3v1.py',
           'prep.sh']
    fs = {f: HERE + f for f in own}
    for m in list(sys.modules.values()):
        p = os.path.abspath(getattr(m, '__file__', None) or '/')
        if p.startswith(PROJECT) and p.endswith('.py'):
            fs.setdefault(os.path.relpath(p, HERE), p)
    return dict(sorted(fs.items()))


def freeze(by):
    if glob.glob(L.out_dir(GONOGO_TAG) + '*/explorer/EXPLORER.json*') or os.path.exists(FREEZE_F):
        raise SystemExit('FREEZE-L3V3.json exists or a go/no-go call exists: the freeze is fixed (log a crash fix as an amendment)')
    import prompts_l3v3 as P3
    fz = {'status': 'frozen', 'by': by, 'date': time.strftime('%F %T'),
          'rule': ('After this freeze the explorer prompts (prompts_l3v3.py), the target rule and the decision code never '
                   'change. Only a crash fix that does not change the brief text is allowed; each one is logged under '
                   '"amendments" with the new file hash. Freeze point: after the smoke (out-l3-v3smoke/), before the '
                   'go/no-go (DESIGN-L3V3.md section 8).'),
          'sha256': {k: sha_f(p) for k, p in freeze_files().items()},
          'explorer_prompt_sha': L.sha(P3.all_texts())[:12], 'l3v3_code_sha': V3.code_sha(),
          'decision_sha256': decision_sha(), 'decision_code': [f.__name__ for f in DECISION_CODE],
          'decision_const': sorted(DECISION_CONST), 'amendments': []}
    jdump(fz, FREEZE_F)
    print(json.dumps({k: fz[k] for k in ('status', 'date', 'explorer_prompt_sha', 'l3v3_code_sha', 'decision_sha256')} |
                     {'n_files': len(fz['sha256'])}))


def check_freeze(verbose=True):
    fz = jload(FREEZE_F)
    if not fz:
        bad = ['no FREEZE-L3V3.json']
    else:
        cur = dict(fz['sha256'])
        for a in fz.get('amendments') or []:
            cur.update(a.get('sha256') or {})
        bad = [f'{k}: hash differs' for k, h in cur.items() if not os.path.exists(HERE + k) or sha_f(HERE + k) != h]
        if decision_sha() != fz['decision_sha256']:
            bad.append('decision code differs')
    if verbose:
        print(json.dumps({'freeze_ok': not bad, 'problems': bad}))
    return bad


def require_freeze():
    bad = check_freeze(False)
    if bad:
        raise SystemExit(f'FREEZE-L3V3 check failed (no paid call): {bad}')


def plan():
    out = {'run_dir': NR, 'set_source': NS3, 'tags': TAG, 'arm_seed': ARM_SEED, 'total_cap_usd': TOTAL_CAP, 'w_stop': W_STOP,
           'start_need_per_pr': start_need(0), 'gonogo_prs': {p: ''.join(arm_order(p)) for p in GONOGO_PRS},
           'decision_sha256': decision_sha(), 'freeze_ok': not check_freeze(False)}
    print(json.dumps(out, indent=1))
    return out


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, dflt=None: a[a.index(k) + 1] if k in a else dflt
    cmd = a[0] if a else ''
    paid = '--go' in a
    if cmd == 'plan':
        plan()
    elif cmd == 'build-set':
        N_().build_set()
    elif cmd == 'null-pairs':
        install()
        N_().null_pairs_cmd()
    elif cmd == 'go':
        go(int(opt('--parallel', '2')), paid)
    elif cmd == 'status':
        status()
    elif cmd == 'judge':
        judge('--null' in a, paid)
    elif cmd == 'report':
        report()
    elif cmd == 'gonogo':
        no_api_env()
        if paid:
            require_freeze()
        gonogo_explore(paid)
        gonogo_judge(paid)
        gonogo_report()
    elif cmd == 'gonogo-report':
        gonogo_report()
    elif cmd == 'freeze':
        freeze(opt('--by') or (_ for _ in ()).throw(SystemExit('freeze needs --by NAME')))
    elif cmd == 'check':
        check_freeze()
    else:
        print(__doc__)
