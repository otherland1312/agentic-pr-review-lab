"""Pre-image verifier v4 (DESIGN-V4.md change 2). It checks ONE proposed culprit PR P for one fix, in the way the
blind code check works: did P write (or make reachable) the code the fix corrects, and was the defect absent BEFORE P?
It runs only on proposals that v3 does not accept on its own (judge majority without a "high" run, a 2-1 split's top
pick, or the agent's pick). One model call, no tools; the evidence is built by git at $0:
  E1 fix text (references removed) and fix diff
  E2 line map: every old line the fix deletes or changes, with TWO owners at the fix's parent: plain blame (-w, shows
     who last wrote the line, also a mover) and move-aware blame (-w -M -C, the same flags as pool.py; shows where moved
     or copied code came from). Owners: "P", "other PR (date)", "commit without PR (date)"; numbers hidden.
  E3 P's diff, anchored: first the hunks that add the blamed lines of E2, then the hunks in the fix's files, then rest
  E4 pre-image facts (deterministic): for each fix file, did it exist at P's parent; for each changed old line of the
     fix (>= 12 chars, not generic), was the same text already in non-test code at P's parent (git grep -F), where,
     and did P remove it elsewhere (a move or copy). Counted separately for lines P last wrote and for other lines.
  E5 pre-image excerpt: each function the fix changes (git's hunk header), as it was at P's parent
Accept rule (no vote, no threshold tuning): defect_repair true, present_before_P "no", role writer or trigger,
confidence high, and the quote passes quote_ok():
  - writer: an ADDED line of P's diff, in a hunk of a file the fix changes;
  - trigger: an added or removed line anywhere in P's diff (a trigger often changes another file by definition);
  - both: the quote has >= 20 characters, or it equals a whole normalized line.
Two runs, NOT independent (same evidence facts, same question): run 1 = sonnet, evidence variant 1; run 2 = opus,
evidence variant 2 (other section order, line owners shown only as dates, no "P" labels). Run 2 runs only where run 1
accepts. Reports give run-1-alone precision next to 2-run precision.
    python3 verify_v4.py --dry <fix_sha> <pick_pr> [1|2]     print the evidence and its size ($0)"""
import json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import git, load_meta, strip_text, ancestry_map
import judge_v3 as J
import pool as POOL

ROLES = ('writer', 'trigger', 'mover', 'caller_only', 'unrelated')
MAX_LINES, MAX_P, MAX_PRE = 60, 7000, 3000
MODELS = {1: 'claude-sonnet-5-5', 2: 'claude-opus-5-5'}
MIN_QUOTE = 20

SYSTEM = """You check ONE proposed cause for a bug fix in the n8n monorepo (TypeScript/Vue). The proposed cause is pull
request P. You get the fix, a map of the old lines the fix changes (with which change last wrote each line), P's diff,
and facts about the code at P's parent (the code just before P).
Decide like a careful code reviewer:
1. defect_repair: does the fix repair wrong behaviour (true), or is it a feature, design/copy change, refactor or
   tooling change (false)?
2. present_before_P: was the SAME wrong behaviour already present at P's parent? Use the pre-image facts. If the faulty
   lines already existed before P (in the same or another file) and P only moved, copied or reformatted them, answer
   "yes". If the defect needs code that P added, or P changed a default, shape, caller set or condition so that older
   code started to fail, answer "no". If you cannot tell, answer "unclear".
3. role of P: writer (P added the faulty lines), trigger (P changed something so older correct-looking code started to
   fail), mover (P only moved/copied/renamed code that was already wrong), caller_only (P only added one more use of
   code that was already wrong), unrelated.
4. Quote ONE line exactly from P's diff that shows the role.
Confidence "high" only when the evidence shows it directly. Do not guess from titles.
Final line ONLY JSON: {"defect_repair": true|false, "present_before_P": "yes|no|unclear",
 "role": "writer|trigger|mover|caller_only|unrelated", "quote": "<exact line from P's diff>", "confidence": "high|medium|low"}"""


def norm(s):
    return re.sub(r'\s+', ' ', (s or '').strip().lstrip('+-').strip())


def code_files(sha):
    files = J.changed_files_v3(sha)
    return [f for f in files if not J.TEST.search(f)] or files


_DATES = {}


def _date(sha):
    if sha not in _DATES:
        _DATES[sha] = git('log', '-1', '--format=%cs', sha).strip()
    return _DATES[sha]


def _owners(parent, path, a, n, flags, psha, inv):
    out, cur = [], None
    for l in git('blame', *flags, '--line-porcelain', '-L', f'{a},{a + n - 1}', parent, '--', path).split('\n'):
        m = re.match(r'^([0-9a-f]{40}) \d+ \d+', l)
        if m:
            cur = m.group(1)
        elif l.startswith('\t'):
            date = _date(cur)
            who = 'P' if cur == psha else (f'other PR ({date})' if cur in inv else f'commit without PR ({date})')
            out.append((who, date, l[1:]))
    return out


def line_map(sha, parent, pick, amap):
    """[(path, lineno, owner_plain, owner_moveaware, text, date_plain, date_moveaware)] for the old lines the fix
    deletes/changes. owner 'P' when blamed to pick. Plain = -w; move-aware = -w -M -C (pool.py flags)."""
    inv = {v: k for k, v in amap.items()}
    psha = amap.get(pick)
    out = []
    for path, a, n in POOL.hunks_old(parent, sha, code_files(sha)):
        if n == 0:
            continue
        plain = _owners(parent, path, a, n, ['-w'], psha, inv)
        moved = _owners(parent, path, a, n, ['-w', '-M', '-C'], psha, inv)
        for i, (w1, d1, t) in enumerate(plain):
            w2, d2, _ = moved[i] if i < len(moved) else (w1, d1, t)
            out.append((path, a + i, w1, w2, t, d1, d2))
    return out


def p_diff(psha, fix_files, p_lines):
    """P's diff, hunks that add a blamed line first, then hunks in the fix's files, then the rest; <= MAX_P chars"""
    full = git('show', '--format=', '-U3', '-w', psha)
    H = J.hunks(full)
    want = {norm(t) for t in p_lines if len(norm(t)) >= 4}
    def score(h):
        p, t = h
        added = {norm(l) for l in t.split('\n') if l.startswith('+') and not l.startswith('+++')}
        return (bool(added & want), p in fix_files)
    H.sort(key=score, reverse=True)
    shown, n = [], 0
    for p, t in H:
        if n + len(t) > MAX_P:
            if not shown:
                shown.append(t[:MAX_P])
            break
        shown.append(t); n += len(t)
    return '\n'.join(shown), full


def fix_contexts(sha, parent, files):
    """[(path, header)] for each fix hunk: the enclosing-function text git prints after the @@ marker"""
    out, path = [], None
    for l in git('diff', '-U3', '-w', parent, sha, '--', *files).split('\n'):
        if l.startswith('--- '):
            path = l[6:] if l.startswith('--- a/') else None
        elif l.startswith('@@') and path:
            h = l.split('@@')[-1].strip()
            if len(h) >= 8 and (path, h) not in out:
                out.append((path, h))
    return out


def pre_image(psha, fix_files, old_lines, contexts=()):
    """deterministic facts about the code at P's parent + excerpts of the fix's functions at P's parent"""
    pp = git('rev-parse', psha + '^1').strip()
    facts = []
    exists = {}
    for f in fix_files:
        exists[f] = subprocess.run(['git', '-C', J.git.__globals__['GIT'], 'cat-file', '-e', f'{pp}:{f}'],
                                   capture_output=True).returncode == 0
        facts.append(f"- {f}: {'existed' if exists[f] else 'did NOT exist'} at P's parent")
    p_removed = {norm(l) for l in git('show', '--format=', '-w', '-U0', psha).split('\n')
                 if l.startswith('-') and not l.startswith('---')}
    seen, hits, checked = set(), [], {True: 0, False: 0}
    for path, ln, who, who2, text, *_ in old_lines:
        t = text.strip()
        mine = who == 'P'
        if checked[mine] >= 25:
            continue
        if len(t) < 12 or t in seen or t.startswith(('import ', '}', '//', '*', '/*')):
            continue
        seen.add(t); checked[mine] += 1
        files = [x.split(':', 1)[-1] for x in git('grep', '-F', '-l', '-e', t, pp).split()]
        files = [x for x in files if not J.TEST.search(x)]
        if files and (path in files or len(files) <= 3):      # generic lines found in many files carry no signal
            hits.append((mine, path, ln, t, files[:3], norm(t) in p_removed))
    nm = sum(1 for h in hits if h[0])
    facts.append(f"- lines the proposed change last wrote: {nm} of {checked[True]} checked already existed (non-test code) at its parent")
    facts.append(f"- other old lines of the fix: {len(hits) - nm} of {checked[False]} checked already existed at the proposed change's parent")
    for mine, path, ln, t, where, moved in sorted(hits, key=lambda h: not h[0])[:12]:
        facts.append(f"  - {'(written by the proposed change) ' if mine else ''}{path}:{ln} `{t[:120]}` found in {', '.join(where)}"
                     + (' (the proposed change removed this line elsewhere: moved or copied)' if moved else ''))
    ex, n = [], 0
    for path, h in contexts:
        if not exists.get(path):
            continue
        body = git('show', f'{pp}:{path}').split('\n')
        i = next((k for k, l in enumerate(body) if h in l), None)
        if i is None:
            ex.append(f"{path}: `{h[:100]}` not found at P's parent (P added or renamed it)")
            continue
        part = f"{path} at P's parent, lines {i + 1}-{i + 30}:\n" + '\n'.join(body[i:i + 30])
        if n + len(part) > MAX_PRE:
            break
        ex.append(part); n += len(part)
    return '\n'.join(facts), '\n\n'.join(ex)


def evidence(fix, sha, parent, pick, variant=1):
    """-> (prompt text, P's full diff, the fix's code files). variant 2: other order, owners as dates only."""
    amap = ancestry_map(parent)
    psha = amap.get(pick)
    if not psha:
        return None, None, None
    meta = load_meta()
    fix_files = code_files(sha)
    fix_text = strip_text(f"{git('log', '-1', '--format=%s', sha).strip()}\n{(meta.get(fix, {}).get('body') or '')[:1500]}")
    fix_diff = git('diff', '-U3', '-w', parent, sha, '--', *fix_files)[:9000]
    L = line_map(sha, parent, pick, amap)
    if variant == 1:
        lm = '\n'.join(f"{p}:{n} [last written: {w1}; origin with moves: {w2}] {t.strip()[:140]}"
                       for p, n, w1, w2, t, *_ in L[:MAX_LINES])
    else:
        lm = '\n'.join(f"{p}:{n} [{d1}; with moves {d2}] {t.strip()[:140]}" for p, n, w1, w2, t, d1, d2 in L[:MAX_LINES])
    lm = lm or '(the fix only adds lines)'
    pshown, pfull = p_diff(psha, set(fix_files), [t for _, _, w, _, t, *_ in L if w == 'P'])
    psubj = strip_text(git('log', '-1', '--format=%s', psha).strip())
    pdate = git('log', '-1', '--format=%cs', psha).strip()
    pbody = strip_text((meta.get(pick, {}).get('body') or '')[:600])
    facts, excerpt = pre_image(psha, fix_files, L, fix_contexts(sha, parent, fix_files))
    parts = {
        'fix': f"# Fix\n{fix_text}\n\n## Fix diff\n```diff\n{fix_diff}\n```\n",
        'map': f"## Old lines the fix changes (blame at the fix's parent)\n{lm}\n",
        'p': f"# Proposed cause P: {psubj} (merged {pdate})\n{pbody}\n```diff\n{pshown}\n```\n",
        'pre': f"## Code at P's parent (facts from git)\n{facts}\n" + (f"\n```\n{excerpt}\n```\n" if excerpt else ''),
    }
    order = ('fix', 'map', 'p', 'pre') if variant == 1 else ('p', 'pre', 'fix', 'map')
    return '\n'.join(parts[k] for k in order), pfull, fix_files


def quote_ok(q, role, pfull, fix_files):
    """writer: an added line in a hunk of a fix file; trigger: an added/removed line anywhere in P's diff.
    The quote must have >= MIN_QUOTE chars or equal a whole normalized line."""
    q = norm(q)
    if not q:
        return False
    for path, hunk in J.hunks(pfull or ''):
        if role == 'writer' and path not in set(fix_files or ()):
            continue
        for l in hunk.split('\n'):
            if l.startswith(('+++', '---')) or l[:1] not in '+-':
                continue
            if role == 'writer' and l[:1] != '+':
                continue
            nl = norm(l)
            if q == nl or (len(q) >= MIN_QUOTE and q in nl):
                return True
    return False


def parse(raw, pfull, fix_files=()):
    obj = J.extract(raw or '', 'present_before_P')
    if not obj:
        return None
    obj['quote_ok'] = quote_ok(obj.get('quote'), obj.get('role'), pfull, fix_files)
    return {k: obj.get(k) for k in ('defect_repair', 'present_before_P', 'role', 'quote', 'confidence', 'quote_ok')}


def accepted(v):
    return bool(v) and v.get('defect_repair') is True and v.get('present_before_P') == 'no' and \
        v.get('role') in ('writer', 'trigger') and v.get('confidence') == 'high' and v.get('quote_ok')


def call(text, run=1):
    """PAID: one model call through the subscription CLI (run 1 sonnet, run 2 opus). Not used by --dry or tests."""
    if any(k.startswith('ANTHROPIC') for k in os.environ):
        raise SystemExit('ANTHROPIC_* env var set: subscription only, stop')
    os.makedirs('/tmp/llm-worker-empty', exist_ok=True)
    p = subprocess.run(['claude', '-p', '--model', MODELS[run], '--effort', 'medium', '--tools', '',
                        '--strict-mcp-config', '--setting-sources', '', '--no-session-persistence',
                        '--system-prompt', SYSTEM, '--output-format', 'json'],
                       input=text, capture_output=True, text=True, cwd='/tmp/llm-worker-empty', timeout=900)
    try:
        r = json.loads(p.stdout)
    except Exception:
        return '', 0.0
    return r.get('result', '') or '', r.get('total_cost_usd', 0) or 0


def verify(fix, sha, parent, pick, source, run=1):
    """PAID. -> row for results-v4-verify<run>-<src>-<set>.jsonl"""
    base = {'fix': fix, 'pick': pick, 'source': source, 'run': run, 'model': MODELS[run]}
    text, pfull, files = evidence(fix, sha, parent, pick, variant=run)
    if not text:
        return dict(base, note='not_ancestor', accepted=False, usd=0)
    raw, usd = call(text, run)
    v = parse(raw, pfull, files)
    if not v:
        return dict(base, note='unparsed', accepted=False, usd=usd, raw=raw[-1500:])
    return dict(base, **v, accepted=accepted(v), usd=usd, raw=raw[-2000:])


if __name__ == '__main__':
    if '--dry' in sys.argv:
        i = sys.argv.index('--dry')
        sha, pick = sys.argv[i + 1], sys.argv[i + 2]
        variant = int(sys.argv[i + 3]) if len(sys.argv) > i + 3 else 1
        parent = git('rev-parse', sha + '^1').strip()
        t, _, _ = evidence('dry', sha, parent, pick, variant)
        print(f'evidence chars: {len(t or "")} (system {len(SYSTEM)})\n' + (t or 'pick not in ancestry'))
