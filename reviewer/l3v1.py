"""l3.1 switch (DESIGN-L3V1.md). New file 2026-10-26; review fixes 2026-10-26. It changes no frozen file.
"import l3v1" imports the frozen l3_run and replaces, in memory only:
  - the prompt module: l3_run.P = prompts_l3v1 (classes, charter, lenses INTENT and UI-TEXT, prover UI addendum)
  - stage_p0 / gen_jobs: + L-INTENT (skipped when pr.md has no body AND the PR adds no tests), + L-UI-TEXT (PRs with UI
    files), one charter class per generator (C1)
  - norm_idea: keeps "class"; a repeat class in one agent is KEPT with class_repeat=True (not for GAP); a UI-TEXT idea
    outside its UI files is dropped
  - stage_p2: ideas with class_repeat go after all other ideas in prover order (the prover budget decides)
  - test_facts / test_gate (D5): a component test that stubs a changed component fails the gate
  - final_impact: a USER-TEXT idea in a locale data file is user-facing only with a code contract (file:line quote)
  - show: merge only when l3 same_root says so; tier rules; output cap (top CAP_SHOW by tier, support, l3 order) (C4)
  - stage_p5: writes alerts-all.json (all alerts before C4; judged as tag newsetall = the PRIMARY number) and summary fields
  - caps: CAP_PR and GEN_PHASE_CAP
Everything else (dossier, provers, intent check, tracer, pair check, judge, hit rule) is l3 code, unchanged.
UI files = .vue/.tsx/.jsx, style files and locale data files. Stores and composables (.ts) are NOT UI files; the l3
FE-STATE lens covers them.
Import order: a runner that sets FA_OUT_DIR must set it BEFORE "import l3v1" (l3_run imports fa_verify).
    python3 l3v1.py plan [--run DIR] [--prs a,b]   -> $0: the l3.1 job plan (lenses, charters, budgets) from stored p0/dossier
                                                      files of a design-data run dir; writes no file"""
import json, os, re, sys, threading

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
import l3_run as L          # noqa: E402  (frozen)
import prompts_l3v1 as P1   # noqa: E402

VERSION = 'l3.1'
CAP_PR_V1 = 13.0            # l3: 10.0. Prover room per idea stays >= l3 (DESIGN-L3V1.md, Cost)
GEN_PHASE_CAP_V1 = 7.0      # l3: 5.0
CAP_SHOW = 3                # C4: max comments per PR (rule fixed on h2h data before the newset check; DESIGN-L3V1.md)
SUPPORT_NEAR = 3            # C4: MERGED-SHOWN ideas within +-3 lines of a shown alert count as support (l3 same_root window)
TIER_RANK = {'SHOWN-T': 0, 'SHOWN-U': 1, 'SHOWN-R': 2}
ALSO_MAX = 1600
UI_FILE = re.compile(r'\.(vue|tsx|jsx|css|scss|sass|less)$|(^|/)(locales?|i18n)/(.*/)?[^/]+\.(json|ya?ml)$')
LOCALE_DATA = re.compile(r'(^|/)(locales?|i18n)/(.*/)?[^/]+\.(json|ya?ml)$')
CODE_WHERE = re.compile(r'^/(repo|base)/[^:]+:\d+')
UI_MAX_FILES = 40
INTENT_MIN_WORDS = 5
# C1: natural charter of a generator (its method already points there); the other classes go to the rest in CHARTER_ORDER
NATURAL = {'READERS': 'CONTRACT', 'TEST-FIRST': 'INPUT-EDGE', 'DELETED': 'ERROR-PATH', 'L-UI-TEXT': 'USER-TEXT',
           'L-SCOPE': 'ACCESS', 'L-STORED-DATA': 'STORED-DATA', 'L-MIGRATION': 'STORED-DATA', 'L-RUN-MODE': 'CONFIG-ENV',
           'L-FE-STATE': 'UI-RENDER', 'L-DTO': 'CONTRACT', 'L-NODE-VERSION': 'STORED-DATA', 'L-EXPRESSION': 'INPUT-EDGE'}
CHARTER_ORDER = P1.CLASS_NAMES   # the order of the clean text
STUB_RX = re.compile(r'\bstubs\s*:\s*([\[{])')
SHALLOW_RX = re.compile(r'\bshallow\s*:\s*true\b|\bshallowMount\s*\(')
OBJ_KEY_RX = re.compile(r"""['"]?([A-Za-z][\w-]*)['"]?\s*:""")
STR_RX = re.compile(r"""['"]([A-Za-z][\w-]*)['"]""")

_orig = {'gen_jobs': L.gen_jobs, 'norm_idea': L.norm_idea, 'final_impact': L.final_impact, 'show': L.show,
         'stage_p1': L.stage_p1, 'stage_p2': L.stage_p2, 'stage_p5': L.stage_p5, 'test_facts': L.test_facts,
         'test_gate': L.test_gate, 'stage_p0': L.stage_p0}
_tl = threading.local()


# ---------------- C2 + C3: jobs; C1: charters ----------------
def ui_files(dossier):
    """Frontend and text files of the PR (code rule): changed, reviewable, not a test, not deleted, not tooling.
    Stores and composables (.ts) are not UI files."""
    out = [f['file'] for f in dossier.get('files') or [] if f.get('reviewable') and not f.get('test') and f.get('status') != 'D'
           and UI_FILE.search(f['file']) and not L.TOOL_PATH.search(f['file'])]
    return out[:UI_MAX_FILES]


def intent_ok(prmd, dossier):
    """L-INTENT needs a source of intent: a PR body (>= INTENT_MIN_WORDS words besides headings) or PR tests (not deleted)."""
    body = prmd.split('## Description', 1)[1] if '## Description' in prmd else '\n'.join(prmd.splitlines()[1:])
    body = re.sub(r'<!--.*?-->', ' ', body, flags=re.S)
    body = re.sub(r'(?m)^\s*#+.*$', ' ', body)
    words = re.findall(r'[A-Za-z]{2,}', body)
    tests = [t for t in dossier.get('pr_tests') or [] if t.get('status') != 'D']
    return len(words) >= INTENT_MIN_WORDS or bool(tests)


def charters(roles, ui):
    """{role: class}. Natural charter first (each class max one natural owner), then the free classes in CHARTER_ORDER;
    UI classes only for PRs with UI files. More generators than classes: the order starts again."""
    order = [c for c in CHARTER_ORDER if ui or c not in P1.UI_CLASSES]
    out = {}
    for r in roles:
        nat = NATURAL.get(re.sub(r'-s\d+$', '', r))
        if nat in order and nat not in out.values():
            out[r] = nat
    free = [c for c in order if c not in out.values()]
    for r in roles:
        if r in out:
            continue
        if not free:
            free = list(order)
        out[r] = free.pop(0)
    return out


def gen_jobs(p0, dossier=None):
    """l3 jobs + L-INTENT (if p0 intent_ok, default True) + L-UI-TEXT (if UI files); the lens slot carries
    '<LENS>|C:<CLASS>' (prompts_l3v1.parse_extra)."""
    jobs = [list(j) for j in _orig['gen_jobs'](p0)]
    if p0.get('intent_ok', True):
        jobs.append(['L-INTENT', 'LENS', 'INTENT', None, 'opus'])
    uf = p0.get('ui_files') or []
    if uf:
        jobs.append(['L-UI-TEXT', 'LENS', 'UI-TEXT', list(uf), 'opus'])
    ch = charters([j[0] for j in jobs], bool(uf))
    for j in jobs:
        j[2] = (f'{j[2]}|' if j[2] else '') + f'C:{ch[j[0]]}'
    return [tuple(j) for j in jobs]


def stage_p0(pr, d):
    """l3 P0, then (fresh P0 only) the UI file list, the intent rule and the l3.1 jobs. A cached p0.json with 'v1' is kept."""
    f = f'{d}/p0.json'
    cached = os.path.exists(f) and L.stage_idx('P0') < L.FROM.get(d, 99)
    res = _orig['stage_p0'](pr, d)
    if res.get('skipped') or (cached and res.get('v1')):
        return res
    dos = L.dossier_of(d, pr)
    res['ui_files'] = ui_files(dos)
    prmd = f'{d}/pub/pr.md'
    res['intent_ok'] = intent_ok(open(prmd, errors='replace').read() if os.path.exists(prmd) else '', dos)
    res['jobs'] = [list(j) for j in gen_jobs(res)]
    res['v1'] = {'version': VERSION, 'prompt_sha': L.sha(P1.all_texts())[:12],
                 'code_sha': L.sha(open(os.path.abspath(__file__)).read())[:12]}
    L.jdump(res, f)
    return res


# ---------------- C1: class field and the spread rule ----------------
def norm_class(x):
    s = re.sub(r'[^A-Z-]', '', str(x or '').upper().replace('_', '-').replace(' ', '-'))
    return s if s in P1.CLASS_NAMES else 'UNSET'


def norm_idea(raw, role):
    it, why = _orig['norm_idea'](raw, role)
    if not it:
        return it, why
    uf = getattr(_tl, 'ui_files', None)
    if role.startswith('L-UI-TEXT') and uf is not None and it['file'] not in uf:
        return None, 'UI-TEXT idea outside its UI files'
    c = norm_class(raw.get('class'))
    seen = getattr(_tl, 'seen', None)
    rep = False
    if seen is not None and c != 'UNSET' and not role.startswith('GAP'):   # GAP: no spread rule
        rep = c in seen.setdefault(role, set())
        seen[role].add(c)
    it['class'] = c
    it['class_repeat'] = rep
    it['charter_note'] = L.norm(raw.get('charter_note'))[:300]
    return it, None


def stage_p1(pr, d, p0, deadline):
    _tl.seen, _tl.ui_files = {}, list(p0.get('ui_files') or [])
    try:
        return _orig['stage_p1'](pr, d, p0, deadline)
    finally:
        _tl.seen, _tl.ui_files = None, None


def stage_p2(pr, d, p0, p1):
    """l3 P2, then a stable re-sort: ideas with class_repeat (first member of a merge group) after all other ideas."""
    out = _orig['stage_p2'](pr, d, p0, p1)
    if out.get('v1_sorted'):
        return out
    out['ideas'] = sorted(out['ideas'], key=lambda x: bool(x.get('class_repeat')))
    out['v1_sorted'] = True
    out['n_class_repeat'] = sum(bool(x.get('class_repeat')) for x in out['ideas'])
    L.jdump(out, f'{d}/p2.json')
    return out


# ---------------- C3: D5 gate for component stubs ----------------
def _block(text, i, open_ch):
    close = '}' if open_ch == '{' else ']'
    depth = 0
    for j in range(i, len(text)):
        if text[j] == open_ch:
            depth += 1
        elif text[j] == close:
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
    return text[i:]


def kebab(name):
    return re.sub(r'(?<!^)(?=[A-Z])', '-', name).lower()


def stubs_changed(text, changed_src):
    """Changed components (.vue files of the PR) that the test stubs ("stubs:" object or list), and '(shallow render)'
    for a shallow render when the PR changes 2 or more components."""
    comps = {os.path.basename(f)[:-4] for f in changed_src if f.endswith('.vue')}
    names = {n: n for n in comps} | {kebab(n): n for n in comps}
    hit = set()
    for m in STUB_RX.finditer(text or ''):
        blk = _block(text, m.start(1), m.group(1))
        toks = set((OBJ_KEY_RX if m.group(1) == '{' else STR_RX).findall(blk))
        hit |= {names[t] for t in toks if t in names}
    if SHALLOW_RX.search(text or '') and len(comps) >= 2:
        hit.add('(shallow render)')
    return sorted(hit)


def test_facts(text, test_rel, tree, changed_src, *a, **kw):
    facts = _orig['test_facts'](text, test_rel, tree, changed_src, *a, **kw)
    facts['stubs_changed'] = stubs_changed(text, changed_src)
    return facts


def test_gate(rep, out, extras, facts, *a, **kw):
    ok, bad = _orig['test_gate'](rep, out, extras, facts, *a, **kw)
    if facts.get('stubs_changed'):
        bad = list(bad) + ['test stubs a changed component: ' + ', '.join(facts['stubs_changed'][:3])]
        ok = False
    return ok, bad


# ---------------- C3: user text in locale data files ----------------
def text_contract(ev):
    """A text idea may leave text-only only if its test passed D5 and its contract is a code value or behaviour with a
    file:line quote (not pr.md, not a sibling element, not 'other')."""
    c = (ev.get('extras') or {}).get('contract') or {}
    return bool(ev.get('gate_ok') and str(c.get('source')) in ('caller', 'base_test', 'type_or_doc', 'old_behaviour')
                and CODE_WHERE.search(str(c.get('where') or '')) and L.norm(c.get('quote')))


def final_impact(it, imported_files=None, replayed=False):
    if LOCALE_DATA.search(it['file']) and it.get('class') == 'USER-TEXT' and it.get('impact_gen') == 'user-facing' \
            and it.get('_text_contract'):
        return 'user-facing', 'user text with a code contract (l3.1 C3)'
    return _orig['final_impact'](it, imported_files, replayed)


# ---------------- C4: tiers, same-root merge, output cap ----------------
def ev_of(p3, iid):
    v = ((p3 or {}).get('ideas') or {}).get(iid) or {}
    return v.get(v.get('evidence_from') or 'sonnet') or {}


def tier_rank(state, idea, ev):
    """0 = tested (SHOWN-T), 1 = second tier, 2 = traced. l3.1: a test whose contract source is a sibling element, and a
    new_feature test of a UI-RENDER or USER-TEXT idea, rank at most as second tier."""
    t = TIER_RANK.get(str(state or '').split(' ')[0], 3)
    src = str(((ev.get('extras') or {}).get('contract') or {}).get('source') or '')
    if src == 'sibling' or (ev.get('kind') == 'new_feature' and idea.get('class') in P1.UI_CLASSES):
        t = max(t, 1)
    return t


def cap_alerts(alerts, states, ideas, p3=None, pairs=None, cap=CAP_SHOW):
    """Returns (kept alerts in rank order, states updated). Pure; inputs are not changed. Two alerts merge only when
    l3_run.same_root says so (same file, line +-3, and the same failure line when both have tests: l3 R2a/V2)."""
    states = dict(states)
    by = {it['iid']: it for it in ideas}
    idea = lambda a: by.get(a['iid']) or {'iid': a['iid'], 'file': a['file'], 'line': a['line']}
    sig = lambda a: ev_of(p3, a['iid']).get('signature') or []

    def support(a):
        it = by.get(a['iid']) or {}
        n = max(0, len(it.get('members') or [a['iid']]) - 1)
        return n + sum(1 for x in ideas if x['iid'] != a['iid'] and x['file'] == a['file']
                       and abs(int(x['line']) - int(a['line'])) <= SUPPORT_NEAR and 'MERGED-SHOWN' in str(states.get(x['iid'], '')))
    groups = []
    for pos, a in enumerate(alerts):
        g = next((g for g in groups if L.same_root(idea(a), idea(g['a']), sig(a), sig(g['a']), pairs)), None)
        if g:
            g['also'].append(P1.idea_sentence(by.get(a['iid']) or {'trigger': '', 'wrong_outcome': a.get('problem', ''), 'expected': ''}))
            g['sup'] += 1 + support(a)
            g['merged'].append(a['iid'])
            states[a['iid']] = f"{states.get(a['iid'])} / SPOT-MERGED"
            continue
        groups.append({'a': dict(a), 'pos': pos, 'tier': tier_rank(states.get(a['iid']), idea(a), ev_of(p3, a['iid'])),
                       'sup': support(a), 'also': [], 'merged': []})
    groups.sort(key=lambda g: (g['tier'], -min(g['sup'], 3), g['pos']))
    kept = []
    for k, g in enumerate(groups):
        a = g['a']
        if k >= cap:
            states[a['iid']] = f"{states.get(a['iid'])} / CAPPED"
            for m in g['merged']:
                states[m] = f"{states[m]} / CAPPED"
            continue
        if g['also']:
            a['problem'] = (a['problem'] + ' Also at this spot: ' + ' '.join(g['also']))[:ALSO_MAX]
        a.update({'rank': k + 1, 'support': g['sup'], 'merged_iids': g['merged'], 'tier_rank': g['tier']})
        kept.append(a)
    return kept, states


def show(p2, p3, p4, pairs=None):
    ideas = [dict(it, _text_contract=text_contract(ev_of(p3, it['iid']))) for it in p2['ideas']]
    alerts, states = _orig['show']({**p2, 'ideas': ideas}, p3, p4, pairs)
    d = getattr(_tl, 'd', None)
    if d:
        L.jdump(alerts, f'{d}/alerts-all.json')   # all alerts; no "Also at this spot" text
    return cap_alerts(alerts, states, ideas, p3, pairs)


def stage_p5(pr, d, p0, p1, p2, p3, p4, t0):
    _tl.d = d
    try:
        s = _orig['stage_p5'](pr, d, p0, p1, p2, p3, p4, t0)
    finally:
        _tl.d = None
    unset, rep = {}, {}
    for it in p1.get('ideas') or []:
        unset[it['source']] = unset.get(it['source'], 0) + (it.get('class') == 'UNSET')
        rep[it['source']] = rep.get(it['source'], 0) + bool(it.get('class_repeat'))
    shown = L.jload(f'{d}/alerts.json', []) or []
    s['v1'] = {'version': VERSION, 'n_alerts_all': len(L.jload(f'{d}/alerts-all.json', []) or []), 'cap': CAP_SHOW,
               'n_open_budget': len(s.get('open_budget') or []), 'unset_class_by_agent': unset, 'class_repeat_by_agent': rep,
               'merged_iids': {a['iid']: a.get('merged_iids') or [] for a in shown},
               'intent_lens': bool(p0.get('intent_ok', True)), 'n_ui_files': len(p0.get('ui_files') or [])}
    L.jdump(s, f'{d}/summary.json')
    return s


# ---------------- install ----------------
L.P = P1
L.CAP_PR = CAP_PR_V1
L.GEN_PHASE_CAP = GEN_PHASE_CAP_V1
L.gen_jobs = gen_jobs
L.stage_p0 = stage_p0
L.norm_idea = norm_idea
L.stage_p1 = stage_p1
L.stage_p2 = stage_p2
L.test_facts = test_facts
L.test_gate = test_gate
L.final_impact = final_impact
L.show = show
L.stage_p5 = stage_p5
L.VERSION = VERSION


# ---------------- $0 plan from stored design data ----------------
def plan(run_dir, prs=None):
    """Rebuild the l3.1 job list from stored p0.json + dossier json of a finished l3 run (design data). No file is written."""
    out = {}
    for pr in sorted(prs or os.listdir(run_dir), key=lambda x: (len(x), x)):
        d = f'{run_dir}/{pr}'
        p0 = L.jload(f'{d}/p0.json')
        if not p0 or p0.get('skipped'):
            continue
        p0 = dict(p0)
        dos = L.dossier_of(d, pr)
        p0['ui_files'] = ui_files(dos)
        prmd = f'{d}/pub/pr.md'
        p0['intent_ok'] = intent_ok(open(prmd, errors='replace').read() if os.path.exists(prmd) else '', dos)
        jobs = gen_jobs(p0)
        buds = L.gen_budgets(jobs)
        out[pr] = {'jobs': [(j[0], j[2], j[4], buds[j[0]]) for j in jobs], 'n_ui_files': len(p0['ui_files']),
                   'intent_lens': p0['intent_ok'], 'gen_phase_usd_cap': round(sum(buds.values()), 2)}
    return out


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, dflt=None: a[a.index(k) + 1] if k in a else dflt
    if a[:1] == ['plan']:
        run = opt('--run', HERE + 'newset-run/out-l3-newset')
        assert 'newset2' not in run and 'sealed' not in run, 'plan reads design data only'
        res = plan(run, [p for p in (opt('--prs') or '').split(',') if p] or None)
        n = len(res)
        print(json.dumps({'version': VERSION, 'cap_pr': L.CAP_PR, 'gen_phase_cap': L.GEN_PHASE_CAP, 'cap_show': CAP_SHOW,
                          'prompt_sha': L.sha(P1.all_texts())[:12], 'n_prs': n,
                          'prs_with_ui_lens': sum(1 for v in res.values() if v['n_ui_files']),
                          'prs_with_intent_lens': sum(1 for v in res.values() if v['intent_lens']),
                          'mean_generators': round(sum(len(v['jobs']) for v in res.values()) / max(1, n), 2),
                          'example': dict(list(res.items())[:1])}, indent=1))
    else:
        print(__doc__)
