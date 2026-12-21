"""Baseline: frozen impact reviewer v1 (one Opus call, design-assumption prompt). Alerts = top-3 high/medium findings
rated major, exactly as in the dev rounds. Dev runs 1 and 2 reuse the stored dev-round answers (no new calls)."""
import json, os, re
from prep import IMPACT
from bughunt_stage2 import JOBS

RANK = lambda f: ({'major': 0}.get(f.get('severity'), 1), {'high': 0, 'medium': 1}.get(f.get('confidence'), 2))


def parse_findings(text):
    m = re.search(r'\{[\s\S]*\}', text or '')
    try:
        return json.loads(m.group(0)).get('findings', []) if m else []
    except Exception:
        return []


def _stored(job):
    p = f'{JOBS}{job}/results.jsonl'
    return {json.loads(l)['id']: json.loads(l)['output'] for l in open(p)} if os.path.exists(p) else {}


def reuse(run, setname):
    if not (setname in ('dev', 'screen', 'screen2') or setname.startswith('probe-')) or run > 2:   # stored runs cover all dev PRs
        return {}
    got = _stored(f'rd-impact-dev-run{run}')
    if run == 1:
        for pr, out in _stored('impact-review').items():
            got.setdefault(pr, out)
    return {pr: {'main': out} for pr, out in got.items() if out}


STAGES = [{'name': 'review', 'model': 'claude-opus-5-5', 'effort': 'low', 'reuse': reuse,
           'build': lambda pr, ctx, prev: [{'id': 'main', 'system': IMPACT, 'prompt': ctx(pr)}]}]


def alerts(pr, outs):
    fs = parse_findings(outs.get('review', {}).get('main'))
    top = sorted(range(len(fs)), key=lambda i: (RANK(fs[i]), i))[:3]
    out = []
    for i in top:
        f = fs[i]
        if f.get('confidence') in ('high', 'medium') and f.get('severity') == 'major':
            out.append({'file': f.get('file'), 'line': f.get('line'), 'severity': 'major', 'confidence': f.get('confidence'),
                        'problem': ' '.join(str(f.get(k, '')) for k in ('assumption', 'trigger', 'wrong_outcome')).strip()})
    return out
