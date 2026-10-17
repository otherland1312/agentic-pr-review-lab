"""Step-5 judge and FA wiring (IMPROVE-DECISION section 4; judge_detect.py pattern). New ops script, 2026-10-15. It changes no
frozen file. The JUDGE text, JUDGE_MODEL, JUDGE_EFFORT, show() and fix_text() come from reviewer-eval/evaluate.py (imported
through run.py, not edited). Prompt = the evaluate.judge prompt, byte for byte:
    "## Findings on PR #<pr>\\n" + json.dumps([show(f) for f in findings], indent=1) + "\\n\\n" + fix_text(fix)
One item per (arm, bug PR, counted fix). Only the fixes that v3 attributes to this PR (step5-set.json) are used.
Levels:
  alert (PRIMARY): top 3 alerts. l1 / l2a: reviewers/mas_exec.ranked(out-step5-<arm>/, pr)[:3];
                   baseline: reviewers/single_agent.ranked(out-step5-baseline/, pr)[:3]. Strict audit rule (void = no alert).
  cand  = "all candidates (pre-refuter)" (second line, never decides; not the "all alert-level" line of the external comparison, not included): l1 / l2a: every candidate cluster with a generator member (mas_exec_cand.candidates);
                   baseline: every finding of the agent (max 5), no severity filter.
Null control (--null, evaluate.null_judge semantics): each FLAGGED bug PR against one fix of a DIFFERENT set bug PR with no
shared fix, same package when possible; one seed for all arms (same pair per PR in every arm).
Judge job name includes a hash of the todo items (F6: a re-run PR never gets an old answer by item id).
Cache: by prompt hash (sha256[:16], = evaluate.sha): step5-judge/cache.json plus evaluate.judge_cache() (main judge only).
A cached decision is never asked again. Cost: listUsd of the new calls -> output file and step5-judge/cost.json.
Nothing prints findings, fix text or judge reasons; stdout has counts only. Paid commands need F3 frozen and no ANTHROPIC_*.
    python3 judge_step5.py plan [--level alert|cand] [--null]        -> $0: done PRs, items, cached, todo per arm
    python3 judge_step5.py run  [--level alert|cand] [--null] --go   -> PAID (judge calls, about $0.1 each)
    python3 judge_step5.py fa-items                                 -> $0: step5-fa/items.jsonl + map.json (clean PRs)
    python3 judge_step5.py fa-run --go                              -> PAID: frozen FA verifier (fa_verify.py), cap $40
FA scope (DD 3.3 / G-FA-d rule, unchanged): each top-3 l2a alert on a clean PR that no l1 top-3 alert shares (same file,
|line difference| <= 10; code proxy). F8: a clean PR that already counts as unreproduced (shared alert) gets no item; one
item per PR first; a PR stops at its first non-reproduced item. Neutral item text by fa_items.neutral_item. An item starts
only if FA spend + $6 <= $40;
an item not run counts as not reproduced (against l2a). l1 and baseline clean alerts are not verified (strict count only)."""
import hashlib, json, os, random, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
ROOT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/v3/'
REV = ROOT + 'reviewer-eval/'
if REV not in sys.path:
    sys.path.insert(0, REV)
ARMS, LEVELS = ('l1', 'l2a', 'baseline'), ('alert', 'cand')   # F13: 'cand' = all candidates (pre-refuter)
TOP, NULL_SEED, LINE_NEAR = 3, 'step5-1-null', 10   # F13: one seed for all arms (evaluate.null_judge form)
JD, FA_DIR = HERE + 'step5-judge/', HERE + 'step5-fa/'
FA_CAP = 40.0   # F8 (coordinator 2026-10-15)
SET_F = HERE + 'step5-set.json'
out_of = lambda arm: HERE + f'out-step5-{arm}/'
_R = None


def no_api_env():
    bad = sorted(k for k in os.environ if k.startswith('ANTHROPIC_'))
    if bad:
        raise SystemExit(f'subscription only: unset {bad}')


def R_():
    global _R
    if _R is None:
        v = os.environ.setdefault('MX_VARIANT', 'l1')
        assert v == 'l1', 'judge_step5.py needs MX_VARIANT=l1 (or unset)'
        cwd = os.getcwd()
        sys.path.insert(0, HERE)
        import run as R
        os.chdir(cwd)
        _R = R
    return _R


def E_():
    return R_().E


def jload(p, default=None):
    assert 'preexisting' not in os.path.basename(p), f'never read the pre-existing channel: {p}'
    try:
        return json.load(open(p)) if os.path.exists(p) else default
    except json.JSONDecodeError:
        return default


def jdump(o, p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(o, open(p + '.tmp', 'w'), indent=1)
    os.replace(p + '.tmp', p)


def sha16(s):
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def the_set(root=HERE):
    s = jload(root + 'step5-set.json')
    assert s, 'step5-set.json missing'
    return s


def marker_newer(d, name):
    """F1: a FAILED / INFRA marker counts only if it is newer than summary.json."""
    m, s = f'{d}/{name}', f'{d}/summary.json'
    return os.path.exists(m) and (not os.path.exists(s) or os.path.getmtime(m) > os.path.getmtime(s))


def is_done(d):
    return os.path.exists(f'{d}/summary.json') and not marker_newer(d, 'FAILED') and not marker_newer(d, 'INFRA')


def show(f):
    return {k: f.get(k) for k in ('file', 'line', 'problem', 'severity', 'confidence') if f.get(k) is not None}   # = evaluate.show


# ---------------- findings per arm ----------------
def baseline_all(out, pr):
    """All findings of the single agent (no severity filter); strict audit rule as single_agent.ranked."""
    d = out + pr
    if not is_done(d):
        return None
    if (jload(f'{d}/summary.json') or {}).get('audit'):
        return []
    res = []
    for i, f in enumerate(jload(f'{d}/findings.json', []) or []):
        if isinstance(f, dict):
            text = ' '.join(str(f.get(k) or '') for k in ('assumption', 'trigger', 'wrong_outcome')).strip()
            res.append({'file': f.get('file'), 'line': f.get('line'), 'severity': 'major', 'confidence': 'medium', 'cand': f'single-{i}',
                        'problem': text[:1000]})
    return res


def findings(arm, pr, level, root=HERE):
    """(shown, cids) or (None, None) if the PR is not done in this arm."""
    out = root + f'out-step5-{arm}/'
    d = out + pr
    if not is_done(d):
        return None, None
    if arm == 'baseline':
        from reviewers import single_agent as SAR
        al = (SAR.ranked(out, pr) or [])[:TOP] if level == 'alert' else baseline_all(out, pr)
    elif level == 'alert':
        from reviewers import mas_exec as MS
        al = (MS.ranked(out, pr) or [])[:TOP]
    else:
        from reviewers import mas_exec_cand as MC
        al = MC.candidates(out, pr) or []
        return al, [None] * len(al)
    return al, [a.get('cand') for a in al]


# ---------------- judge items ----------------
def fix_text(fx):
    return E_().fix_text(fx)


def judge_prompt(pr, shown, fx, ft=None):
    return f"## Findings on PR #{pr}\n{json.dumps([show(f) for f in shown], indent=1)}\n\n" + (ft or fix_text)(fx)


def null_pairs(s, arm=None, level=None):
    """{pr: (other_pr, fix)} with evaluate.null_judge semantics: a DIFFERENT set bug PR with no shared fix, same package when
    possible (evaluate.package_of), then one of its fixes. One seed for all arms and levels (F13); the choice per PR is the same
    in every arm, so the null rate compares arms on equal pairs. Only flagged PRs are judged (build_items)."""
    bugs = s['bugs']
    E = E_()
    pk = {pr: E.package_of(pr) for pr in bugs}
    out = {}
    for pr in sorted(bugs, key=int):
        rnd = random.Random(f'{NULL_SEED}|{pr}')
        nos = lambda o: o != pr and not set(bugs[o]['fixes']) & set(bugs[pr]['fixes'])
        others = [o for o in sorted(bugs, key=int) if nos(o) and pk[o] == pk[pr]] or [o for o in sorted(bugs, key=int) if nos(o)]
        o = rnd.choice(others)
        out[pr] = (o, rnd.choice(sorted(bugs[o]['fixes'])))
    return out


def build_items(arm, level, null=False, root=HERE, ft=None, null_pairs_fn=None):
    s = the_set(root)
    per, items = {}, []
    np_ = (null_pairs_fn or null_pairs)(s) if null else {}
    for pr in s['order']:
        if pr not in s['bugs']:
            continue
        shown, cids = findings(arm, pr, level, root)
        if shown is None:
            continue
        fixes = [np_[pr][1]] if null else s['bugs'][pr]['fixes']
        rec = {'n_shown': len(shown), 'cids': cids, 'fixes': {}}
        if null:
            rec['null_from'] = np_[pr][0]
            if not shown:   # evaluate.null_judge: flagged PRs only
                continue
        if not shown:
            rec['fixes'] = {fx: {'match': 'no', 'grade': 0, 'judged': False} for fx in fixes}
            per[pr] = rec
            continue
        for fx in fixes:
            p = judge_prompt(pr, shown, fx, ft)
            rec['fixes'][fx] = {'prompt_sha': sha16(p), 'judged': True}
            items.append({'id': f'{pr}<-{fx}', 'pr': pr, 'fix': fx, 'prompt': p})
        per[pr] = rec
    return per, items


def parse(out):
    m = re.search(r'"match"\s*:\s*"(\w+)"', out or '')
    i = re.search(r'"finding_index"\s*:\s*(-?\d+|null)', out or '')
    match = m.group(1) if m else None
    return {'match': match, 'grade': {'yes': 2, 'partial': 1}.get(match, 0),
            'finding_index': int(i.group(1)) if i and i.group(1) != 'null' else None, 'parsed': bool(m)}


def default_call(job, todo):
    E = E_()
    got = E.run_job(job, todo, E.JUDGE_MODEL, E.JUDGE_EFFORT)
    rows = E.load(job)
    return got, sum(((rows.get(i['id']) or {}).get('usage') or {}).get('listUsd', 0) or 0 for i in todo)


def f3_frozen():
    return (jload(HERE + 'review/STEP5-HASHES.json') or {}).get('status') == 'frozen'


def run_level(arm, level, go, null=False, root=HERE, call=None, system=None, ft=None, global_cache=None, null_pairs_fn=None):
    jd = root + 'step5-judge/'
    cache = jload(jd + 'cache.json', {}) or {}
    ckey = 'null' if null else 'main'
    cache.setdefault(ckey, {})
    if go and global_cache is None and not null and call is None:
        global_cache = E_().judge_cache()   # earlier frozen-judge answers by prompt hash (main judge only)
    global_cache = global_cache or {}
    system = system or E_().JUDGE
    per, items = build_items(arm, level, null, root, ft, null_pairs_fn)
    dec = {}
    for it in items:
        k = sha16(it['prompt'])
        if k in cache[ckey]:
            dec[it['id']] = (cache[ckey][k], True)
        elif not null and k in global_cache:
            dec[it['id']] = (global_cache[k], True)
    todo = [{'id': it['id'], 'system': system, 'prompt': it['prompt']} for it in items if it['id'] not in dec]
    print(json.dumps({'arm': arm, 'level': level, 'null': null, 'done_bug_prs': len(per), 'items': len(items),
                      'cached': len(items) - len(todo), 'todo': len(todo)}), flush=True)
    if not go:
        return None
    usd = 0.0
    if todo:
        tag = sha16('\n'.join(sorted(t_['id'] + '\0' + t_['prompt'] for t_ in todo)))[:10]   # F6: no stale answer by item id
        job = f"ev-mxstep5-{arm}-{level}-{tag}-{'null' if null else 'judge'}"
        got, usd = (call or default_call)(job, todo)
        missing = [t['id'] for t in todo if t['id'] not in got]
        if missing:
            raise SystemExit(f'{len(missing)} judge items without an answer; run again (only these are retried)')
        for t in todo:
            dec[t['id']] = (got[t['id']], False)
            cache[ckey][sha16(t['prompt'])] = got[t['id']]
        jdump(cache, jd + 'cache.json')
    for it in items:
        o, cached = dec[it['id']]
        per[it['pr']]['fixes'][it['fix']].update({**parse(o), 'cached': cached, 'output': o})
    for pr, rec in per.items():
        rec['grade'] = max((v.get('grade', 0) for v in rec['fixes'].values()), default=0)
    res = {'arm': arm, 'level': level, 'null': null, 'judge_model': getattr(E_(), 'JUDGE_MODEL', None) if call is None else 'test',
           'judge_sha': hashlib.sha256(system.encode()).hexdigest()[:12], 'per': per, 'usd_new': round(usd, 4), 'n_new_calls': len(todo),
           'n_cached': len(items) - len(todo), 'date': time.strftime('%F %T'),
           'code_sha': hashlib.sha256(open(os.path.abspath(__file__), 'rb').read()).hexdigest()[:12]}
    jdump(res, jd + f"{arm}-{level}{'-null' if null else ''}.json")
    cost = jload(jd + 'cost.json', {'calls': []})
    cost['calls'].append({'arm': arm, 'level': level, 'null': null, 'usd': round(usd, 4), 'n': len(todo), 'date': res['date']})
    cost['total_usd'] = round(sum(c['usd'] for c in cost['calls']), 4)
    jdump(cost, jd + 'cost.json')
    print(json.dumps({'arm': arm, 'level': level, 'null': null, 'yes_prs': sum(v['grade'] == 2 for v in per.values()),
                      'partial_prs': sum(v['grade'] == 1 for v in per.values()), 'usd_new': res['usd_new']}), flush=True)
    return res


# ---------------- FA on clean PRs ----------------
def norm_file(f):
    return re.sub(r'^/?(repo|base)/', '', str(f or '').strip())


def near(a, b):
    if norm_file(a.get('file')) != norm_file(b.get('file')):
        return False
    try:
        return abs(int(a.get('line')) - int(b.get('line'))) <= LINE_NEAR
    except (TypeError, ValueError):
        return True   # same file, no line: shared (against more FA items)


def l2a_only_alerts(pr, root=HERE):
    a1, _ = findings('l1', pr, 'alert', root)
    a2, _ = findings('l2a', pr, 'alert', root)
    if a1 is None or a2 is None:
        return None
    return [(k, a) for k, a in enumerate(a2) if not any(near(a, b) for b in a1)]


def fa_patch():
    R = R_()
    s = the_set()
    for c in s['clean']:
        assert R.SPL['sha'].get(c['pr'], c['sha']) == c['sha']
        R.SPL['sha'][c['pr']] = c['sha']
        R.DEV.add(c['pr'])       # F2: fa_verify.load_items asserts pr in R.DEV
        R.ALLOWED.add(c['pr'])
    return s


def fa_items():
    """F8: skip clean PRs that already count as unreproduced (an l2a top-3 alert shared with l1); one item per PR first
    (round robin by alert rank); fa_run stops a PR at its first non-reproduced item."""
    import fa_items as FI
    s = fa_patch()
    per_pr, mp, skipped = [], {}, 0
    for c in s['clean']:
        pr = c['pr']
        a1, _ = findings('l1', pr, 'alert')
        a2, _ = findings('l2a', pr, 'alert')
        if a1 is None or a2 is None:
            print(f'{pr}: not done in l1 and l2a; no items')
            continue
        if any(any(near(a, b) for b in a1) for a in a2):
            skipped += 1   # already unreproduced by the DD rule: no verifier money
            continue
        rows = []
        for k, a in enumerate(a2):
            it = FI.neutral_item('s5', pr, a)
            assert it['id'] not in mp
            rows.append(it)
            mp[it['id']] = {'pr': pr, 'arm': 'l2a', 'cand': a['cand'], 'rank': k}
        per_pr.append(rows)
    order = [r[k] for k in range(TOP) for r in per_pr if k < len(r)]
    os.makedirs(FA_DIR, exist_ok=True)
    open(FA_DIR + 'items.jsonl', 'w').write(''.join(json.dumps(r) + '\n' for r in order))
    jdump(mp, FA_DIR + 'map.json')
    print(json.dumps({'items': len(order), 'clean_prs_with_items': len(per_pr), 'clean_prs_already_unreproduced': skipped}))


def verified_bad(pr, its):
    """True if a verified item of this PR did not reproduce (the PR already counts as unreproduced)."""
    for it in its:
        v = jload(f"{FA_DIR}out/{pr}/verify-{it['id']}.json")
        if v and ((v.get('replay_merge') or {}).get('reproduced')) is not True:
            return True
    return False


def fa_spent():
    o, tot = FA_DIR + 'out/', 0.0
    for p in os.listdir(o) if os.path.isdir(o) else []:
        a = f'{o}{p}/agents'
        for f in os.listdir(a) if os.path.isdir(a) else []:
            if (f.endswith('.json') and not f.endswith('.input.json')) or '.failed' in f:
                tot += ((jload(f'{a}/{f}') or {}).get('usage') or {}).get('usd') or 0
    return round(tot, 2)


def fa_run():
    no_api_env()
    assert f3_frozen(), 'F3 not frozen'
    assert os.environ.get('FA_OUT_DIR') in (None, FA_DIR + 'out'), 'judge_step5.py sets FA_OUT_DIR itself'
    os.environ['FA_OUT_DIR'] = FA_DIR + 'out'
    fa_patch()
    import fa_verify as FV
    its = FV.load_items(FA_DIR + 'items.jsonl')
    for p in sorted({it['pr'] for it in its}):
        if not FV.allowed(p):
            raise SystemExit(f'{p}: not allowed in this phase')
    todo = [it for it in its if not os.path.exists(f"{FA_DIR}out/{it['pr']}/verify-{it['id']}.json")]
    n = 0
    for k, it in enumerate(todo):   # sequential: the cap check sees every finished call
        if verified_bad(it['pr'], [x for x in its if x['pr'] == it['pr']]):
            continue   # F8: stop a PR at its first non-reproduced item
        sp = fa_spent()
        if sp + FV.VERIFIER_USD > FA_CAP:
            print(f'cap: FA spend ${sp} + ${FV.VERIFIER_USD} > ${FA_CAP}; {len(todo) - k} items not run (they count as not reproduced)')
            break
        FV.verify(it, go=True)
        n += 1
    print(json.dumps({'run': n, 'fa_usd': fa_spent()}))


if __name__ == '__main__':
    a = sys.argv[1:]
    cmd = a[0] if a else ''
    lv = a[a.index('--level') + 1] if '--level' in a else 'alert'
    assert lv in LEVELS
    if cmd in ('plan', 'run'):
        no_api_env()
        go = cmd == 'run' and '--go' in a
        if cmd == 'run' and not go:
            raise SystemExit('run makes judge calls (paid): add --go only with approval')
        if go and not f3_frozen():
            raise SystemExit('F3 not frozen (review/STEP5-HASHES.json)')
        for arm in ARMS:
            run_level(arm, lv, go, null='--null' in a)
    elif cmd == 'fa-items':
        fa_items()
    elif cmd == 'fa-run':
        if '--go' not in a:
            raise SystemExit('fa-run makes verifier calls (paid): add --go only with approval')
        fa_run()
    else:
        print(__doc__)
