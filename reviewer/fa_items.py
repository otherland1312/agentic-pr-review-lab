"""Neutral item text by code (FA-METHOD section 4; VALIDATION-BUILD 2026-10-11). Shared by fa_calib.py (calibration) and
iter_fa.py (ITER clean-alert triage), so both use the same template (FA-METHOD §4.3).
Open issue: FA-METHOD §4.1 asks for one frozen rewrite CALL (model). That prompt is not built. Until it exists, this code
template is used for every arm and every calibration item: input = the alert text that the judge sees (`problem`), verdict,
tool and confidence words removed by regex, whitespace normalised, cut at a word boundary so that the four text fields have at
most 600 characters together. The template keeps the reviewer's wording, so the arm guess test (FA-METHOD §4.7) must run on
these texts before any result is used."""
import hashlib, re

MAX_CHARS = 600
SCRUB = [r'\bCONFIRMED_BY_EXECUTION\b', r'\bUNREFUTED\b', r'\bREFUTED\b', r'\bSPECULATIVE\b', r'\bINTENDED\b',
         r'\b(high|medium|low) confidence\b', r'\bconfidence\s*[:=]\s*\w+', r'\bfix_likelihood\s*[:=]?\s*\d+%?',
         r'\bseverity\s*[:=]\s*\w+', r'\bI (ran|executed|tested|wrote)\b[^.]*\.', r'\b[Tt]he (new |my |a )?test (shows|showed|proves|proved|confirms|confirmed)\b',
         r'\b(GEN-\d|L-[a-z]+|EXEC|refuter|mapper|v1b)\b']


def scrub(text):
    t = str(text or '')
    for rx in SCRUB:
        t = re.sub(rx, ' ', t)
    return re.sub(r'\s+', ' ', t).strip()


def cut(text, n):
    if len(text) <= n:
        return text
    t = text[:n - 1]
    sp = t.rfind(' ')
    return (t[:sp] if sp > n * 0.6 else t) + '…'


def item_id(prefix, pr, file, line, problem):
    return prefix + hashlib.sha1(f'{pr}|{file}|{line}|{problem}'.encode()).hexdigest()[:10]


def neutral_item(prefix, pr, alert):
    """alert = {file, line, problem} as the judge sees it. Returns a fa_verify item (no arm, no verdict, <= 600 characters)."""
    file = re.sub(r'^/?(repo|base)/', '', str(alert.get('file') or ''))
    line = alert.get('line')
    expected = 'not stated in the alert'
    claim = cut(scrub(alert.get('problem')), MAX_CHARS - len(expected) - 2)
    return {'id': item_id(prefix, pr, file, line, alert.get('problem')), 'pr': str(pr), 'file': file,
            'line_range': str(line) if line is not None else '', 'claim': claim, 'trigger': '', 'wrong_outcome': '',
            'expected_outcome': expected}


def self_test():
    it = neutral_item('x', '1', {'file': '/repo/a.ts', 'line': 3, 'problem': 'UNREFUTED: the GEN-1 check fails. I ran jest on it. ' + 'w ' * 400})
    assert sum(len(it[k]) for k in ('claim', 'trigger', 'wrong_outcome', 'expected_outcome')) <= MAX_CHARS
    assert 'UNREFUTED' not in it['claim'] and 'GEN-1' not in it['claim'] and 'I ran' not in it['claim'] and it['file'] == 'a.ts'
    assert re.fullmatch(r'[A-Za-z0-9_-]{1,40}', it['id'])


if __name__ == '__main__':
    self_test()
    print('fa_items self-test ok')
