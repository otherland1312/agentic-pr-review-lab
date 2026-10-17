"""FA core (review/FA-METHOD.md section 5, steps 2, 4, 5; FA-DECISION section 3, build steps 2-3; fixes FA-CORE-DECISION D1-D13).
One item = one neutral text {id, pr, file, line_range, claim, trigger, wrong_outcome, expected_outcome} (JSON lines file).
    python3 fa_verify.py render <items.jsonl> [--id ID]          -> print the verifier system prompt + prompt (no model)
    python3 fa_verify.py run <items.jsonl> --go [--ids a,b] [--parallel N] [--tip]
                                                                -> verifier agent (PAID), harness replay, oracle check, [tip replay]
    python3 fa_verify.py replay <items.jsonl> [--ids a,b] [--tip] -> harness replay + oracle check of a cached verifier ($0)
    python3 fa_verify.py pick-dry [--seed 20261011]             -> fa-out/dry-items.jsonl + fa-out/dry-exclusions.json
Items marked "reserve": true run only if --ids names them.
Output: fa-out/<pr>/verify-<id>.json. The agent cache and kept files are in fa-out/<pr>/agents and fa-out/<pr>/keep (run.agent).
This file imports run.py helpers; it changes none."""
import glob, hashlib, json, os, re, shlex, shutil, sys, threading
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
_CWD = os.getcwd()
import run as R
os.chdir(_CWD)   # an import inside run.py changes the working directory
import prompts_fa as PF
import fa_oracle as FO

SB = R.SB
FA_OUT = os.path.join(HERE, os.environ.get('FA_OUT_DIR', 'fa-out')) + '/'   # an absolute FA_OUT_DIR is used as is
VERIFIER_USD, VERIFIER_TURNS = 6.0, 40          # FA-METHOD section 5, step 2
ITEM_MAX_CHARS = 600                            # FA-METHOD section 4, step 1 (D12)
SPL = R.SPL
SMOKE_ITER = set(SPL['SMOKE']['bugs'] + SPL['SMOKE']['clean'] + SPL['ITER']['bugs'] + SPL['ITER']['clean'])
GATE = set(SPL['GATE']['bugs'] + SPL['GATE']['clean'])
GATE_B2 = set(SPL.get('GATE_B2') or [])
POOL_C = set(SPL['POOL']['clean'])
ID_RX = re.compile(r'^[A-Za-z0-9_-]{1,40}$')
TEXT_FIELDS = ('claim', 'trigger', 'wrong_outcome', 'expected_outcome')


# ---------------- items and access rules ----------------
def item_chars(it):
    return sum(len(str(it.get(k) or '')) for k in TEXT_FIELDS)


def load_items(path, ids=None):
    items = [json.loads(l) for l in open(path) if l.strip()]
    seen = set()
    for it in items:
        assert ID_RX.match(str(it.get('id', ''))), f"bad item id: {it.get('id')}"
        assert it['id'] not in seen, f"duplicate item id: {it['id']}"          # D8
        seen.add(it['id'])
        assert str(it.get('pr')) in R.DEV, f"{it.get('pr')} is not a dev PR"
        assert item_chars(it) <= ITEM_MAX_CHARS, f"{it['id']}: item text has {item_chars(it)} > {ITEM_MAX_CHARS} characters"   # D12
        it['pr'] = str(it['pr'])
    if ids:
        want = set(ids)
        items = [it for it in items if it['id'] in want]
    else:
        items = [it for it in items if not it.get('reserve')]   # D13: a reserve item runs only if --ids names it
    return items


def allowed(pr):
    """FA-METHOD section 10, rule 1: no FA output on SMOKE, ITER or GATE items before the matching trigger.
    FA_PHASE=gate (after the gate result file is hashed) or FA_PHASE=smoke (after the SMOKE series stops) opens those sets."""
    ph = os.environ.get('FA_PHASE', '')
    if pr in GATE:
        return ph == 'gate'
    if pr in SMOKE_ITER:
        return ph == 'smoke'
    return True


# ---------------- /pr for the verifier (no s0.md, no map.md, no findings) ----------------
_pub_locks, _pub_guard = {}, threading.Lock()


def pub_dir(pr):
    with _pub_guard:   # D7: one lock per PR
        lk = _pub_locks.setdefault(pr, threading.Lock())
    with lk:
        return _pub_dir(pr)


def _pub_dir(pr):
    d = f'{FA_OUT}{pr}'
    pub = f'{d}/pub-verifier'
    if os.path.exists(f'{pub}/.ok'):
        return pub
    sha = SPL['sha'][pr]
    tree = f'{SB.MX}{pr}/repo'
    shutil.rmtree(pub, ignore_errors=True)
    os.makedirs(f'{pub}/hunks')
    hs, names = R.hunks(sha)
    open(f'{pub}/pr.md', 'w').write(R.pr_text(pr))
    open(f'{pub}/files.txt', 'w').write(R.git('show', '--numstat', '--no-renames', '--first-parent', '--format=', sha))
    open(f'{pub}/diff.patch', 'w').write(R.git('show', '--no-renames', '--first-parent', '--format=', '-U5', sha))
    for h in hs:
        open(f"{pub}/hunks/{h['id']}.patch", 'w').write(h['text'])
    open(f'{pub}/hunks/index.tsv', 'w').write('id\tfile\thunk header\tsize\n' + '\n'.join(
        f"{h['id']}\t{h['file']}\t{h['head'][:90]}\t+{h['add']} -{h['rem']}" for h in hs))
    pkgs = {}
    for f in names:
        pd = R.pkg_of(tree, f)
        if pd and pd not in pkgs:
            pkgs[pd] = R.runner_of(tree, pd)
    if any(re.search(r'^packages/@n8n/db/|/migrations/|/entities/', f) for f in names) and 'packages/cli' not in pkgs:
        pkgs['packages/cli'] = R.runner_of(tree, 'packages/cli')
    md = ['# Test runners of the changed packages (computed by code; commands are not probed)',
          'Replace <file> with the test path relative to the package directory. Only the changed packages and their dependencies are built.',
          'The harness runs your test file with the command below that matches its path (unit, integration or migration).']
    for pd in sorted(pkgs):
        r = pkgs[pd]
        md.append(f"- `{r['pkg']}` ({pd}): runner {r['runner']}" + (f"\n  - unit: `{r['cmd']}`" if r['cmd'] else '') +
                  (f"\n  - integration (SQLite): `{r['integration_cmd']}`" if r['integration_cmd'] else '') +
                  (f"\n  - migration (SQLite): `{r['migration_cmd']}`" if r['migration_cmd'] else ''))
    open(f'{pub}/runner.md', 'w').write('\n'.join(md) + '\n')
    open(f'{pub}/.ok', 'w').write('ok')
    return pub


# ---------------- verifier output ----------------
def norm_output(js):
    """Normalise the verifier JSON to the FA-METHOD step 2 schema. Unknown values become None (never a pass)."""
    js = js or {}
    pick = lambda v, allowed_: v if v in allowed_ else None
    s = lambda k: str(js.get(k) or '').strip()
    ep = js.get('entry_point') if isinstance(js.get('entry_point'), dict) else {'type': None, 'where': str(js.get('entry_point') or '')}
    return {'result': pick(s('result').upper(), PF.RESULTS), 'kind': pick(s('kind'), PF.KINDS), 'test_file': s('test_file'),
            'cmd': s('cmd'), 'repo_result': s('repo_result')[:600], 'base_result': s('base_result')[:600],
            'oracle_quote': str(js.get('oracle_quote') or ''), 'oracle_location': s('oracle_location'),
            'entry_point': {'type': pick(str(ep.get('type') or '').strip(), PF.ENTRY_POINTS), 'where': str(ep.get('where') or '')[:300]},
            'data_path': s('data_path')[:600], 'config': s('config')[:400], 'config_tier': pick(s('config_tier').upper(), PF.TIERS),
            'trigger_found': pick(s('trigger_found').lower(), ('yes', 'no')), 'security': pick(s('security').lower(), ('yes', 'no')),
            'notes': s('notes')[:600], 'salvaged': bool(js.get('_salvaged'))}


def written_tests(keep_root):
    """ALL test-pattern files the agent wrote or changed (tree-diff/repo first, then tree-diff/base). Source edits are never
    replayed (as run.rerun). The oracle uses this full set for own-test detection (A2); the replay uses replay_files() (D2)."""
    files = {}
    for side in ('repo', 'base'):
        root = f'{keep_root}/tree-diff/{side}'
        for dp, _, fn in os.walk(root) if os.path.isdir(root) else []:
            for f in fn:
                p = os.path.join(dp, f)
                rel = os.path.relpath(p, root)
                if R.TESTFILE.search(rel) and not os.path.islink(p):
                    files.setdefault(rel, open(p, errors='replace').read())
    return files


def replay_files(all_files, test_rel, repo_tree, base_tree):
    """D2: the replay set = test_rel + harvested test-pattern files that exist in neither original tree.
    Returns (files, rejected): rejected = files that exist in an original tree (the agent changed an existing test, helper or mock)."""
    files, rejected = {}, []
    for rel, txt in sorted(all_files.items()):
        if os.path.lexists(f'{repo_tree}/{rel}') or os.path.lexists(f'{base_tree}/{rel}'):
            rejected.append(rel)
        else:
            files[rel] = txt
    if test_rel not in files and test_rel not in rejected:
        rejected.append(test_rel + ' (not written by the agent)')
    return files, rejected


# ---------------- harness replay (FA-METHOD section 5, step 5) ----------------
def harness_cmd(tree, rel):
    """D1: the replay command is built by the harness from the package runner (as /pr/runner.md). None = no runner command."""
    if any(part.startswith('-') for part in rel.split('/')):
        # FA-CORE-FIXCHECK D1: a path part like "--config=x.test.ts" would become a runner option
        return None
    pd = R.pkg_of(tree, rel)
    if not pd:
        return None
    sub = os.path.relpath(rel, pd)
    t = R.cmd_for(R.runner_of(tree, pd), sub)
    return t.replace('<file>', shlex.quote(sub)) if t else None


# Dry-run finding: R.fail_sig misses jest matcher detail lines ("Expected value:", "Received array:"). FA-local extension;
# run.py stays unchanged during loop 1 (the same gap exists there; noted for loop 2).
JEST_SIG = re.compile(r'^\s*((?:Expected|Received)(?: [a-z]+)*: .+|expect\((?:received|value)\)\.\w+\(.*\).*)$', re.M)


def fa_sig(out):
    return sorted(set(R.fail_sig(out)) | {re.sub(r'\s+', ' ', m.group(1).strip())[:200] for m in JEST_SIG.finditer(out)})


def sig8(out):
    """D4: failure signature, assertion lines before diff lines, at most 8."""
    return sorted(fa_sig(out), key=lambda x: (bool(re.match(r'^[-+] ', x)), x))[:8]


def one_run(repo_tree, base_tree, cmd, files):
    r1, o1 = R.run_in_tree(repo_tree, cmd, extra=files)
    s1 = fa_sig(o1)
    x = {'repo': R.classify(r1, o1), 'repo_sig': sig8(o1), 'repo_tail': o1[-600:]}
    if base_tree:
        r2, o2 = R.run_in_tree(base_tree, cmd, extra=files)
        s2 = fa_sig(o2)
        x.update({'base': R.classify(r2, o2), 'base_ran_ok': R.tests_ran_ok(o2), 'same_failure_on_base': bool(s1) and set(s1) <= set(s2),
                  'base_sig': sig8(o2), 'base_tail': o2[-600:]})
    return x


def run_reproduces(x, kind):
    """One run (repo + base) against the rule of its kind. Same rules as run.rerun(), applied per run."""
    if x['repo'] != 'assertion':
        return False
    if kind == 'regression':
        return x.get('base') == 'pass' and bool(x.get('base_ran_ok'))
    return bool(x['repo_sig']) and not x.get('same_failure_on_base')


def majority(runs, judge, runner, tie=False):
    """2 runs; if they disagree, a 3rd run. The value with at least 2 votes decides; with no such value, `tie` (D3)."""
    runs = list(runs)
    while len(runs) < 2:
        runs.append(runner())
    a, b = judge(runs[0]), judge(runs[1])
    if a == b:
        return a, runs
    runs.append(runner())
    vals = [judge(x) for x in runs]
    for v in vals:
        if vals.count(v) >= 2:
            return v, runs
    return tie, runs


def check_test_path(test_file):
    m = re.match(r'^/(repo|base)/(.+)$', os.path.normpath(test_file or ''))
    if not m or '..' in m.group(2).split('/'):
        return None, f'bad test path: {test_file}'
    return m.group(2), None


def replay_merge(pr, out, all_files, repo_tree=None, base_tree=None):
    """Harness replay of the verifier test on /repo and /base (2 runs each, 3rd on disagreement). Pass = REPRODUCED."""
    repo_tree = repo_tree or f'{SB.MX}{pr}/repo'
    base_tree = base_tree or f'{SB.MX}{pr}/base'
    agent_cmd = out.get('cmd') or ''
    res = {'reproduced': False, 'kind': out.get('kind'), 'agent_cmd': agent_cmd, 'runs': []}
    if out.get('kind') not in PF.KINDS:   # D11: a null kind never counts as a pass
        return {**res, 'why': 'kind missing'}
    rel, why = check_test_path(out.get('test_file'))
    if not rel:
        return {**res, 'why': why}
    files, rejected = replay_files(all_files, rel, repo_tree, base_tree)
    res.update({'test_rel': rel, 'replay_files': sorted(files), 'rejected_files': rejected})
    if rejected:
        return {**res, 'why': 'agent changed an existing test, helper or mock file: ' + ', '.join(rejected)}
    cmd = harness_cmd(repo_tree, rel)
    if not cmd:
        return {**res, 'why': 'no runner command for the test path'}
    nrm = lambda s: re.sub(r'\s+', ' ', s).strip()
    res.update({'cmd': cmd, 'agent_cmd_same': nrm(agent_cmd) == nrm(cmd)})
    kind = out['kind']
    ok, runs = majority([], lambda x: run_reproduces(x, kind), lambda: one_run(repo_tree, base_tree, cmd, files))
    sig = sig8_common([x for x in runs if run_reproduces(x, kind)]) if ok else []
    why = None
    if not ok:
        rep = [x for x in runs if x['repo'] == 'assertion']
        why = ('no assertion failure on /repo' if not rep else 'base did not pass' if kind == 'regression'
               else 'pre_existing: /base fails with the same assertion' if any(x.get('same_failure_on_base') for x in rep)
               else 'no failure signature')
    return {**res, 'reproduced': ok, 'why': why, 'signature': sig, 'n_runs': len(runs), 'runs': runs}


def sig8_common(runs):
    common = set.intersection(*[set(x['repo_sig']) for x in runs]) if runs else set()
    return sorted(common, key=lambda x: (bool(re.match(r'^[-+] ', x)), x))


# ---------------- verifier call with input hash (D9) and clean keep dir (D10) ----------------
def input_sha(it):
    return hashlib.sha256('\x00'.join([PF.VERIFIER_SYS, PF.verifier_prompt(it), SB.MODEL_PIN, str(VERIFIER_USD),
                                        str(VERIFIER_TURNS)]).encode()).hexdigest()[:16]


def call_verifier(pr, d, it, pub, go):
    role = f"verifier-{it['id']}"
    ish = input_sha(it)
    cache, inp = f'{d}/agents/{role}.json', f'{d}/agents/{role}.input.json'
    if os.path.exists(cache):
        old = (R.jload(inp) or {}).get('input_sha')
        if old != ish:
            raise SystemExit(f"{pr}/{it['id']}: cached verifier output has input_sha {old}, current {ish} (item, prompt or limits changed)")
    else:
        if not go:
            raise SystemExit(f"{pr}/{it['id']}: no cached verifier output; a model call needs --go (paid, needs approval)")
        shutil.rmtree(f'{d}/keep/{role}', ignore_errors=True)
        os.makedirs(f'{d}/agents', exist_ok=True)
        R.jdump({'input_sha': ish, 'item': it, 'model': SB.MODEL_PIN, 'budget': VERIFIER_USD, 'turns': VERIFIER_TURNS}, inp)
    r = R.agent(pr, d, role, PF.VERIFIER_SYS, PF.verifier_prompt(it), pub, budget=VERIFIER_USD, max_turns=VERIFIER_TURNS)
    return role, ish, r, len(glob.glob(f'{d}/agents/{role}.json.failed*'))


_tracked = {}


def tracked_files(pr):
    """D6: the files tracked at the parent and at the merge commit (oracle quotes must come from n8n's own files)."""
    if pr not in _tracked:
        sha = SPL['sha'][pr]
        _tracked[pr] = {'base': set(R.git('ls-tree', '-r', '--name-only', sha + '^1').splitlines()),
                        'repo': set(R.git('ls-tree', '-r', '--name-only', sha).splitlines())}
    return _tracked[pr]


# ---------------- one item ----------------
def verify(it, go=False, tip=False):
    pr, iid = it['pr'], it['id']
    if not allowed(pr):
        raise SystemExit(f'{pr}: FA output on SMOKE/ITER/GATE PRs is not allowed in this phase (FA-METHOD section 10)')
    assert os.path.exists(f'{SB.MX}{pr}/repo/.prep-ok') and os.path.exists(f'{SB.MX}{pr}/base/.prep-ok'), f'{pr}: trees not prepared (prep.sh)'
    d = f'{FA_OUT}{pr}'
    os.makedirs(d, exist_ok=True)
    pub = pub_dir(pr)
    role, ish, r, retries = call_verifier(pr, d, it, pub, go)
    if r.get('infra_fail'):   # VALREC-DECISION F5: an infra or quota stop is never recorded as "not reproduced"
        print(f"INFRA {pr} {iid}{' (QUOTA)' if r.get('quota') else ''}", flush=True)
        return None
    out = norm_output(R.parse_out(d, r, 'result'))
    all_files = written_tests(f'{d}/keep/{role}')
    rep = replay_merge(pr, out, all_files) if out['test_file'] else {'reproduced': False, 'why': 'no test file', 'runs': []}
    orc = FO.check(out['oracle_quote'], out['oracle_location'], f'{SB.MX}{pr}/repo', f'{SB.MX}{pr}/base',
                   open(f'{pub}/pr.md').read(), open(f'{pub}/diff.patch').read(), all_files, tracked=tracked_files(pr))
    res = {'item': it, 'role': role, 'input_sha': ish, 'verifier': out, 'usage': r.get('usage'), 'audit': r.get('audit'),
           'is_error': r.get('is_error'), 'capped': r.get('capped'), 'infra_retries': retries, 'test_files': sorted(all_files),
           'replay_files': rep.get('replay_files', []), 'replay_merge': rep, 'oracle': orc,
           # FA-METHOD section 2, REAL conditions (a)-(d) by code; (e) human check and (f) calibration are added later
           'criteria': {'a_reproduced': rep['reproduced'], 'b_oracle_ok': orc['ok'],
                        'c_entry_point': out['entry_point']['type'] in ('rest', 'node_execution', 'cli_command', 'ui_component') and bool(out['data_path']),
                        'd_tier_t1_t2': out['config_tier'] in ('T1', 'T2')},
           'prompt_sha': hashlib.sha256(open(PF.__file__, 'rb').read()).hexdigest()[:12],
           'code_sha': hashlib.sha256(open(os.path.abspath(__file__), 'rb').read()).hexdigest()[:12]}
    if tip and rep['reproduced']:
        import fa_tip
        files = {k: all_files[k] for k in rep['replay_files']}
        res['tip'] = fa_tip.tip_replay(files, rep['test_rel'], rep['cmd'], rep['kind'], rep['signature'], merge_tree=f'{SB.MX}{pr}/repo')
    R.jdump(res, f'{d}/verify-{iid}.json')
    print(f"{pr} {iid}: verifier={out['result']} replay={rep['reproduced']} ({rep.get('why')}) oracle={orc['ok']} ({orc.get('why')})"
          + (f" tip={res['tip']['status']}" if 'tip' in res else ''), flush=True)
    return res


# ---------------- dry-run item selection (FA-CORE-DECISION section 3) ----------------
def _int(x):
    try:
        return int(str(x).split('-')[0])
    except (TypeError, ValueError):
        return None


def _dry_filter(pr, file, rt_alerts, changed):
    """Filters 2-4 and 6 of FA-CORE-DECISION section 3.1 for one alert file. Returns a reason string or None (pass)."""
    repo, base = f'{SB.MX}{pr}/repo', f'{SB.MX}{pr}/base'
    if not (os.path.exists(f'{repo}/.prep-ok') and os.path.exists(f'{base}/.prep-ok')):
        return 'trees not prepared'
    if not file or file not in changed or R.TESTFILE.search(file) or R.NOREVIEW.search(file):
        return 'file not a changed non-test file'
    pd = R.pkg_of(repo, file)
    if not pd or not R.cmd_for(R.runner_of(repo, pd), 'src/__fa_probe__.test.ts'):
        return 'no unit runner'
    return None


def pick_dry(seed='20261011', out_dir=None, cands_fn=None, changed_fn=None):
    """FA-CORE-DECISION section 3.1: v1b alerts on prepared refuter-test POOL_C PRs; 2 items + 1 reserve; fallback: refuter-test
    "fa" items. cands_fn(pr) -> v1b candidates (default run.v1b_candidates); changed_fn(pr) -> changed files (default run.hunks)."""
    out_dir = out_dir or FA_OUT
    cands_fn = cands_fn or R.v1b_candidates
    changed_fn = changed_fn or (lambda p: set(R.hunks(SPL['sha'][p])[1]))
    T = json.load(open(HERE + 'refuter-test.json'))
    excl = SMOKE_ITER | GATE | GATE_B2
    prs = sorted(p for p in T['prs'] if p in POOL_C and p not in excl)                  # filter 1
    rt = {}
    for x in T['items']:
        rt.setdefault(x['pr'], []).append(x['alert'])
    order = lambda key: hashlib.sha256(f'{seed}|{key}'.encode()).hexdigest()
    pool, skipped = [], {}

    def add(pr, src, file, line, claim, trigger, wrong, key):
        it = {'id': f'dry-{key}', 'pr': pr, 'file': file, 'line_range': str(line), 'claim': claim or '', 'trigger': trigger or '',
              'wrong_outcome': wrong or '', 'expected_outcome': '(not given)', 'source': src, 'key': key}
        if item_chars(it) > ITEM_MAX_CHARS:                                            # filter 5
            skipped['too long'] = skipped.get('too long', 0) + 1
            return
        pool.append(it)

    for pr in prs:
        changed = changed_fn(pr)
        for c in cands_fn(pr) or []:
            file, line = c.get('file'), c.get('line')
            why = _dry_filter(pr, file, rt, changed)
            if not why:                                                                # filter 6: same-defect guard
                ln = _int(line)
                for a in rt.get(pr, []):
                    if a.get('file') == file and (ln is None or _int(a.get('line')) is None or abs(_int(a.get('line')) - ln) <= 20):
                        why = 'same file and line as a refuter-test alert'
                        break
            if why:
                skipped[why] = skipped.get(why, 0) + 1
                continue
            key = hashlib.sha1(f"{pr}|{file}|{line}|{c.get('claim')}".encode()).hexdigest()[:10]
            wo = c.get('wrong_outcome')
            add(pr, 'v1b', file, line, c.get('claim'), c.get('trigger'), wo.get('what') if isinstance(wo, dict) else wo, key)

    def draw(items):
        items = sorted(items, key=lambda x: order(x['key']))
        first = {}
        for x in items:
            first.setdefault(x['pr'], x)
        return sorted(first.values(), key=lambda x: order(x['key']))

    chosen = draw(pool)[:3]
    fallback = []
    if len(chosen) < 3:                                                                # fallback: refuter-test "fa" items, filters 1-5
        fb = []
        for x in T['items']:
            if x['kind'] != 'fa' or x['pr'] not in prs or x['pr'] in {c['pr'] for c in chosen}:
                continue
            a = x['alert']
            if _dry_filter(x['pr'], a.get('file'), rt, changed_fn(x['pr'])):
                continue
            n0 = len(pool)
            add(x['pr'], 'refuter-test-fa', a.get('file'), a.get('line'), a.get('problem'), '(see claim)', '(see claim)', x['key'])
            if len(pool) > n0:
                fb.append(pool[-1])
        fallback = draw(fb)[:3 - len(chosen)]
        chosen += fallback
    for i, it in enumerate(chosen):
        if i == 2:
            it['reserve'] = True
    # assert the section 3.1 rules on the result
    assert len({c['pr'] for c in chosen}) == len(chosen), 'one item per PR'
    for c in chosen:
        assert c['pr'] in POOL_C and c['pr'] in T['prs'] and c['pr'] not in excl, c['pr']
        assert _dry_filter(c['pr'], c['file'], rt, changed_fn(c['pr'])) is None, c['id']
        assert item_chars(c) <= ITEM_MAX_CHARS, c['id']
    os.makedirs(out_dir, exist_ok=True)
    old = out_dir + 'dry-items.jsonl'
    if os.path.exists(old) and not os.path.exists(out_dir + 'dry-items-v1-unused.jsonl'):
        os.rename(old, out_dir + 'dry-items-v1-unused.jsonl')   # the first draw is kept, not used (FA-CORE-DECISION section 3.1)
    with open(old, 'w') as f:
        f.write(''.join(json.dumps(c) + '\n' for c in chosen))
    R.jdump({'seed': seed, 'rule': 'FA-CORE-DECISION section 3.1', 'prs': sorted({c['pr'] for c in chosen}),
             'keys': [c['key'] for c in chosen], 'alerts': [f"{c['pr']}:{c['file']}:{c['line_range']}" for c in chosen],
             'fallback_keys': [c['key'] for c in fallback], 'pool_size': len(pool), 'skipped': skipped},
            out_dir + 'dry-exclusions.json')
    print('wrote', old + ':', ', '.join(f"{c['pr']}/{c['id']}{' (reserve)' if c.get('reserve') else ''} [{c['source']}]" for c in chosen))
    return chosen


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, dflt=None: a[a.index(k) + 1] if k in a else dflt
    cmd = a[0]
    if cmd == 'pick-dry':
        pick_dry(opt('--seed', '20261011'))
    elif cmd == 'render':
        its = load_items(a[1], [opt('--id')] if opt('--id') else None)
        print('=== SYSTEM (appended) ===\n' + PF.VERIFIER_SYS + '\n=== PROMPT ===\n' + PF.verifier_prompt(its[0]))
    elif cmd in ('run', 'replay'):
        go = cmd == 'run' and '--go' in a
        if cmd == 'run' and not go:
            raise SystemExit('run makes model calls (paid): add --go only with the coordinator\'s approval')
        its = load_items(a[1], opt('--ids', '').split(',') if opt('--ids') else None)
        for p in sorted({it['pr'] for it in its}):   # D7: build /pr before the threads start
            if not allowed(p):
                raise SystemExit(f'{p}: not allowed in this phase')
            pub_dir(p)
        with ThreadPoolExecutor(int(opt('--parallel', '2'))) as ex:
            list(ex.map(lambda it: verify(it, go=go, tip='--tip' in a), its))
    else:
        raise SystemExit(__doc__)
