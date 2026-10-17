"""mas-exec scorer (mas-exec/DECISION.md section 2, S5; R0-DECISION D10). Reuse only: mas-exec/run.py writes
mas-exec/out-<variant>[-<tag>]/<pr>/{unique,verdicts,summary}.json. Score with reviewers/mas_exec_c1.py (NEW) or mas_exec_v0.py
(OLD), so each arm has its own state file; this module itself needs MX_VARIANT=v0|c1 (no default) and optional MX_OUT_TAG.
Alertable = CONFIRMED_BY_EXECUTION or UNREFUTED, and trigger.shown is true. A CONFIRMED verdict whose harness re-run is not ok
(not reproduced, or /base fails with the same assertion) is treated as UNREFUTED (alertable, no bonus, confidence medium).
Score = min(100, refuter fix_likelihood + 15 if confirmed and re-run ok). Alerts = top 3, problem text cut at 1,000 chars.
A PR with a void audit counts as no alert; a PR not yet run raises (never scored as "no alert"). Every summary must carry the
requested variant and one prompt_sha (= MX_PROMPT_SHA if set). 33191 and 32362 are never read from an untagged directory."""
import json, os
ROOT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/v3/mas-exec/'
NOT_EVIDENCE = {'33191', '32362'}
MAX_ALERTS = 3
THRESHOLD = None
BUMP = 15


def num(x):
    try:
        sv = str(x).strip().rstrip('%')
        v = float(sv)
        if v != v or v in (float('inf'), float('-inf')):   # FIXCHECK C3
            return None
        if 0 < v <= 1 and '.' in sv:
            v *= 100
        return max(0.0, min(100.0, v))
    except Exception:
        return None


def reaudit_clear(d):
    """VALIDATION-BUILD 2026-10-11 (ITER-PREREG section 5): true only if mas-exec/reaudit.py wrote <d>/reaudit.json and found no
    VERIFIED hit. A missing file keeps the PR void."""
    try:
        return json.load(open(f'{d}/reaudit.json')).get('void_reaudit') is False
    except Exception:
        return False


def ranked(out, pr, audit_rule='strict'):
    d = out + pr
    if not os.path.exists(f'{d}/summary.json'):
        return None
    summ = json.load(open(f'{d}/summary.json'))
    if summ.get('audit') and not (audit_rule == 'reaudit' and reaudit_clear(d)):   # default 'strict' = DECISION §3 as registered
        return []
    uniq = {f['id']: f for f in json.load(open(f'{d}/unique.json'))}
    res = []
    for v in json.load(open(f'{d}/verdicts.json')):
        verdict = v.get('verdict')
        dget = lambda k: v.get(k) if isinstance(v.get(k), dict) else {}   # FIXCHECK C1
        conf = verdict == 'CONFIRMED_BY_EXECUTION' and dget('rerun').get('ok')
        if verdict not in ('UNREFUTED', 'CONFIRMED_BY_EXECUTION'):
            continue
        if dget('trigger').get('shown') is not True:
            continue
        f = uniq.get(v['cand'], {})
        f = {**f, 'file': v.get('file') or f.get('file'), 'line': v.get('line') or f.get('line')}   # refuter's corrected location
        s = num(v.get('fix_likelihood'))
        s = 0.0 if s is None else s
        s = min(100.0, s + BUMP) if conf else s
        res.append({'file': f.get('file'), 'line': f.get('line'), 'severity': 'major', 'confidence': 'high' if conf else 'medium',
                    'score': s, 'families': len(f.get('families') or []), 'cand': v['cand'],
                    'problem': str(v.get('problem') or f.get('claim') or '')[:1000]})
    res.sort(key=lambda a: (-a['score'], -a['families'], a['cand']))
    return res


def bind(variant, tag='', audit_rule='strict'):
    # VALIDATION-BUILD 2026-10-11: l1 added (reviewers/mas_exec_l1.py) for the ITER validation round; scoring is unchanged
    if variant not in ('v0', 'c1', 'l1'):
        raise SystemExit('mas_exec: variant must be v0, c1 or l1 (use reviewers/mas_exec_c1.py, mas_exec_l1.py or mas_exec_v0.py, or set MX_VARIANT)')
    out = ROOT + f'out-{variant}' + (f'-{tag}' if tag else '') + '/'

    def reuse(run, setname):
        if run != 1:
            raise SystemExit('mas-exec has one run per PR')
        got, shas = {}, {}
        for pr in sorted(os.listdir(out)) if os.path.isdir(out) else []:
            if pr in NOT_EVIDENCE and not tag:
                continue
            sp = f'{out}{pr}/summary.json'
            if not os.path.exists(sp):
                continue
            s = json.load(open(sp))
            if s.get('variant') != variant:
                raise SystemExit(f'mas_exec: {sp} has variant {s.get("variant")}, expected {variant}')
            shas.setdefault(s.get('prompt_sha'), []).append(pr)
            got[pr] = {'main': json.dumps(ranked(out, pr, audit_rule))}
        want = os.environ.get('MX_PROMPT_SHA')
        if len(shas) > 1 or (want and shas and set(shas) != {want}):
            raise SystemExit(f'mas_exec: prompt_sha mismatch in {out}: {shas} (expected {want or "a single sha"})')
        return got

    def build(pr, ctx, prev):
        raise SystemExit(f'mas-exec: no {out}{pr}/summary.json (run MX_VARIANT={variant}'
                         f'{" MX_OUT_TAG=" + tag if tag else ""} python3 run.py {pr} first)')
    return {'VARIANT': variant, 'OUT': out, 'AUDIT_RULE': audit_rule, 'STAGES': [{'name': 'mas', 'reuse': reuse, 'build': build}]}


def _from_env(k):
    return lambda *a: bind(os.environ.get('MX_VARIANT'), os.environ.get('MX_OUT_TAG', ''))['STAGES'][0][k](*a)


STAGES = [{'name': 'mas', 'reuse': _from_env('reuse'), 'build': _from_env('build')}]


def scores(pr, outs):
    al = json.loads((outs.get('mas') or {}).get('main') or '[]')
    return {'max_q': max((a['score'] for a in al), default=None), 'n_alertable': len(al)}


def alerts(pr, outs):
    al = json.loads((outs.get('mas') or {}).get('main') or '[]')
    if THRESHOLD is not None and (not al or al[0]['score'] < THRESHOLD):
        return []
    return [{k: a[k] for k in ('file', 'line', 'severity', 'confidence', 'problem')} for a in al]
