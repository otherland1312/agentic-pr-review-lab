"""Single tool-using agent arm (mas-exec/single_agent.py; ITER-PREREG). VALIDATION-BUILD 2026-10-11. Reuse only, like
reviewers/mas_exec.py: mas-exec/single_agent.py writes mas-exec/out-single[-<SA_OUT_TAG>]/<pr>/{findings,verdicts,summary}.json.
Alerts = findings with severity major and confidence high or medium, ranked by score = fix_likelihood (0-100, same parser as
mas_exec.num), +15 (cap 100) if the harness re-run of the agent's own test passed (run.rerun, same rule and bump as MAS S5);
confidence = high after a passing re-run, else medium (as mas_exec). Top 3 alerts (MAX_ALERTS). problem = assumption + trigger + wrong outcome, cut at 1,000 chars.
Audit: a PR with audit hits is no alert (DECISION §3), or, with SA_AUDIT_RULE=reaudit (reviewers/single_agent_ra.py), only if
mas-exec/reaudit.py found a VERIFIED hit. A PR not yet run raises (never scored as "no alert"). One prompt_sha per directory."""
import json, os
from reviewers.mas_exec import num, reaudit_clear
ROOT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/v3/mas-exec/'
MAX_ALERTS = 3
THRESHOLD = None
BUMP = 15
TAG = os.environ.get('SA_OUT_TAG', '')
OUT = ROOT + 'out-single' + (f'-{TAG}' if TAG else '') + '/'
AUDIT_RULE = 'strict'


def ranked(out, pr, audit_rule='strict'):
    d = out + pr
    if not os.path.exists(f'{d}/summary.json'):
        return None
    summ = json.load(open(f'{d}/summary.json'))
    if summ.get('audit') and not (audit_rule == 'reaudit' and reaudit_clear(d)):
        return []
    fs = json.load(open(f'{d}/findings.json')) if os.path.exists(f'{d}/findings.json') else []
    vs = {v.get('cand'): v for v in (json.load(open(f'{d}/verdicts.json')) if os.path.exists(f'{d}/verdicts.json') else [])}
    res = []
    for i, f in enumerate(fs):
        if not isinstance(f, dict) or f.get('severity') != 'major' or f.get('confidence') not in ('high', 'medium'):
            continue
        ok = bool(((vs.get(f'single-{i}') or {}).get('rerun') or {}).get('ok'))
        s = num(f.get('fix_likelihood'))
        s = 0.0 if s is None else s
        s = min(100.0, s + BUMP) if ok else s
        text = ' '.join(str(f.get(k) or '') for k in ('assumption', 'trigger', 'wrong_outcome')).strip()
        # VALIDATION-CODECHECK P1: same rule as mas_exec: high only after a passing harness re-run, else medium (agent's own label not shown)
        res.append({'file': f.get('file'), 'line': f.get('line'), 'severity': 'major', 'confidence': 'high' if ok else 'medium',
                    'score': s, 'cand': f'single-{i}', 'problem': text[:1000]})
    res.sort(key=lambda a: (-a['score'], a['cand']))
    return res


def _reuse(run, setname):
    if run != 1:
        raise SystemExit('single agent has one run per PR')
    got, shas = {}, {}
    for pr in sorted(os.listdir(OUT)) if os.path.isdir(OUT) else []:
        sp = f'{OUT}{pr}/summary.json'
        if not os.path.exists(sp):
            continue
        s = json.load(open(sp))
        if s.get('variant') != 'single':
            raise SystemExit(f'single_agent: {sp} has variant {s.get("variant")}')
        shas.setdefault(s.get('prompt_sha'), []).append(pr)
        got[pr] = {'main': json.dumps(ranked(OUT, pr, AUDIT_RULE))}
    want = os.environ.get('SA_PROMPT_SHA')
    if len(shas) > 1 or (want and shas and set(shas) != {want}):
        raise SystemExit(f'single_agent: prompt_sha mismatch in {OUT}: {shas} (expected {want or "a single sha"})')
    return got


def _build(pr, ctx, prev):
    raise SystemExit(f'single_agent: no {OUT}{pr}/summary.json (run python3 single_agent.py run {pr} --go in mas-exec first)')


STAGES = [{'name': 'single', 'reuse': lambda run, setname: _reuse(run, setname), 'build': _build}]


def scores(pr, outs):
    al = json.loads((outs.get('single') or {}).get('main') or '[]') or []
    return {'max_q': max((a['score'] for a in al), default=None), 'n_alertable': len(al)}


def alerts(pr, outs):
    al = json.loads((outs.get('single') or {}).get('main') or '[]') or []
    if THRESHOLD is not None and (not al or al[0]['score'] < THRESHOLD):
        return []
    return [{k: a[k] for k in ('file', 'line', 'severity', 'confidence', 'problem')} for a in al]
