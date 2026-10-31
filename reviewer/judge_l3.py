"""l3 measurement wrapper (review/L3-SPEC.md "Draft 2", Measure). New file 2026-10-18. It changes no frozen file.
- Bugs found: the frozen judge (judge_step5.run_level: same JUDGE prompt, JUDGE_MODEL, effort, prompt-hash cache) on the
  shown l3 alerts of each bug PR (out-l3-<tag>/<pr>/alerts.json; all shown alerts, no top-N). Level name 'l3<tag>'.
  The judge sees show() of each alert: file, line, problem; severity and confidence are fixed ('major', 'medium') as in
  l3_prove.py, so they carry no l3 signal.
- Verified false alarms per clean PR: the frozen verifier (fa_verify.verify, unchanged prompt and model, Opus) on ALL shown
  alerts of each clean PR (test-backed too). Item text = fa_items.neutral_item (unchanged), as fa_clean_all.py does.
  An alert that is not REPRODUCED, or not run (cap), counts as a false alarm.
- Cost per PR: l3 agent spend from summary.json (judge and verifier spend are reported apart).
- l1 comparison (sanity check only; same PRs): judge level 'aud' (l1 alerts after the l3_audit per-agent fix,
  step5-judge/l1-aud.json); FA = the same l1 alerts matched to step5-fa-all/result.json (frozen verifier) and to
  l3-prove/fa35010 (the new l1 alerts of 35010); cost = out-step5-l1/<pr>/summary.json usd.
Subscription only (refuses ANTHROPIC_*). Paid commands need --go and the F3 freeze (review/STEP5-HASHES.json).
    python3 judge_l3.py plan   --tag T (--set S | --prs a,b)          -> $0: judge items (cached / todo), FA items
    python3 judge_l3.py judge  --tag T (--set S | --prs a,b) --go     -> PAID judge calls (cap $5)
    python3 judge_l3.py fa     --tag T (--set S | --prs a,b) --go     -> PAID frozen verifier calls (cap $40)
    python3 judge_l3.py report --tag T (--set S | --prs a,b)          -> $0: 3 numbers per arm -> l3-judge/<tag>/report.json
    python3 judge_l3.py null   --tag T (--set S | --prs a,b) --go     -> PAID frozen judge null control (wrong fix per PR)"""
import json, os, re, statistics, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
if any(k.startswith('ANTHROPIC_') for k in os.environ):
    raise SystemExit('judge_l3.py: subscription only; unset ANTHROPIC_*')
_a = sys.argv[1:]
TAG = _a[_a.index('--tag') + 1] if '--tag' in _a else 'smoke'
assert re.fullmatch(r'[a-z0-9]+', TAG)
JDIR = HERE + f'l3-judge/{TAG}/'
os.environ['FA_OUT_DIR'] = JDIR + 'fa/out'   # read by fa_verify at import time (absolute path is used as is)
sys.path.insert(0, HERE)
import judge_step5 as J   # noqa: E402
import fa_items as FI     # noqa: E402
import l3_audit as A      # noqa: E402

LEVEL, ARM = 'l3' + TAG, 'l3'
JUDGE_CAP, FA_CAP, FA_PER_ITEM = 5.0, 40.0, 6.0
LEDGER = HERE + 'l3-judge/spend.json'
OUT = HERE + f'out-l3-{TAG}/'
PRS = []


def l3_done(pr):
    d = OUT + pr
    return os.path.exists(f'{d}/summary.json') and os.path.exists(f'{d}/alerts.json') and not os.path.exists(f'{d}/FAILED')


def l3_alerts(pr):
    al = J.jload(f'{OUT}{pr}/alerts.json', []) or []
    return [{'file': a['file'], 'line': a['line'], 'problem': a['problem'], 'severity': 'major', 'confidence': 'medium',
             'cand': a.get('iid'), 'evidence': a.get('evidence')} for a in al]


_orig = J.findings


def findings(arm, pr, level, root=J.HERE):
    if level != LEVEL:
        return _orig(arm, pr, level, root)
    if pr not in PRS or not l3_done(pr):
        return None, None
    al = l3_alerts(pr)
    return al, [a['cand'] for a in al]


J.findings = findings


def guard(next_usd):
    """L3-CODE-REV M4: paid judge / verifier calls also respect the B2-B5 total cap ($300, l3_run.total_spent: l3 agents +
    this ledger) and the quota guards (W stop 0.78, H pause 0.55; l3_run.quota_mid, $0). Returns None or the stop reason."""
    import l3_run as L3   # lazy: FA_OUT_DIR is set above, before fa_verify is imported
    tot = L3.total_spent()
    if tot + next_usd > L3.TOTAL_CAP:
        return f'total cap: spent ${tot} + ${next_usd} > ${L3.TOTAL_CAP}'
    if not L3.quota_mid():
        return 'quota stop (W >= 0.78)'
    return None


def ledger_add(key, usd):
    led = J.jload(LEDGER, {}) or {}
    led[key] = round(led.get(key, 0) + (usd or 0), 4)
    J.jdump(led, LEDGER)


# ---------------- judge ----------------
def judge_todo():
    per, items = J.build_items(ARM, LEVEL)
    cache = (J.jload(J.JD + 'cache.json', {}) or {}).get('main', {})
    return per, items, [it for it in items if J.sha16(it['prompt']) not in cache]


def judge(go):
    J.no_api_env()
    per, items, todo = judge_todo()
    print(json.dumps({'bug_prs_done': len(per), 'items': len(items), 'todo_max': len(todo), 'est_usd': round(len(todo) * 0.10, 2)}))
    if not go:
        return J.run_level(ARM, LEVEL, False)
    assert J.f3_frozen(), 'F3 not frozen'
    if len(todo) * 0.10 > JUDGE_CAP:
        raise SystemExit(f'{len(todo)} judge calls x $0.10 > cap ${JUDGE_CAP}')
    stop = guard(len(todo) * 0.10)
    if stop:
        raise SystemExit(stop)
    r = J.run_level(ARM, LEVEL, True)
    ledger_add(f'judge-{TAG}', r['usd_new'] if r else 0)
    return r


# ---------------- frozen verifier on clean-PR shown alerts ----------------
def fa_items():
    s = J.fa_patch()
    clean = [c['pr'] for c in s['clean']]
    rows, items = [], {}
    for pr in PRS:
        if pr not in clean or not l3_done(pr):
            continue
        for k, a in enumerate(l3_alerts(pr)):
            it = FI.neutral_item('l3' + TAG[:8], pr, a)
            items.setdefault(it['id'], it)
            rows.append({'pr': pr, 'rank': k, 'item': it['id'], 'iid': a['cand'], 'evidence': a.get('evidence')})
    return rows, list(items.values())


def fa_spent():
    o, tot = JDIR + 'fa/out/', 0.0
    for p in os.listdir(o) if os.path.isdir(o) else []:
        a = f'{o}{p}/agents'
        for f in os.listdir(a) if os.path.isdir(a) else []:
            if (f.endswith('.json') and not f.endswith('.input.json')) or '.failed' in f:
                tot += ((J.jload(f'{a}/{f}') or {}).get('usage') or {}).get('usd') or 0
    return round(tot, 2)


def vfile(it):
    return f"{JDIR}fa/out/{it['pr']}/verify-{it['id']}.json"


def fa(go):
    J.no_api_env()
    rows, its = fa_items()
    os.makedirs(JDIR + 'fa', exist_ok=True)
    open(JDIR + 'fa/items.jsonl', 'w').write(''.join(json.dumps(i) + '\n' for i in its))
    J.jdump(rows, JDIR + 'fa/map.json')
    import fa_verify as FV
    assert FV.FA_OUT == JDIR + 'fa/out/', FV.FA_OUT
    if its:
        FV.load_items(JDIR + 'fa/items.jsonl')   # same checks as fa_clean_all (ids, dev PR, <= 600 characters)
    todo = [it for it in its if not os.path.exists(vfile(it))]
    print(json.dumps({'clean_alerts': len(rows), 'items': len(its), 'todo': len(todo), 'spent': fa_spent(),
                      'allowed': all(FV.allowed(i['pr']) for i in its)}))
    if not go:
        return
    assert J.f3_frozen(), 'F3 not frozen'
    for it in todo:   # sequential: the cap check sees every finished call
        sp = fa_spent()
        if sp + FA_PER_ITEM > FA_CAP:
            print(f'cap: FA spend ${sp} + ${FA_PER_ITEM} > ${FA_CAP}; remaining items not run (they count as false alarms)')
            break
        stop = guard(FA_PER_ITEM)
        if stop:
            print(f'{stop}; remaining items not run (they count as false alarms; report shows not_run)')
            break
        before = fa_spent()
        FV.verify(it, go=True)
        ledger_add(f'fa-{TAG}', fa_spent() - before)


# ---------------- report ----------------
def fa_result(it_id, pr, root):
    v = J.jload(f'{root}{pr}/verify-{it_id}.json')
    if v is None:
        return 'not run'
    return 'REPRODUCED' if (v.get('replay_merge') or {}).get('reproduced') is True else 'NOT REPRODUCED'


def l1_numbers(bugs, clean):
    jr = J.jload(J.JD + 'l1-aud.json') or {}
    per = jr.get('per') or {}
    found = [p for p in bugs if (per.get(p) or {}).get('grade') == 2]
    partial = [p for p in bugs if (per.get(p) or {}).get('grade') == 1]
    fa_all = J.jload(HERE + 'step5-fa-all/result.json', {}) or {}
    rows = [r for r in fa_all.get('alerts') or [] if r.get('arm') == 'l1']
    fa_n, unver, n_alerts = 0, 0, 0
    for pr in clean:
        al = A.ranked_l3(J.out_of('l1'), pr, 'l1') or []
        for a in al:
            n_alerts += 1
            hit = [r for r in rows if r['pr'] == pr and r['file'] == J.norm_file(a.get('file')) and str(r['line']) == str(a.get('line'))]
            if hit:
                res = hit[0]['result']
            else:
                it = FI.neutral_item('s5aud', pr, a)
                res = fa_result(it['id'], pr, HERE + 'l3-prove/fa35010/out/')
                unver += res == 'not run'
            fa_n += res != 'REPRODUCED'
    usd = [(J.jload(J.out_of('l1') + p + '/summary.json') or {}).get('usd') for p in bugs + clean]
    usd = [u for u in usd if u is not None]
    return {'bugs_found_yes': len(found), 'bugs_partial': len(partial), 'bug_prs': len(bugs), 'found_prs': found,
            'clean_prs': len(clean), 'clean_alerts': n_alerts, 'verified_false_alarms': fa_n, 'unverified_counted_as_fa': unver,
            'fa_per_clean_pr': round(fa_n / max(1, len(clean)), 2),
            'usd_per_pr_mean': round(statistics.mean(usd), 2) if usd else None, 'usd_per_pr_median': round(statistics.median(usd), 2) if usd else None,
            'note': 'judge level aud (all alerts, per-agent void); one stored run; sanity check only'}


def current_grades():
    """L3-CODE-REV M5: grades for the CURRENT alerts.json of each bug PR. A stored judge file can be older than a re-run
    (--from-stage); so each judge prompt is rebuilt and looked up by its hash (step5-judge cache, else the stored judge
    file with the same prompt hash). A PR with a prompt that has no answer is 'unjudged' (not counted as found)."""
    per_now, _ = J.build_items(ARM, LEVEL)
    cache = (J.jload(J.JD + 'cache.json', {}) or {}).get('main', {})
    stored = (J.jload(J.JD + f'{ARM}-{LEVEL}.json') or {}).get('per') or {}
    out, unjudged = {}, []
    for pr, rec in per_now.items():
        grades, miss = [], False
        for fx, v in rec['fixes'].items():
            if not v.get('judged'):
                grades.append(0)
                continue
            k = v['prompt_sha']
            old = ((stored.get(pr) or {}).get('fixes') or {}).get(fx) or {}
            if k in cache:
                grades.append(J.parse(cache[k])['grade'])
            elif old.get('prompt_sha') == k and 'grade' in old:
                grades.append(old['grade'])
            else:
                miss = True
        out[pr] = {'grade': max(grades, default=0), 'n_shown': rec['n_shown']}
        if miss:
            unjudged.append(pr)
    return out, unjudged


def report():
    s = J.the_set()
    bugs = [p for p in PRS if p in s['bugs']]
    clean = [p for p in PRS if p in {c['pr'] for c in s['clean']}]
    per, unjudged = current_grades()
    done = [p for p in PRS if l3_done(p)]
    found = [p for p in bugs if (per.get(p) or {}).get('grade') == 2 and p not in unjudged]
    partial = [p for p in bugs if (per.get(p) or {}).get('grade') == 1 and p not in unjudged]
    rows, its = fa_items()
    res_rows = []
    for r in rows:
        res = fa_result(r['item'], r['pr'], JDIR + 'fa/out/')
        res_rows.append({**r, 'result': res})
    fa_n = sum(r['result'] != 'REPRODUCED' for r in res_rows)
    summ = {p: J.jload(f'{OUT}{p}/summary.json') or {} for p in done}
    usd = [x.get('usd') or 0 for x in summ.values()]
    shown_clean = sum(x.get('n_shown') or 0 for p, x in summ.items() if p in clean)
    out = {'date': time.strftime('%F %T'), 'tag': TAG, 'prs': PRS, 'done': len(done), 'missing': [p for p in PRS if p not in done],
           'l3': {'bugs_found_yes': len(found), 'bugs_partial': len(partial), 'bug_prs': len(bugs),
                  'bug_prs_judged': len(per) - len(unjudged), 'bug_prs_unjudged': unjudged,
                  'found_prs': found, 'clean_prs': len(clean), 'clean_shown_alerts': len(res_rows),
                  'verified_false_alarms': fa_n, 'not_run_counted_as_fa': sum(r['result'] == 'not run' for r in res_rows),
                  'fa_per_clean_pr': round(fa_n / max(1, len(clean)), 2),
                  'usd_per_pr_mean': round(statistics.mean(usd), 2) if usd else None,
                  'usd_per_pr_median': round(statistics.median(usd), 2) if usd else None, 'usd_per_pr_max': max(usd) if usd else None,
                  'shown_alerts_per_clean_pr': round(shown_clean / max(1, len(clean)), 2),
                  'open_budget_ideas': sum(len(x.get('open_budget') or []) for x in summ.values()),
                  'judge_usd': (J.jload(LEDGER, {}) or {}).get(f'judge-{TAG}'), 'fa_usd': fa_spent()},
           'l1_stored': l1_numbers(bugs, clean), 'fa_rows': res_rows}
    out['flags'] = {'stop_rule_fa_ge_2_in_clean': fa_n >= 2, 'judge_missing_for_current_alerts': bool(unjudged),
                    'sanity_shown_per_clean_gt_1': out['l3']['shown_alerts_per_clean_pr'] > 1.0}
    J.jdump(out, JDIR + 'report.json')
    print(json.dumps({k: v for k, v in out.items() if k != 'fa_rows'}, indent=1))
    return out


if __name__ == '__main__':
    a = _a
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
    cmd = a[0] if a else ''
    if opt('--prs'):
        PRS[:] = [p for p in opt('--prs').split(',') if p]
    elif opt('--set'):
        dr = J.jload(HERE + 'l3-draw.json')
        assert dr, 'no l3-draw.json'
        PRS[:] = list(dr['smoke']) if opt('--set') == 'smoke' else dr[opt('--set')]['bugs'] + dr[opt('--set')]['clean']
    if cmd in ('plan', 'judge', 'fa', 'report') and not PRS:
        raise SystemExit('give --prs or --set')
    if cmd == 'plan':
        judge(False)
        fa(False)
    elif cmd == 'judge':
        if '--go' not in a:
            raise SystemExit('judge is paid: add --go')
        judge(True)
    elif cmd == 'fa':
        if '--go' not in a:
            raise SystemExit('fa is paid: add --go')
        fa(True)
    elif cmd == 'report':
        report()
    elif cmd == 'null':   # judge check only (judge_step5 null control, same seed and pairs as the other arms)
        if '--go' not in a:
            raise SystemExit('null is paid: add --go')
        J.no_api_env()
        assert J.f3_frozen(), 'F3 not frozen'
        r = J.run_level(ARM, LEVEL, True, null=True)
        ledger_add(f'null-{TAG}', r['usd_new'] if r else 0)
        print(json.dumps({k: r.get(k) for k in ('yes_prs', 'partial_prs', 'usd_new')} if r else {}))
    else:
        print(__doc__)
