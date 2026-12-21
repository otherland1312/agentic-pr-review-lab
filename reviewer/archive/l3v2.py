"""l3.2 switch (DESIGN-L3V2.md). New file 2026-10-27. It changes no frozen file.
"import l3v2" imports l3v1 (which patches the frozen l3_run to l3.1) and then patches, in memory only:
  C1  configure(k, effort, ...): each generator job runs K times (run k >= 2: role suffix '.r<k>', seeded file order,
      charter class rotated by k-1); effort for all P1 agents (generators and GAP); budgets.
      P2 (v2_p2): ideas on the same file and line (l3_run.same_root without test signatures) form one group; prover
      order = pass 1 (one representative per group) then pass 2 (max one more member per group); max MAX_PROVERS_PR
      provers; the other ideas go to p2['grouped'] (not proved, kept for the judge and for agreement).
  C2  (c2): the dossier gets windows of call sites and callee definitions of changed exported TypeScript symbols
      (code, $0; caps C2_*). No whole files. *.ee.* files are never read.
  C3  report only: c3_rank() orders alerts by (tier, -agreement, -min(support, 3), position). The shown top 3 keep the
      l3.1 order (l3v1.cap_alerts, unchanged). stage_p5 writes alerts-c3.json for the report.
Arm flags (idea check): configure(**ARM_X) = l3.2 K=1, max, C2; configure(**ARM_C) = l3.1 (K=1, high, no C2, l3.1
budgets, no v2 P2), so both arms use this code.
Hard cap: configure(arm_cap=A) makes generators + GAP of one arm dir <= A (GEN_PHASE_CAP = A - GAP budget; the GAP
reservation cap is GEN_PHASE_CAP + GAP budget = A). CLI overshoot of the last turn is outside this rule.
    python3 l3v2.py plan [--run DIR] [--prs a,b]   -> $0: job plan for stored p0 files (writes no file)"""
import hashlib, json, os, random, re, sys

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
import l3v1 as V1            # noqa: E402  (patches l3_run to l3.1)
import l3_run as L           # noqa: E402  (frozen)
import l3_dossier as DS      # noqa: E402  (frozen)
import prompts_l3v1 as P1    # noqa: E402
import prompts_l3v2 as P2    # noqa: E402

VERSION = 'l3.2'
GEN_KEYS = ('gen_opus', 'gen_opus_slice', 'gen_sonnet')
_USD0 = {k: L.USD[k] for k in GEN_KEYS}
MAX_PROVERS_PR = 48
ORDER_MAX_FILES = 40
EE = re.compile(r'\.ee\.')
# C2 caps (DESIGN-L3V2.md section 3)
C2_MAX_SYMBOLS, C2_CALLERS, C2_CALLEES = 10, 3, 3
CALLER_WIN, CALLEE_BEFORE, CALLEE_AFTER, BODY_MAX = 15, 3, 20, 200
C2_MAX_LINES, C2_MAX_BYTES = 600, 32000
TS_SRC = re.compile(r'\.(ts|tsx|mts|cts|vue)$')
IMPORT_LINE = re.compile(r'^\s*(import\b|export\s+(type\s+)?(\*|\{[^}]*\})\s*from\b|\}\s*from\b|[\w$]+\s*(as\s+[\w$]+)?,?\s*$)')
CALL_RX = re.compile(r'(?<![\w$.])(?:new\s+)?([A-Za-z_$][\w$]*)\s*(?:<[^<>()]*>)?\s*\(|\bthis\.([A-Za-z_$][\w$]*)\s*\(')
IMPORT_STMT = re.compile(r'''import\s+(?:type\s+)?(?P<what>[^;'"]*?)\s+from\s+['"](?P<m>[^'"]+)['"]''', re.S)
NOT_CALLEE = set(DS.KEYWORDS) | set('Number String Boolean Array Object Promise Error TypeError Set Map WeakMap Date JSON Math '
                                     'Symbol RegExp parseInt parseFloat require setTimeout clearTimeout setInterval isNaN '
                                     'super console structuredClone encodeURIComponent decodeURIComponent'.split())

ARM_X = dict(k=1, effort='max', c2=True, v2_p2=True, run_gen_cap=9.0, usd_scale=1.5)   # l3.2 K=1 (idea check)
ARM_C = dict(k=1, effort='high', c2=False, v2_p2=False, run_gen_cap=7.0, usd_scale=1.0)  # l3.1 config (control)
FRESH = dict(k=3, effort='max', c2=True, v2_p2=True, run_gen_cap=9.0, usd_scale=1.5, prover_share=10.0)
CFG = {}


def configure(k=3, effort='max', c2=True, v2_p2=True, run_gen_cap=9.0, usd_scale=1.5, prover_share=10.0, arm_cap=None):
    """Sets the l3.2 flags and the l3_run budgets (memory only). arm_cap: hard cap for generators + GAP of one PR dir."""
    assert effort in ('low', 'medium', 'high', 'xhigh', 'max') and k >= 1
    for key in GEN_KEYS:
        L.USD[key] = round(_USD0[key] * usd_scale, 4)
    gap = L.USD['gen_opus']
    gen_cap = k * run_gen_cap
    if arm_cap is not None:
        assert arm_cap > gap, f'arm cap {arm_cap} <= GAP budget {gap}'
        gen_cap = min(gen_cap, round(arm_cap - gap, 2))
    L.GEN_PHASE_CAP = gen_cap
    L.CAP_PR = round(gen_cap + gap + (prover_share if arm_cap is None else 0.0), 2)
    CFG.clear()
    CFG.update(k=k, effort=effort, c2=c2, v2_p2=v2_p2, run_gen_cap=run_gen_cap, usd_scale=usd_scale,
               prover_share=prover_share, arm_cap=arm_cap, gen_phase_cap=L.GEN_PHASE_CAP, cap_pr=L.CAP_PR)
    return dict(CFG)


def arm_hard_cap():
    """Max spend of generators + GAP of one PR dir under the current config."""
    return round(L.GEN_PHASE_CAP + L.USD['gen_opus'], 2)


# ---------------- C1: jobs x K ----------------
def sha_int(s):
    return int(hashlib.sha256(s.encode()).hexdigest(), 16)


def file_order(pr, k, dossier):
    fs = [f['file'] for f in dossier.get('files') or [] if f.get('reviewable') and not f.get('test') and f.get('status') != 'D'
          and not EE.search(f['file'])]
    random.Random(sha_int(f'{pr}|r{k}')).shuffle(fs)
    return fs[:ORDER_MAX_FILES]


def rotate(cls, k, ui):
    order = [c for c in V1.CHARTER_ORDER if ui or c not in P1.UI_CLASSES]
    if cls not in order:
        return cls
    return order[(order.index(cls) + k - 1) % len(order)]


def expand_jobs(jobs, pr, dossier, k_runs, ui):
    """Run 1 = the given l3.1 jobs, unchanged. Run k >= 2: role '<role>.r<k>', charter rotated by k-1, R:<k>, O:<order>."""
    out = [list(j) for j in jobs]
    for k in range(2, k_runs + 1):
        order = file_order(pr, k, dossier)
        for role, kind, extra, sl, model in jobs:
            parts = []
            for p in str(extra or '').split('|'):
                if p.startswith('C:'):
                    p = 'C:' + rotate(p[2:], k, ui)
                if p:
                    parts.append(p)
            parts += [f'R:{k}', 'O:' + '\t'.join(order)]
            out.append([f'{role}.r{k}', kind, '|'.join(parts), sl, model])
    return [tuple(j) for j in out]


def run_of(role):
    m = re.search(r'\.r(\d+)$', str(role or ''))
    return int(m.group(1)) if m else 1


_orig = {'stage_p0': L.stage_p0, 'stage_p2': L.stage_p2, 'stage_p5': L.stage_p5, 'call_checked': L.call_checked}


def call_checked(pr, d, role, *a, **kw):
    """C1: effort for P1 agents (stage is the 8th positional argument of l3_run.call after role)."""
    stage = kw.get('stage', a[7] if len(a) > 7 else None)
    if stage == 'P1' and CFG:
        kw['effort'] = CFG['effort']
    return _orig['call_checked'](pr, d, role, *a, **kw)


def cfg_key():
    return {k: CFG.get(k) for k in ('k', 'effort', 'c2', 'v2_p2', 'run_gen_cap', 'usd_scale')}


def stage_p0(pr, d):
    f = f'{d}/p0.json'
    cached = os.path.exists(f) and L.stage_idx('P0') < L.FROM.get(d, 99)
    res = _orig['stage_p0'](pr, d)
    if res.get('skipped'):
        return res
    if cached and res.get('v2'):
        if res['v2'].get('cfg') != cfg_key():
            raise SystemExit(f'{pr}: cached p0.json has another l3.2 config; re-run with --from-stage P0')
        return res
    dos = L.dossier_of(d, pr)
    c2meta = None
    if CFG.get('c2'):
        tree = f'{L.SB.MX}{pr}/repo'
        text, c2meta = c2_section(dos, tree)
        md = f'{d}/pub/dossier.md'
        cur = open(md, errors='replace').read() if os.path.exists(md) else ''
        if P2.C2_HEAD not in cur and text:
            open(md, 'a').write('\n\n' + text + '\n')
        L.jdump(c2meta, f'{d}/dossier/c2.json')
    res['jobs'] = [list(j) for j in expand_jobs(res['jobs'], pr, dos, CFG.get('k', 1), bool(res.get('ui_files')))]
    res['v2'] = {'version': VERSION, 'cfg': cfg_key(), 'prompt_sha': L.sha(P2.all_texts())[:12],
                 'code_sha': L.sha(open(os.path.abspath(__file__)).read())[:12],
                 'c2': {k: (c2meta or {}).get(k) for k in ('n_symbols', 'n_windows', 'n_lines', 'n_bytes', 'caps_hit')}}
    L.jdump(res, f)
    return res


# ---------------- C1: P2 groups and prover order ----------------
def agents_of(it):
    return sorted(set(it.get('roles') or [it.get('source')]))


def group_ideas(ideas):
    """Same-line groups (l3_run.same_root without signatures), in first-seen order."""
    groups = []
    for it in ideas:
        g = next((g for g in groups if L.same_root(it, g['members'][0])), None)
        if g:
            g['members'].append(it)
        else:
            groups.append({'members': [it]})
    for g in groups:
        g['rep'] = max(g['members'], key=lambda x: (x.get('score') or 0, -g['members'].index(x)))
        g['agents'] = sorted({a for m in g['members'] for a in agents_of(m)})
        g['agreement'] = len(g['agents'])
        g['gap_only'] = set(g['agents']) == {'GAP'}
    return groups


def order_ideas(ideas, max_provers=MAX_PROVERS_PR):
    """Returns (to_prove, grouped). Pass 1 = representatives, pass 2 = max one more member per group (another agent and
    another trigger), each by (GAP-only last, class_repeat last, -agreement, -score, iid). Over max_provers -> grouped."""
    groups = group_ideas(ideas)
    key = lambda g, it: (g['gap_only'], bool(it.get('class_repeat')), -g['agreement'], -(it.get('score') or 0), it['iid'])
    groups.sort(key=lambda g: key(g, g['rep']))
    p1, p2, rest = [], [], []
    for g in groups:
        rep = g['rep']
        p1.append(dict(rep, v2_pass=1, v2_group=rep['iid'], v2_agents=g['agents'], agreement=g['agreement']))
        second = next((m for m in g['members'] if m is not rep and set(agents_of(m)) - set(agents_of(rep))
                       and L.trig_key(m['trigger']) != L.trig_key(rep['trigger'])), None)
        if second:
            p2.append((key(g, second), dict(second, v2_pass=2, v2_group=rep['iid'], v2_agents=g['agents'], agreement=g['agreement'])))
        for m in g['members']:
            if m is not rep and m is not second:
                rest.append(dict(m, v2_pass=0, v2_group=rep['iid'], v2_agents=g['agents'], agreement=g['agreement'],
                                 v2_state='GROUPED'))
    order = p1 + [x for _, x in sorted(p2, key=lambda t: t[0])]
    over = [dict(x, v2_state='OVER-PROVER-CAP') for x in order[max_provers:]]
    return order[:max_provers], over + rest


def stage_p2(pr, d, p0, p1):
    out = _orig['stage_p2'](pr, d, p0, p1)
    if not CFG.get('v2_p2') or out.get('v2_grouped'):
        return out
    prove, grouped = order_ideas(out['ideas'])
    out.update({'ideas': prove, 'grouped': grouped, 'v2_grouped': True, 'n_groups': sum(x['v2_pass'] == 1 for x in prove),
                'n_pass2': sum(x['v2_pass'] == 2 for x in prove), 'n_grouped': len(grouped)})
    L.jdump(out, f'{d}/p2.json')
    return out


def ideas_in_order(p2):
    """All ideas of P2 (no cut): prover order first, then the grouped and over-cap ideas."""
    return list(p2.get('ideas') or []) + list(p2.get('grouped') or [])


# ---------------- C2: caller and callee windows ----------------
def read_lines(path):
    if EE.search(path):
        return []
    try:
        if os.path.getsize(path) > 2_000_000:
            return []
        return open(path, errors='replace').read().splitlines()
    except OSError:
        return []


def word_rx(name):
    return re.compile(r'(?<![\w$])' + re.escape(name) + r'(?![\w$])')


def call_sites(sym, tree, n=C2_CALLERS):
    readers = [r for r in sym.get('readers') or [] if not EE.search(r)]
    rx = word_rx(sym['name'])
    hits = {}
    for f in readers:
        ls = read_lines(f'{tree}/{f}')
        hits[f] = [i + 1 for i, l in enumerate(ls) if rx.search(l) and not IMPORT_LINE.match(l)]
    out = []
    for rnd in range(n):
        for f in readers:
            if len(out) < n and rnd < len(hits[f]):
                out.append((f, hits[f][rnd]))
    return out


def body(lines, line):
    """Lines of the declaration at 1-based line: to the matching closing brace (max BODY_MAX lines)."""
    depth, started, out = 0, False, []
    for i in range(line - 1, min(len(lines), line - 1 + BODY_MAX)):
        t = lines[i]
        out.append((i + 1, t))
        depth += t.count('{') - t.count('}')
        started = started or '{' in t
        if started and depth <= 0:
            break
        if not started and i - line > 5:
            break
    return out


def decl_line(lines, name, skip=()):
    for i, t in enumerate(lines):
        if i + 1 in skip:
            continue
        for _, rx in DS.DECL:
            m = rx.match(t)
            if m and m.group('n') == name:
                return i + 1
    return None


def imports_of(text):
    """{local name: (imported name, module spec)}"""
    out = {}
    for m in IMPORT_STMT.finditer(text):
        what = re.sub(r'\btype\s+', '', m.group('what'))
        for part in re.split(r'[{},]', what):
            p = part.strip()
            if not p or p.startswith('*'):
                continue
            mm = re.match(r'^([\w$]+)(?:\s+as\s+([\w$]+))?$', p)
            if mm:
                out[mm.group(2) or mm.group(1)] = (mm.group(1), m.group('m'))
    return out


def find_decl(tree, rel_dir, name):
    """First declaration of name in non-test, non-.ee. source files under rel_dir (one rg pass)."""
    out = DS.rg(['-n', '-w', '--no-heading', *DS.RG_GLOBS, '-e', re.escape(name), rel_dir], tree, timeout=30)
    for l in out.splitlines():
        p = l.split(':', 2)
        if len(p) < 3:
            continue
        f = p[0][2:] if p[0].startswith('./') else p[0]
        if DS.TESTFILE.search(f) or EE.search(f):
            continue
        for _, rx in DS.DECL:
            m = rx.match(p[2])
            if m and m.group('n') == name:
                return f, int(p[1])
    return None


def resolve_callee(name, file, lines, tree, pkgmap, skip):
    ln = decl_line(lines, name, skip)
    if ln:
        return file, ln
    imp = imports_of('\n'.join(lines)).get(name)
    if not imp:
        return None
    orig, spec = imp
    r = L.resolve(spec, file, tree, pkgmap)
    if r[0] == 'file':
        tgt = r[1]
        if EE.search(tgt):
            return None
        if os.path.isfile(f'{tree}/{tgt}'):
            ln = decl_line(read_lines(f'{tree}/{tgt}'), orig)
            if ln:
                return tgt, ln
        src = tgt.split('/src/')[0] + '/src' if '/src/' in tgt else os.path.dirname(tgt)
        return find_decl(tree, src, orig) if os.path.isdir(f'{tree}/{src}') else None
    if r[0] == 'pkg' and r[1] in pkgmap:
        pd = pkgmap[r[1]]
        return find_decl(tree, f'{pd}/src' if os.path.isdir(f'{tree}/{pd}/src') else pd, orig)
    return None


def callees(sym, tree, changed, pkgmap, n=C2_CALLEES):
    lines = read_lines(f"{tree}/{sym['file']}")
    if not lines or not sym.get('line'):
        return []
    b = body(lines, int(sym['line']))
    names = []
    for _, t in b:
        for m in CALL_RX.finditer(t):
            nm = m.group(1) or m.group(2)
            if nm and nm not in NOT_CALLEE and nm != sym['name'] and nm not in names:
                names.append(nm)
    inside = {i for i, _ in b}
    found = []
    for nm in names[:30]:
        r = resolve_callee(nm, sym['file'], lines, tree, pkgmap, inside)
        if r and not EE.search(r[0]) and r not in found:
            found.append(r)
    found.sort(key=lambda r: r[0] in changed)   # callees in unchanged files first (the diff shows the changed ones)
    return found[:n]


def windows_text(wins, tree):
    """wins: [(file, start, end, label)] -> joined windows per file, numbered lines."""
    by = {}
    for f, s, e, lab in wins:
        by.setdefault(f, []).append([max(1, s), e, [lab]])
    out = []
    for f, ws in by.items():
        ws.sort()
        merged = []
        for w in ws:
            if merged and w[0] <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], w[1])
                merged[-1][2] += w[2]
            else:
                merged.append(w)
        lines = read_lines(f'{tree}/{f}')
        for s, e, labs in merged:
            e = min(e, len(lines))
            if e < s:
                continue
            body_ = '\n'.join(f'{i:>5}  {lines[i - 1]}' for i in range(s, e + 1))
            out.append((f, s, e, f"### {f}:{s}-{e} ({'; '.join(dict.fromkeys(labs))})\n{body_}"))
    return out


def c2_section(dossier, tree, max_lines=C2_MAX_LINES, max_bytes=C2_MAX_BYTES):
    """Returns (markdown text, meta). Windows of call sites (+-CALLER_WIN) and callee definitions (-CALLEE_BEFORE ..
    +CALLEE_AFTER) of changed exported TypeScript symbols. Whole windows are cut from the end when over a cap."""
    changed = {f['file'] for f in dossier.get('files') or []}
    pkgmap = L.pkg_map(tree)
    syms = [s for s in dossier.get('changed_symbols') or [] if s.get('exported') and TS_SRC.search(str(s.get('file')))
            and not DS.TESTFILE.search(s['file']) and not EE.search(s['file']) and os.path.isfile(f"{tree}/{s['file']}")
            and isinstance(s.get('line'), int) and re.fullmatch(r'[A-Za-z_$][\w$]*', str(s.get('name')))]
    syms = syms[:C2_MAX_SYMBOLS]
    wins = []
    for s in syms:
        for f, ln in call_sites(s, tree):
            wins.append((f, ln - CALLER_WIN, ln + CALLER_WIN, f"call site of {s['name']}"))
        for f, ln in callees(s, tree, changed, pkgmap):
            wins.append((f, ln - CALLEE_BEFORE, ln + CALLEE_AFTER, f"callee of {s['name']}"))
    blocks = windows_text(wins, tree)
    caps, kept, n_lines, n_bytes = [], [], 0, 0
    for f, s, e, txt in blocks:
        nl, nb = e - s + 1, len(txt.encode()) + 2
        if n_lines + nl > max_lines or n_bytes + nb > max_bytes:
            caps.append(f'{f}:{s}-{e} cut')
            continue
        kept.append(txt)
        n_lines += nl
        n_bytes += nb
    meta = {'n_symbols': len(syms), 'symbols': [f"{s['name']} ({s['file']}:{s['line']})" for s in syms], 'n_windows': len(kept),
            'n_lines': n_lines, 'n_bytes': n_bytes, 'caps_hit': caps}
    if not kept:
        return '', meta
    head = P2.C2_HEAD + '\n' + P2.C2_NOTE.format(nc=C2_CALLERS, nd=C2_CALLEES)
    return head + '\n\n' + '\n\n'.join(kept), meta


# ---------------- C3: report-only rank ----------------
def c3_rank(alerts, states, ideas, p3=None, pairs=None, cap=V1.CAP_SHOW):
    """Exploratory C3 order (review B key): (tier, -agreement, -min(support, 3), position). agreement = distinct
    generator calls over the alert's P2 group, ideas MERGED-SHOWN into it, and same-root alerts. Returns top-cap iids."""
    by = {it['iid']: it for it in ideas}
    idea = lambda a: by.get(a['iid']) or {'iid': a['iid'], 'file': a['file'], 'line': a['line']}
    sig = lambda iid: V1.ev_of(p3, iid).get('signature') or []
    ag = lambda it: set(it.get('v2_agents') or agents_of(it))
    groups = []
    for pos, a in enumerate(alerts):
        g = next((g for g in groups if L.same_root(idea(a), idea(g['a']), sig(a['iid']), sig(g['a']['iid']), pairs)), None)
        if g:
            g['agents'] |= ag(idea(a))
            g['sup'] += 1
            continue
        groups.append({'a': a, 'pos': pos, 'agents': ag(idea(a)), 'sup': 0,
                       'tier': V1.tier_rank(states.get(a['iid']), idea(a), V1.ev_of(p3, a['iid']))})
    for it in ideas:
        if 'MERGED-SHOWN' not in str(states.get(it['iid'], '')):
            continue
        g = next((g for g in groups if L.same_root(it, idea(g['a']), sig(it['iid']), sig(g['a']['iid']), pairs)), None)
        if g:
            g['agents'] |= ag(it)
            g['sup'] += 1
    groups.sort(key=lambda g: (g['tier'], -len(g['agents']), -min(g['sup'], 3), g['pos']))
    return [{'iid': g['a']['iid'], 'agreement': len(g['agents']), 'tier': g['tier']} for g in groups[:cap]]


def stage_p5(pr, d, p0, p1, p2, p3, p4, t0):
    s = _orig['stage_p5'](pr, d, p0, p1, p2, p3, p4, t0)   # l3.1: alerts.json = top 3 by the l3.1 order
    alla = L.jload(f'{d}/alerts-all.json', []) or []
    p5 = L.jload(f'{d}/p5.json') or {}
    c3 = c3_rank(alla, p5.get('states') or {}, ideas_in_order(p2), p3, p5.get('pairs'))
    L.jdump(c3, f'{d}/alerts-c3.json')
    stopped = {r: a.get('subtype') == 'error_max_budget_usd' for r, a in (p1.get('agents') or {}).items()}
    s['v2'] = {'version': VERSION, 'cfg': cfg_key(), 'n_groups': p2.get('n_groups'), 'n_pass2': p2.get('n_pass2'),
               'n_grouped': p2.get('n_grouped'), 'c3_top': [x['iid'] for x in c3],
               'gen_usd_by_run': gen_usd_by_run(p1), 'stopped_at_budget': sorted(r for r, v in stopped.items() if v)}
    L.jdump(s, f'{d}/summary.json')
    return s


def gen_usd_by_run(p1):
    out = {}
    for r, a in (p1.get('agents') or {}).items():
        k = 'GAP' if r == 'GAP' else f'r{run_of(r)}'
        out[k] = round(out.get(k, 0) + (a.get('usd') or 0), 4)
    return out


# ---------------- install ----------------
L.P = P2
L.VERSION = VERSION
L.stage_p0 = stage_p0
L.stage_p2 = stage_p2
L.stage_p5 = stage_p5
L.call_checked = call_checked
configure(**FRESH)


def plan(run_dir, prs=None):
    """$0: the l3.2 job list (K runs) from stored p0.json + dossier json. No file is written."""
    out = {}
    for pr in sorted(prs or os.listdir(run_dir), key=lambda x: (len(x), x)):
        p0 = L.jload(f'{run_dir}/{pr}/p0.json')
        if not p0 or p0.get('skipped'):
            continue
        dos = L.dossier_of(f'{run_dir}/{pr}', pr)
        base = [tuple(j) for j in p0['jobs'] if run_of(j[0]) == 1]
        jobs = expand_jobs(base, pr, dos, CFG['k'], bool(p0.get('ui_files')))
        out[pr] = {'n_jobs': len(jobs), 'gen_caps': L.gen_budgets(jobs)}
    return out


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, dflt=None: a[a.index(k) + 1] if k in a else dflt
    if a[:1] == ['plan']:
        run = opt('--run', HERE + 'newset-run/out-l3-newset')
        res = plan(run, [p for p in (opt('--prs') or '').split(',') if p] or None)
        n = max(1, len(res))
        print(json.dumps({'version': VERSION, 'cfg': CFG, 'n_prs': len(res),
                          'mean_jobs': round(sum(v['n_jobs'] for v in res.values()) / n, 2),
                          'mean_gen_cap_sum': round(sum(sum(v['gen_caps'].values()) for v in res.values()) / n, 2)}, indent=1))
    else:
        print(__doc__)
