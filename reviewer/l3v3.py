"""l3.3 switch (DESIGN-L3V3.md, adjudicated 2026-10-29; review/L3V3-ADJ.md). New file 2026-10-29. It changes no frozen file.
l3.3 = frozen l3.1 + ONE change: a repo explorer agent (P0b) writes a brief, code checks it and adds it to /pr/dossier.md.
"import l3v3" imports l3v1 (which patches the frozen l3_run to l3.1) and then patches, in memory only:
  stage_p0   l3.1 P0, then P0b when the arm flag is on: targets (code), explorer call, code check, render, insert
  stage_p5   l3.1 P5, then (arm on) explorer_state, usd_explorer, usd_total, brief_sha and provenance in summary.json
  run_many   the l3 start gate + explorer spend + EXPLORER_USD per PR in flight (arm on)
  sandbox    per-call tool list (see below)
All prompt texts of the l3.1 agents stay the same bytes (l3_run.P = prompts_l3v1). Arm off = l3.1.
Per-call tool list: sandbox.py is hashed in review/STEP5-HASHES.json (newset_run.check_freeze stops a paid run when it
differs), so sandbox.py is NOT edited. run_agent_tools() / audit_tools() give sandbox.run_agent and sandbox.audit a
per-call list through a thread-local view of sandbox.ALLOWED_TOOLS. With no per-call list (all other agents and threads)
the view is the default tuple, so the default path does not change.
Files of one PR dir d: d/explorer/EXPLORER.json (+ .failed<k>.<t> spend files), d/explorer/brief.json (check result,
state, in_sha, section). Not in d/agents/, so l3_run.agent_spent and CAP_PR do not see it.
pub/dossier.md is rebuilt each time from the pristine d/dossier/<pr>.md (+ the checked brief); on every failure state it
is byte-identical to the pristine copy (= arm A).
    python3 l3v3.py targets                      -> $0: target count per stored dossier (l3-dossier, set 1, set 2)
    python3 l3v3.py smoke --prs a,b [--go]       -> paid with --go: explorer only on set-1 PRs (out-l3-v3smoke/)
    python3 l3v3.py smoke-report --prs a,b       -> $0: smoke measures from the stored smoke records"""
import glob, hashlib, json, os, re, shutil, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
import l3v1 as V1            # noqa: E402  (patches l3_run to l3.1)
import l3_run as L           # noqa: E402  (frozen)
import l3_dossier as DS      # noqa: E402  (frozen)
import l3_audit as A         # noqa: E402  (frozen)
import prompts_l3v3 as P3    # noqa: E402

VERSION = 'l3.3'
SB = L.SB
# explorer (DESIGN-L3V3.md 3.4)
EXPLORER_ROLE, EXPLORER_MODEL, EXPLORER_EFFORT = 'EXPLORER', 'opus', 'high'
EXPLORER_USD, EXPLORER_TURNS, EXPLORER_STOP_TURN, EXPLORER_TIMEOUT = 1.60, 40, 30, 900
EXPLORER_TOOLS = ('Read', 'Grep', 'Glob')
RETRY_SLEEP = 30
# targets (3.3)
MAX_SYMS, MAX_NAMES, MAX_TARGETS, MAX_ADDED, MAX_READERS = 4, 2, 6, 2, 4
NAME_KINDS = ('field', 'event', 'node-param', 'i18n-key')
# code check (3.6)
QUOTE_MIN, QUOTE_WIN, QUOTE_LINES, QUOTE_CHARS, TEXT_MAX, LIST_MAX, DIFF_MAX = 12, 3, 3, 240, 200, 3, 3
SECTION_BYTES, SECTION_LINES = 8192, 160
QUESTIONS = (('callers', 'Q1'), ('callees', 'Q2'), ('contracts', 'Q3'), ('tests', 'Q4'), ('same_name', 'Q5'),
             ('other_side', 'Q6'))
DIFF_RULE = ('callers', 'callees', 'contracts', 'same_name')   # tests and other-side entries stay
TEXT_FIELDS = {'callers': ('passes', 'relies_on'), 'callees': ('name', 'requires', 'promises'), 'contracts': ('defines',),
               'tests': ('asserts', 'covers_changed_branch'), 'same_name': ('agrees', 'note'), 'other_side': ('boundary', 'expects')}
ENUM_FIELDS = ('covers_changed_branch', 'agrees')
EE = re.compile(r'\.ee\.')
# guidance list of the dossier (l3_dossier.build step 7); tests check that each name is in l3_dossier.py
GUIDE_NAMES = ('AGENTS.md', 'CLAUDE.md')                            # in any folder
GUIDE_ROOT = ('cubic.yaml', '.github/copilot-instructions.md')
GUIDE_DIRS = ('.agents', '.claude/skills', '.cursor/rules')
SYM_HEAD = '## Changed symbols and readers outside the diff'
IDENT = re.compile(r'[A-Za-z_$][\w$]+')
VERDICT = re.compile(r'\b(bugs?|broken|wrong|incorrect|should be fixed)\b', re.I)
LOC = re.compile(r'/?(repo|base)/([^\s:`\'"]+):(\d+)')
PRE_QUOTE = ('format', 'no at', 'path ee', 'path guidance', 'path pr test')
STATES = ('OK', 'NO-TARGETS', 'TIMEOUT', 'BUDGET', 'TURNS', 'INFRA', 'VOID', 'PARSE', 'EMPTY')
P0_SHARED = ('p0.json', 's0.json', 's0', 'pub', 'dossier')   # 7.1 shared P0: copied from the arm-A dir

CFG = {'explorer': True, 'roots': None}   # arm flag; roots: run dirs where P0b is on (None = all)
_orig = {'stage_p0': L.stage_p0, 'stage_p5': L.stage_p5, 'run_many': L.run_many}


def configure(explorer=True, roots=None):
    """Arm flag. explorer=False -> l3.1 (arm A). roots: list of run dirs (out-l3-<tag>/) where P0b runs."""
    CFG.update(explorer=bool(explorer), roots=tuple(os.path.abspath(r).rstrip('/') + '/' for r in roots) if roots else None)
    return dict(CFG)


def arm_on(d):
    if not CFG['explorer']:
        return False
    p = os.path.abspath(d).rstrip('/') + '/'
    return CFG['roots'] is None or any(p.startswith(r) for r in CFG['roots'])


# ---------------- per-call tool list (sandbox, memory only) ----------------
_tt = threading.local()


class ToolList(tuple):
    """sandbox.ALLOWED_TOOLS with a per-thread override. sandbox.run_agent builds '--tools' with ','.join(...) and
    sandbox.audit checks 'name not in ALLOWED_TOOLS'; both read this view. No override = the default tuple."""
    def _cur(self):
        return getattr(_tt, 'tools', None)

    def __iter__(self):
        t = self._cur()
        return iter(t) if t is not None else tuple.__iter__(self)

    def __contains__(self, x):
        t = self._cur()
        return x in t if t is not None else tuple.__contains__(self, x)


if not isinstance(SB.ALLOWED_TOOLS, ToolList):
    SB.ALLOWED_TOOLS = ToolList(SB.ALLOWED_TOOLS)


def _with_tools(tools, fn, *a, **kw):
    old = getattr(_tt, 'tools', None)
    _tt.tools = tuple(tools) if tools is not None else None
    try:
        return fn(*a, **kw)
    finally:
        _tt.tools = old


def run_agent_tools(*a, tools=None, **kw):
    """sandbox.run_agent with an optional per-call tool list (CLI --tools and the audit use it)."""
    return _with_tools(tools, SB.run_agent, *a, **kw)


def audit_tools(calls, events, final, tools=None):
    return _with_tools(tools, SB.audit, calls, events, final)


# ---------------- targets (3.3) ----------------
def _rank(s, i):
    return (not s.get('removed'), not s.get('exported'), -(s.get('n_readers_outside_diff') or 0), i)


def _src_ok(f):
    f = str(f or '')
    return bool(f) and not DS.TESTFILE.search(f) and not EE.search(f)


def route_place(route, diff_text):
    """(tree, file, line) of the first diff line that names the route path (added lines first), else None."""
    path = route.split(' ', 1)[-1]
    files = [f for f in DS.parse_diff(diff_text or '') if _src_ok(f['file'])]
    for side, key in (('repo', 'plus'), ('base', 'minus')):
        for f in files:
            for h in f['hunks']:
                for ln, t in h[key]:
                    if path in t:
                        return side, f['file'] if side == 'repo' else f['old'], ln
    return None


def _target(s, kind=None):
    rd = [r for r in s.get('readers') or [] if not EE.search(r)][:MAX_READERS]
    return {'name': s['name'], 'kind': kind or s.get('kind'), 'tree': 'base' if s.get('removed') else 'repo',
            'file': s.get('file'), 'line': s.get('line'), 'removed': bool(s.get('removed')), 'exported': bool(s.get('exported')),
            'readers': rd, 'n_readers': s.get('n_readers_outside_diff')}


def select_targets(dossier, diff_text=''):
    """Max 4 changed symbols of a code kind + max 2 changed names (fields, events, node params, i18n keys, routes);
    free places of one group go to the other; total max 6. Rank: removed, exported, readers outside the diff, order."""
    syms = [(s, i) for i, s in enumerate(dossier.get('changed_symbols') or []) if _src_ok(s.get('file')) and s.get('name')]
    code = sorted([(s, i) for s, i in syms if s.get('kind') not in NAME_KINDS and not s.get('component_internal')],
                  key=lambda x: _rank(*x))
    names = sorted([(s, i) for s, i in syms if s.get('kind') in NAME_KINDS], key=lambda x: _rank(*x))
    routes = []
    for r in dossier.get('routes_changed') or []:
        pl = route_place(r, diff_text) if diff_text else None
        routes.append({'name': r, 'kind': 'route', 'tree': pl[0] if pl else None, 'file': pl[1] if pl else None,
                       'line': pl[2] if pl else None, 'removed': False, 'exported': False, 'readers': [], 'n_readers': None})

    def name_pool(chosen):
        taken = {t['name'] for t in chosen}
        return [t for t in [_target(s) for s, _ in names] + routes if t['name'] not in taken]
    first = [_target(s) for s, _ in code[:MAX_SYMS]]
    free = MAX_NAMES - min(MAX_NAMES, len(name_pool(first)))
    chosen = [_target(s) for s, _ in code[:MAX_SYMS + free]]
    chosen += name_pool(chosen)[:MAX_TARGETS - len(chosen)]
    return chosen


def target_line(k, t):
    tags = ', '.join([t['kind']] + (['exported'] if t['exported'] else []) + (['removed'] if t['removed'] else []))
    if t.get('file') and t.get('line'):
        where = f"/{t['tree']}/{t['file']}:{t['line']}" + (' (removed)' if t['removed'] else '')
    else:
        where = 'see /pr/diff.patch'
    rd = ', '.join(t['readers']) if t['readers'] else 'none listed'
    return f"T{k} `{t['name']}` ({tags}) at {where}; reader files outside the diff (start points): {rd}"


def targets_text(targets):
    return '\n'.join(target_line(k + 1, t) for k, t in enumerate(targets))


# ---------------- paths ----------------
def is_guidance(rel):
    rel = str(rel or '').lstrip('/')
    return (os.path.basename(rel) in GUIDE_NAMES or rel in GUIDE_ROOT
            or any(rel == g or rel.startswith(g + '/') for g in GUIDE_DIRS))


def read_scan(calls):
    """$0 transcript check (3.2, 5): Read/Grep/Glob paths (and the Grep glob) that name a *.ee.* file or a /repo guidance
    file. Any hit -> VOID."""
    hits = []
    for c in calls or []:
        name, inp = c.get('name'), c.get('input') or {}
        if name not in ('Read', 'Grep', 'Glob'):
            continue
        for k in ('file_path', 'path'):
            v = inp.get(k)
            if not v:
                continue
            p = os.path.normpath(os.path.join('/repo', str(v)))
            if EE.search(p):
                hits.append(f'{name} ee: {v}')
            elif p.startswith('/repo/') and is_guidance(p[len('/repo/'):]):
                hits.append(f'{name} guidance: {v}')
        g = inp.get('glob') if name == 'Grep' else None
        # a "!" glob excludes files: not a read
        if g and not str(g).lstrip().startswith('!') and (EE.search(str(g)) or any(n in str(g) for n in GUIDE_NAMES + GUIDE_ROOT + GUIDE_DIRS)):
            hits.append(f'Grep glob: {g}')
    return hits


def trees_of(pr):
    return {'repo': f'{SB.MX}{pr}/repo', 'base': f'{SB.MX}{pr}/base'}


def git_leak(prs):
    """Leak guard (8): PRs whose /repo or /base tree has a .git entry."""
    return [p for p in prs if any(os.path.lexists(f'{t}/.git') for t in trees_of(p).values())]


# ---------------- explorer call (3.4) ----------------
def explorer_spent(d, include_old=True):
    tot = 0.0
    fs = glob.glob(f'{d}/explorer/{EXPLORER_ROLE}.json*') + (glob.glob(f'{d}/explorer-old/*.json*') if include_old else [])
    for f in fs:
        tot += ((L.jload(f) or {}).get('usage') or {}).get('usd') or 0
    return tot


def in_sha_of(system, prompt, targets):
    key = '\x00'.join([system, prompt, json.dumps(targets, sort_keys=True), L.MODELS[EXPLORER_MODEL], EXPLORER_EFFORT,
                       str(EXPLORER_USD), str(EXPLORER_TURNS)])
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def _retire(d, pr, f, in_sha):
    """A cached explorer file with another input: stop, unless the PR re-runs from P0 (then move it to explorer-old/)."""
    if L.stage_idx('P0') < L.FROM.get(d, 99):
        raise SystemExit(f'{pr} {EXPLORER_ROLE}: cached explorer output has another input; re-run with --from-stage P0')
    os.makedirs(f'{d}/explorer-old', exist_ok=True)
    os.replace(f, f'{d}/explorer-old/{os.path.basename(f)}.{int(time.time())}')


def explorer_call(pr, d, system, prompt, targets, prdir):
    """The l3 call() steps with the record in d/explorer/: in_sha cache, --go, quota stop, quota_mid, 3 attempts with
    .failed spend files, fix_model_audit, classify_agent. Read, Grep, Glob only; own budget (not CAP_PR)."""
    ed = f'{d}/explorer'
    f, bf = f'{ed}/{EXPLORER_ROLE}.json', f'{ed}/brief.json'
    in_sha = in_sha_of(system, prompt, targets)
    if os.path.exists(f):
        r = L.jload(f) or {}
        if r.get('in_sha') == in_sha:
            return r
        _retire(d, pr, f, in_sha)
    b = L.jload(bf) or {}
    if b.get('state') == 'INFRA':
        if b.get('in_sha') == in_sha:
            return {'role': EXPLORER_ROLE, 'infra_fail': True, 'cached': True, 'usage': {'usd': 0}, 'in_sha': in_sha}
        _retire(d, pr, bf, in_sha)
    model = L.MODELS[EXPLORER_MODEL]
    if not L.GO['on']:
        raise L.NeedGo(f'{pr} {EXPLORER_ROLE}: no cached output; a model call needs --go')
    if L.R.QUOTA_STOP.is_set() or not L.quota_mid():
        return {'role': EXPLORER_ROLE, 'output': '', 'infra_fail': True, 'quota': True, 'usage': {'usd': 0}, 'audit': [],
                'is_error': True}
    os.makedirs(ed, exist_ok=True)
    for attempt in range(3):
        with L.R.AGENTS:
            r = run_agent_tools(pr, EXPLORER_ROLE, system, prompt, tools=EXPLORER_TOOLS, model=model, effort=EXPLORER_EFFORT,
                                max_turns=EXPLORER_TURNS, timeout=EXPLORER_TIMEOUT, tag='mx-l3v3-', prdir=prdir,
                                budget=EXPLORER_USD, keep_dir=None)
        if r['is_error'] and not r['output'] and not (r['usage'] or {}).get('usd'):
            r['infra_fail'] = True
        if not r['infra_fail']:
            break
        L.jdump(r, f'{f}.failed{attempt}.{int(time.time())}')   # spend of a failed attempt stays on disk
        if r.get('quota'):
            L.R.QUOTA_STOP.set()
            break
        time.sleep(RETRY_SLEEP * (attempt + 1))
    L.fix_model_audit(r, model)
    r.update({'role': EXPLORER_ROLE, 'in_sha': in_sha, 'model': model, 'stage': 'P0b', 'budget': EXPLORER_USD,
              'tools': list(EXPLORER_TOOLS), 'targets': targets})
    if not r['infra_fail']:
        r['void'] = A.classify_agent(r)
        L.jdump(r, f)
    print(f"  {pr} {EXPLORER_ROLE}: " + ('INFRA FAIL' + (' (QUOTA)' if r.get('quota') else '') if r['infra_fail'] else
          f"${r['usage']['usd']:.2f} {r['usage']['turns']} turns {r['usage']['secs']}s {r.get('subtype')} void={r['void']['real']}"),
          flush=True)
    return r


# ---------------- code check (3.6) ----------------
def _clip(x, n=TEXT_MAX):
    return L.norm(x)[:n]


def _quote(q):
    ls = [l.rstrip() for l in str(q or '').strip('\n').splitlines()]
    return '\n'.join(ls[:QUOTE_LINES])[:QUOTE_CHARS]


def changed_lines(diff_text):
    """{('repo', file): set(new lines of '+' rows), ('base', old file): set(old lines of '-' rows)}"""
    out = {}
    for f in DS.parse_diff(diff_text or ''):
        out[('repo', f['file'])] = {n for h in f['hunks'] for n, _ in h['plus']}
        out[('base', f['old'])] = {n for h in f['hunks'] for n, _ in h['minus']}
    return out


def check_entry(e, qkey, trees, ctx):
    """Returns (kept entry, None) or (None, drop reason)."""
    if not isinstance(e, dict):
        return None, 'format'
    side, rel, line = L.parse_where(e.get('at'))
    if side not in ('repo', 'base') or not rel or not line:
        return None, 'no at'
    if EE.search(rel):
        return None, 'path ee'
    if side == 'repo' and is_guidance(rel):
        return None, 'path guidance'
    if rel in ctx['pr_tests']:
        return None, 'path pr test'
    q = _quote(e.get('quote'))
    if not IDENT.search(q):
        return None, 'quote no identifier'
    lines = ctx['lines'].setdefault((side, rel), L.read_lines(f'{trees[side]}/{rel}'))
    at = L.quote_at(lines, line, q, win=QUOTE_WIN, min_len=QUOTE_MIN)
    if not at:
        return None, 'quote'
    if qkey in DIFF_RULE:
        span = range(at, at + q.count('\n') + 1)
        if all(n in ctx['changed'].get((side, rel), ()) for n in span):
            return None, 'diff'
    out = {'at': f'/{side}/{rel}:{at}', 'side': side, 'file': rel, 'line': at, 'line_agent': line, 'quote': q}
    for k in TEXT_FIELDS[qkey]:
        v = _clip(e.get(k))
        if k in ENUM_FIELDS:
            v = v.lower() if v.lower() in ('yes', 'no', 'unknown') else 'unknown'
        out[k] = v
    return out, None


def _match(ref, kept):
    m = LOC.search(str(ref or ''))
    if not m:
        return False
    side, rel, ln = m.group(1), m.group(2), int(m.group(3))
    return any(x['side'] == side and x['file'] == rel and min(abs(ln - x['line']), abs(ln - x['line_agent'])) <= QUOTE_WIN
               for x in kept)


def check_brief(js, targets, dossier, diff_text, trees):
    """Raw explorer JSON -> {'blocks': [...], 'dropped': {reason: n}, 'n_checked', 'n_quote_ok', 'verdict_words'}."""
    ctx = {'pr_tests': {t['file'] for t in dossier.get('pr_tests') or []} | {f['file'] for f in dossier.get('files') or [] if f.get('test')},
           'changed': changed_lines(diff_text), 'lines': {}}
    by_name = {t['name']: t for t in targets}
    reasons = {str(a.get('target') or '').strip('` '): _clip(a.get('reason'))
               for a in (js.get('added_targets') or []) if isinstance(a, dict)}
    dropped, blocks, seen, n_added, n_checked, n_quote_ok = {}, [], set(), 0, 0, 0
    drop = lambda why, n=1: dropped.__setitem__(why, dropped.get(why, 0) + n)
    for t in js.get('targets') or []:
        if not isinstance(t, dict):
            drop('format')
            continue
        name = _clip(str(t.get('target') or '').strip('` '), 120)
        if not name or name in seen:
            drop('duplicate or empty target')
            continue
        seen.add(name)
        known = by_name.get(name)
        if known and not t.get('added'):
            head = dict(known)
        else:   # an added target (also an unknown name without the flag)
            n_added += 1
            if n_added > MAX_ADDED:
                drop('added over cap')
                continue
            fl = str(t.get('file') or '').strip()
            rel = re.sub(r'^/?(repo|base)/', '', fl).split(':')[0] or None
            try:
                line = int(t.get('line'))
            except (TypeError, ValueError):
                line = None
            if rel and (EE.search(rel) or is_guidance(rel) or '..' in rel.split('/')):
                drop('added target path')
                continue
            head = {'name': name, 'kind': 'added', 'tree': 'base' if fl.lstrip('/').startswith('base/') else 'repo', 'file': rel,
                    'line': line, 'removed': False, 'exported': False, 'reason': reasons.get(name, '')}
        blk = {'target': head, 'entries': [], 'differences': [], 'not_found': []}
        for qkey, _ in QUESTIONS:
            items = t.get(qkey) if isinstance(t.get(qkey), list) else []
            n_ok = 0
            for e in items:
                kept, why = check_entry(e, qkey, trees, ctx)
                if why not in PRE_QUOTE:   # the entry reached the quote check
                    n_checked += 1
                    n_quote_ok += why not in ('quote', 'quote no identifier')
                if why:
                    drop(why)
                elif n_ok >= LIST_MAX:
                    drop('list cap')
                else:
                    n_ok += 1
                    blk['entries'].append(dict(kept, q=qkey))
        for e in (t.get('differences') if isinstance(t.get('differences'), list) else []):
            if not isinstance(e, dict) or not (_match(e.get('a'), blk['entries']) and _match(e.get('b'), blk['entries'])):
                drop('difference')
            elif len(blk['differences']) >= DIFF_MAX:
                drop('list cap')
            else:
                blk['differences'].append({'a': _clip(e.get('a')), 'b': _clip(e.get('b')), 'what': _clip(e.get('what'))})
        nf = t.get('not_found') if isinstance(t.get('not_found'), list) else []
        blk['not_found'] = sorted({q for x in nf for q in re.findall(r'\bQ[1-6]\b', str(x))})
        blocks.append(blk)
    txt = ' '.join(str(v) for b in blocks for e in b['entries'] + b['differences'] for k, v in e.items()
                   if k not in ('quote', 'at', 'side', 'file', 'line', 'line_agent', 'q'))
    return {'blocks': blocks, 'dropped': dropped, 'n_checked': n_checked, 'n_quote_ok': n_quote_ok,
            'n_kept': sum(len(b['entries']) for b in blocks), 'verdict_words': len(VERDICT.findall(txt))}


# ---------------- render (3.7) and size cap ----------------
def _ql(q):
    return [f'  > {l}' for l in q.splitlines()]


def entry_lines(e):
    k, at = e['q'], e['at']
    if k == 'callers':
        return [f"- caller {at}: passes {e['passes']}; relies on {e['relies_on']}"] + _ql(e['quote'])
    if k == 'callees':
        return [f"- callee {e['name']} {at}: requires {e['requires']}; promises {e['promises']}"] + _ql(e['quote'])
    if k == 'contracts':
        return [f"- contract {at}: {e['defines']}"] + _ql(e['quote'])
    if k == 'tests':
        return [f"- test {at}: asserts {e['asserts']}; covers changed branch: {e['covers_changed_branch']}"]
    if k == 'same_name':
        return [f"- same name {at}: agrees: {e['agrees']}; {e['note']}"]
    return [f"- other side ({e['boundary']}) {at}: expects {e['expects']}"] + _ql(e['quote'])


def block_head(t):
    where = f"{t['file']}:{t['line']}" if t.get('file') and t.get('line') else 'see diff'
    kind = t['kind'] + (f": {t['reason']}" if t.get('reason') else '')
    return f"### `{t['name']}` ({kind}, {where})"


def render(blocks):
    """Section text. A block with no kept entry is not rendered."""
    out = [P3.BRIEF_HEAD] + P3.BRIEF_NOTE.splitlines()
    for b in blocks:
        if not b['entries']:
            continue
        out += ['', block_head(b['target'])]
        for e in b['entries']:
            out += entry_lines(e)
        out += [f"- difference: {x['a']} vs {x['b']}: {x['what']}" for x in b['differences']]
        if b['not_found']:
            out.append('- not found: ' + ', '.join(b['not_found']))
    return '\n'.join(out)


def fits(section, max_bytes=SECTION_BYTES, max_lines=SECTION_LINES):
    return len(section.encode()) <= max_bytes and section.count('\n') + 1 <= max_lines


def cap_section(blocks, max_bytes=SECTION_BYTES, max_lines=SECTION_LINES):
    """Cut whole entries from the end (last target first) until the section fits; differences are cut last.
    Returns (section, caps_hit). blocks are changed in place."""
    caps = []
    sec = render(blocks)
    units = [(b, 'entries', e) for b in reversed(blocks) for e in reversed(b['entries'])]
    units += [(b, 'differences', x) for b in reversed(blocks) for x in reversed(b['differences'])]
    for b, key, x in units:
        if fits(sec, max_bytes, max_lines):
            break
        b[key].remove(x)
        caps.append(f"{b['target']['name']}: {x.get('q', 'difference')} {x.get('at') or ''}".strip())
        sec = render(blocks)
    return sec, caps


# ---------------- insert into dossier.md ----------------
def insert_brief(text, section):
    """The section directly after '## Changed symbols and readers outside the diff' (before the next '## ' heading)."""
    i = text.find(SYM_HEAD)
    j = text.find('\n\n## ', i + len(SYM_HEAD)) if i >= 0 else -1
    if j < 0:
        j = len(text.rstrip('\n'))
    return text[:j] + '\n\n' + section + text[j:]


def strip_brief(text):
    i = text.find('\n\n' + P3.BRIEF_HEAD)
    if i < 0:
        return text
    j = text.find('\n\n## ', i + 2)
    if j < 0:
        j = len(text.rstrip('\n'))
    return text[:i] + text[j:]


def brief_of(text):
    """The inserted section of a dossier.md text, or None."""
    i = text.find('\n\n' + P3.BRIEF_HEAD)
    if i < 0:
        return None
    j = text.find('\n\n## ', i + 2)
    return text[i + 2:j if j >= 0 else len(text.rstrip('\n'))]


def brief_sha(section):
    return L.sha(section)[:12] if section else 'none'


def _dec(b):
    return b.decode('utf-8', 'surrogateescape')


def _enc(s):
    return s.encode('utf-8', 'surrogateescape')


# ---------------- P0b ----------------
def state_of(r, js):
    if r.get('infra_fail'):
        return 'INFRA'
    if r.get('timed_out'):
        return 'TIMEOUT'
    if L.is_void(r) or read_scan(r.get('calls')):
        return 'VOID'
    if not js or not isinstance(js.get('targets'), list):
        return {'error_max_budget_usd': 'BUDGET', 'error_max_turns': 'TURNS'}.get(r.get('subtype'), 'PARSE')
    return None


def code_sha():
    return L.sha(open(os.path.abspath(__file__)).read())[:12]


def stage_p0b(pr, d, p0, trees=None):
    """P0b: targets -> explorer -> code check -> render -> pub/dossier.md = pristine (+ section). Writes explorer/brief.json
    and p0.json 'v3'. A failure state leaves pub/dossier.md byte-identical to dossier/<pr>.md."""
    trees = trees or trees_of(pr)
    pristine = open(f'{d}/dossier/{pr}.md', 'rb').read()
    md = f'{d}/pub/dossier.md'
    diffp = f'{d}/pub/diff.patch'
    diff = open(diffp, errors='replace').read() if os.path.exists(diffp) else ''
    dos = L.dossier_of(d, pr)
    targets = select_targets(dos, diff)
    rec = {'pr': pr, 'version': VERSION, 'targets': targets, 'state': None, 'in_sha': None, 'section': None}
    open(md, 'wb').write(pristine)   # the explorer (and every failure state) sees the l3.1 dossier
    if not targets:
        rec['state'] = 'NO-TARGETS'
    else:
        system, prompt = P3.EXPLORER_SYS, P3.explorer_prompt(targets_text(targets), MAX_ADDED, EXPLORER_TURNS, EXPLORER_STOP_TURN)
        r = explorer_call(pr, d, system, prompt, targets, f'{d}/pub')
        if r.get('quota'):
            raise RuntimeError(f'INFRA {pr}: {EXPLORER_ROLE} (quota)')   # as l3: the PR stops; a resume re-runs it
        rec['in_sha'] = r.get('in_sha') or in_sha_of(system, prompt, targets)
        js = L.R.last_json(r.get('output'), 'targets') if not r.get('infra_fail') else None
        rec['state'] = state_of(r, js)
        rec['read_scan'] = read_scan(r.get('calls'))
        rec['subtype'] = r.get('subtype')
        if rec['state'] is None:
            chk = check_brief(js, targets, dos, diff, trees)
            section, caps = cap_section(chk['blocks'])
            n_kept = sum(len(b['entries']) for b in chk['blocks'])
            rec.update({k: chk[k] for k in ('dropped', 'n_checked', 'n_quote_ok', 'verdict_words')})
            rec.update({'n_kept': n_kept, 'n_kept_before_cap': chk['n_kept'], 'caps_hit': caps, 'blocks': chk['blocks'],
                        'n_targets_with_entry': sum(bool(b['entries']) for b in chk['blocks'] if b['target']['kind'] != 'added'),
                        'n_added': sum(b['target']['kind'] == 'added' for b in chk['blocks'])})
            rec['state'] = 'OK' if n_kept else 'EMPTY'
            if n_kept:
                rec['section'] = section
                rec['bytes'], rec['lines'] = len(section.encode()), section.count('\n') + 1
    if rec['section']:
        open(md, 'wb').write(_enc(insert_brief(_dec(pristine), rec['section'])))
    rec['brief_sha'] = brief_sha(rec['section'])
    old = (p0.get('v3') or {}).get('brief_sha')
    if old is not None and old != rec['brief_sha']:
        open(md, 'wb').write(pristine)
        raise SystemExit(f"{pr}: brief_sha {rec['brief_sha']} differs from the stored {old}; re-run with --from-stage P0")
    os.makedirs(f'{d}/explorer', exist_ok=True)
    L.jdump(rec, f'{d}/explorer/brief.json')
    v3 = {'version': VERSION, 'explorer_state': rec['state'], 'brief_sha': rec['brief_sha'], 'n_targets': len(targets),
          'prompt_sha': L.sha(P3.all_texts())[:12], 'code_sha': code_sha()}
    if p0.get('v3') != v3:
        p0['v3'] = v3
        L.jdump(p0, f'{d}/p0.json')
    return p0


def stage_p0(pr, d):
    res = _orig['stage_p0'](pr, d)
    if res.get('skipped') or not arm_on(d):
        return res
    return stage_p0b(pr, d, res)


def stage_p5(pr, d, p0, p1, p2, p3, p4, t0):
    s = _orig['stage_p5'](pr, d, p0, p1, p2, p3, p4, t0)
    if not arm_on(d):
        return s
    v3 = p0.get('v3') or {}
    cur = brief_sha(brief_of(_dec(open(f'{d}/pub/dossier.md', 'rb').read())))
    if cur != v3.get('brief_sha'):
        raise SystemExit(f"{pr}: pub/dossier.md brief_sha {cur} differs from p0.json {v3.get('brief_sha')}")
    b = L.jload(f'{d}/explorer/brief.json') or {}
    ue = round(explorer_spent(d, include_old=False), 2)
    s.update({'explorer_state': v3.get('explorer_state'), 'usd_explorer': ue, 'usd_total': round((s.get('usd') or 0) + ue, 2),
              'brief_sha': v3.get('brief_sha')})
    s['v3'] = {'version': VERSION, 'prompt_sha': v3.get('prompt_sha'), 'code_sha': v3.get('code_sha'),
               'n_targets': v3.get('n_targets'), 'usd_explorer_incl_old': round(explorer_spent(d), 2),
               **{k: b.get(k) for k in ('n_checked', 'n_quote_ok', 'n_kept', 'n_kept_before_cap', 'dropped', 'caps_hit',
                                        'bytes', 'lines', 'verdict_words', 'n_targets_with_entry', 'n_added', 'subtype')}}
    L.jdump(s, f'{d}/summary.json')
    return s


def share_p0(a_dir, b_dir):
    """7.1 shared P0: copy the arm-A P0 output into the arm-B dir (before P0b)."""
    os.makedirs(b_dir, exist_ok=True)
    for x in P0_SHARED:
        s = f'{a_dir}/{x}'
        if os.path.isdir(s):
            shutil.copytree(s, f'{b_dir}/{x}', dirs_exist_ok=True, symlinks=True)
        elif os.path.exists(s):
            shutil.copy2(s, f'{b_dir}/{x}')


# ---------------- run total cap and start gate ----------------
def explorer_total(tag):
    root = os.path.dirname(L.out_dir(tag).rstrip('/'))
    return round(sum(explorer_spent(x.rstrip('/')) for x in glob.glob(root + '/out-l3-*/*/')), 2)


def total_v3(tag):
    return round(L.total_spent() + explorer_total(tag), 2)


def start_need(n_inflight, tag):
    per = L.CAP_PR + L.DUP_RESERVE + (EXPLORER_USD if arm_on(L.out_dir(tag)) else 0.0)
    return per * (n_inflight + 1)


def run_many(prs, tag, from_stage, parallel):
    """l3_run.run_many with the explorer in the start gate: spend = l3 total + explorer files; each PR in flight holds
    CAP_PR + DUP_RESERVE + EXPLORER_USD (arm on). Arm off: the l3 gate."""
    if not arm_on(L.out_dir(tag)):
        return _orig['run_many'](prs, tag, from_stage, parallel)
    from concurrent.futures import ThreadPoolExecutor
    stop, gate_lock, inflight = threading.Event(), threading.Lock(), set()

    def one(pr):
        if stop.is_set() or L.R.QUOTA_STOP.is_set():
            return
        if L.GO['on']:
            with gate_lock:
                need, spent = start_need(len(inflight), tag), total_v3(tag)
                if spent + need > L.TOTAL_CAP:
                    print(f'total cap: spent ${spent} (incl. explorer) + ${need} (this PR and {len(inflight)} running) > '
                          f'${L.TOTAL_CAP}; {pr} not started', flush=True)
                    stop.set()
                    return
                if not L.quota_gate():
                    stop.set()
                    return
                inflight.add(pr)
        try:
            L.safe_review(pr, tag, from_stage)
        finally:
            with gate_lock:
                inflight.discard(pr)
    with ThreadPoolExecutor(parallel) as ex:
        list(ex.map(one, prs))
    print(json.dumps({'total_spent_l3': L.total_spent(), 'explorer': explorer_total(tag), 'total_v3': total_v3(tag)}), flush=True)
    if L.R.QUOTA_STOP.is_set():
        print('QUOTA STOP', flush=True)
        sys.exit(3)


# ---------------- install ----------------
L.stage_p0 = stage_p0
L.stage_p5 = stage_p5
L.run_many = run_many


# ---------------- $0 reports ----------------
SET1 = HERE + 'newset-run/out-l3-newset/'
SET2 = HERE + 'newset2-run-v1/out-l3-newset/'


def stored_dossiers():
    """(group, pr, dossier json path, diff path or None) for l3-dossier/ (practice set), set 1 and set 2."""
    out = [('l3-dossier', os.path.basename(p)[:-5], p, None) for p in sorted(glob.glob(HERE + 'l3-dossier/*.json'))]
    for g, root in (('set1', SET1), ('set2', SET2)):
        for p in sorted(glob.glob(root + '*/dossier/*.json')):
            pr = os.path.basename(p)[:-5]
            out.append((g, pr, p, f'{root}{pr}/pub/diff.patch'))
    return out


def target_report():
    res = {}
    for g, pr, p, diffp in stored_dossiers():
        dos = L.jload(p) or {}
        if dos.get('fatal'):
            continue
        diff = open(diffp, errors='replace').read() if diffp and os.path.exists(diffp) else ''
        ts = select_targets(dos, diff)
        n_cand = sum(1 for s in dos.get('changed_symbols') or [] if _src_ok(s.get('file'))
                     and (s.get('kind') in NAME_KINDS or not s.get('component_internal'))) + len(dos.get('routes_changed') or [])
        r = res.setdefault(g, {'n_prs': 0, 'n_no_targets': 0, 'no_targets': [], 'hist': {}, 'per_pr': {}})
        r['n_prs'] += 1
        r['hist'][len(ts)] = r['hist'].get(len(ts), 0) + 1
        r['per_pr'][pr] = {'n': len(ts), 'n_candidates': n_cand,
                           'kinds': [t['kind'] for t in ts], 'n_removed': sum(t['removed'] for t in ts)}
        if not ts:
            r['n_no_targets'] += 1
            r['no_targets'].append(pr)
    for r in res.values():
        r['hist'] = dict(sorted(r['hist'].items()))
        r['mean'] = round(sum(k * v for k, v in r['hist'].items()) / max(1, r['n_prs']), 2)
    return res


def prepped(pr):
    return all(os.path.exists(f'{t}/.prep-ok') for t in trees_of(pr).values())


def smoke_pick(rep, n=2):
    """The n set-1 PRs with the most targets (then most candidates, then PR id). Trees: newset_run.py prep --prs."""
    per = rep['set1']['per_pr']
    return sorted(per, key=lambda p: (-per[p]['n'], -per[p]['n_candidates'], int(p) if p.isdigit() else p))[:n]


def grep_node_modules_share(transcript):
    """Share of Grep result lines that name node_modules (smoke measure)."""
    names, n, nm = {}, 0, 0
    try:
        ev = [json.loads(l) for l in open(transcript) if l.startswith('{')]
    except OSError:
        return None
    for e in ev:
        for c in (e.get('message') or {}).get('content') or []:
            if not isinstance(c, dict):
                continue
            if c.get('type') == 'tool_use':
                names[c.get('id')] = c.get('name')
            elif c.get('type') == 'tool_result' and names.get(c.get('tool_use_id')) == 'Grep':
                body = c.get('content')
                body = ' \n'.join(x.get('text', '') for x in body if isinstance(x, dict)) if isinstance(body, list) else str(body or '')
                ls = [l for l in body.splitlines() if l.strip()]
                n += len(ls)
                nm += sum('node_modules' in l for l in ls)
    return round(nm / n, 3) if n else 0.0


def rounds_of(transcript):
    """Model rounds of one agent = distinct assistant message ids in the stream-json transcript. The CLI --max-turns cap
    counts these rounds (a round can hold several parallel tool calls). usage.turns (result num_turns) is another count:
    it can be higher than the cap without a stop (smoke 2026-10-29: num_turns 42 at 20 rounds, cap 40)."""
    ids = set()
    try:
        for l in open(transcript):
            if l.startswith('{'):
                try:
                    e = json.loads(l)
                except ValueError:
                    continue
                if e.get('type') == 'assistant':
                    ids.add((e.get('message') or {}).get('id'))
    except OSError:
        return None
    return len(ids - {None})


def smoke_report(d, pr):
    b = L.jload(f'{d}/explorer/brief.json') or {}
    r = L.jload(f'{d}/explorer/{EXPLORER_ROLE}.json') or {}
    per_q = {}
    for blk in b.get('blocks') or []:
        for e in blk['entries']:
            per_q[e['q']] = per_q.get(e['q'], 0) + 1
    nt = len(b.get('targets') or [])
    return {'pr': pr, 'state': b.get('state'), 'valid_json': b.get('state') in ('OK', 'EMPTY'),
            'quote_pass_rate': round(b['n_quote_ok'] / b['n_checked'], 3) if b.get('n_checked') else None,
            'targets': nt, 'targets_with_entry': b.get('n_targets_with_entry'),
            'share_targets_with_entry': round((b.get('n_targets_with_entry') or 0) / nt, 3) if nt else None,
            'kept_per_question': per_q, 'n_kept': b.get('n_kept'), 'dropped': b.get('dropped'), 'caps_hit': b.get('caps_hit'),
            'bytes': b.get('bytes'), 'lines': b.get('lines'), 'under_cap': fits(b['section']) if b.get('section') else None,
            'usd': round(explorer_spent(d, include_old=False), 2), 'turns': (r.get('usage') or {}).get('turns'),
            'rounds': rounds_of(r['transcript']) if r.get('transcript') else None, 'max_turns': EXPLORER_TURNS,
            'secs': (r.get('usage') or {}).get('secs'), 'subtype': r.get('subtype'), 'verdict_words': b.get('verdict_words'),
            'grep_node_modules_share': grep_node_modules_share(r['transcript']) if r.get('transcript') else None}


def smoke(prs, go):
    """Explorer only (no P1-P5) on stored set-1 PRs: copies p0.json, s0.json, pub/ and dossier/ of the set-1 l3 run into
    out-l3-v3smoke/<pr>/ and runs P0b. Hard cap len(prs) x EXPLORER_USD."""
    assert prs and len(prs) <= 2, 'smoke: 1 or 2 PRs'
    leak = git_leak(prs)
    assert not leak, f'.git in trees: {leak}'
    out = L.out_dir('v3smoke')
    configure(explorer=True, roots=[out])
    if go:
        L.GO['on'] = True
    res = []
    for pr in prs:
        src, d = SET1 + pr, out + pr
        assert os.path.isdir(f'{src}/dossier') and os.path.exists(f'{src}/p0.json'), f'{pr}: not a stored set-1 PR'
        for t in trees_of(pr).values():
            assert os.path.exists(f'{t}/.prep-ok'), f'{pr}: tree not prepared ({t})'
        if not os.path.exists(f'{d}/p0.json'):
            share_p0(src, d)
        p0 = L.jload(f'{d}/p0.json')
        try:
            stage_p0b(pr, d, p0)
        except L.NeedGo as e:
            print(f'NEED --go {pr}: {e}', flush=True)
            continue
        res.append(smoke_report(d, pr))
    print(json.dumps(res, indent=1))
    return res


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, dflt=None: a[a.index(k) + 1] if k in a else dflt
    if a[:1] == ['targets']:
        rep = target_report()
        print(json.dumps({g: {k: v for k, v in r.items() if k != 'per_pr'} for g, r in rep.items()}, indent=1))
        pick = smoke_pick(rep)
        print(json.dumps({'smoke_pick_set1': {p: {**rep['set1']['per_pr'][p], 'trees_prepared': prepped(p)} for p in pick}}))
    elif a[:1] == ['smoke']:
        prs = [p for p in (opt('--prs') or '').split(',') if p] or smoke_pick(target_report())
        smoke(prs, '--go' in a)
    elif a[:1] == ['smoke-report']:
        print(json.dumps([smoke_report(L.out_dir('v3smoke') + p, p) for p in (opt('--prs') or '').split(',') if p], indent=1))
    else:
        print(__doc__)
