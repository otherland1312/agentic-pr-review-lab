"""Candidate pool v2 (PLAN-attr-v2 step 3; git only, no LLM). All queries bounded to the fix's parent (no look-ahead);
PR numbers resolved via the parent's first-parent ancestry (no backport duplicates).
Sources:
  blame_del   blame of the lines the fix deleted/changed (relaxed file filter: also .md prompts, generator sources)
  blame_ctx   blame of +-5 context lines around every hunk on the old side (also covers add-only fixes)
  recent      the most recent PRs touching the fix's non-test files
  pickaxe     git log -S on rare identifiers from the fix hunks (present at fix^, in <= 5 files), 120 days before the fix
Pool = round-robin over sources, deduped, cap 10 (recency decides inside a source; the judge sees a shuffled order).
    python3 pool.py s1 <truthset>      truth-in-pool per source / union / capped, by era"""
import json, os, re, sys
from collections import OrderedDict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import git, ancestry_map, fix_commit, load_truth, PR_RE

SKIP = re.compile(r'(\.test\.|\.spec\.|__tests__/|/test/|/tests/|__snapshots__|CHANGELOG|pnpm-lock|\.snap$|\.svg$|/dist/|\.lock$)')
IDENT = re.compile(r'[A-Za-z_][A-Za-z0-9_]{7,}')
CAP = 10


def changed_files(sha):
    return [f for f in git('show', '--name-only', '--format=', sha).split() if not SKIP.search(f)]


def hunks_old(parent, sha, files):
    """[(path, old_start, old_len, deleted_line_numbers)]"""
    out, path = [], None
    for l in git('diff', '-U0', '-w', '-M', parent, sha, '--', *files).split('\n'):
        if l.startswith('--- '):
            path = l[6:] if l.startswith('--- a/') else None
        elif l.startswith('@@') and path:
            m = re.match(r'@@ -(\d+)(?:,(\d+))?', l)
            a, n = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            out.append((path, a, n))
    return out


def blame_prs(parent, path, ranges, amap):
    args = ['blame', '-w', '-M', '-C', '--line-porcelain']
    for a, b in ranges:
        args += ['-L', f'{max(1, a)},{b}']
    shas = re.findall(r'^([0-9a-f]{40}) \d+ \d+', git(*args, parent, '--', path), re.M)
    inv = {v: k for k, v in amap.items()}
    counts = OrderedDict()
    for s in shas:
        pr = inv.get(s)
        if pr:
            counts[pr] = counts.get(pr, 0) + 1
    return counts


def by_recency(prs, amap, parent):
    order = {s: i for i, s in enumerate(git('rev-list', '--first-parent', '-n', '3000', parent).split())}
    return sorted(prs, key=lambda p: order.get(amap.get(p), 10 ** 9))


def sources(fix):
    sha, parent = fix_commit(fix)
    if not sha:
        return None
    amap = ancestry_map(parent)
    files = changed_files(sha)
    if not files:
        return {}
    H = hunks_old(parent, sha, files)
    src = {}
    # blame of deleted/changed lines
    dl, ctx = {}, {}
    for path, a, n in H:
        if n > 0:
            dl.setdefault(path, []).append((a, a + n - 1))
        ctx.setdefault(path, []).append((a - 5, a + max(n, 1) + 4))
    acc = OrderedDict()
    for p, r in dl.items():
        for pr, c in blame_prs(parent, p, r, amap).items():
            acc[pr] = acc.get(pr, 0) + c
    src['blame_del'] = by_recency(list(acc), amap, parent)
    acc = OrderedDict()
    for p, r in ctx.items():
        for pr in blame_prs(parent, p, r, amap):
            acc[pr] = 1
    src['blame_ctx'] = by_recency(list(acc), amap, parent)
    rec = []
    for line in git('log', '--first-parent', '--format=%s', '-n', '30', parent, '--', *files).splitlines():
        m = PR_RE.search(line)
        if m and m.group(1) not in rec:
            rec.append(m.group(1))
    src['recent'] = rec[:8]
    # pickaxe on rare identifiers from the fix's changed lines
    diff = git('diff', '-U0', parent, sha, '--', *files)
    idents = OrderedDict()
    for l in diff.split('\n'):
        if l[:1] in '+-' and not l.startswith(('+++', '---')):
            for t in IDENT.findall(l):
                idents[t] = 1
    rare = []
    for t in list(idents)[:40]:
        n = len(git('grep', '-l', '-w', t, parent).splitlines())
        if 0 < n <= 5:
            rare.append(t)
        if len(rare) >= 6:
            break
    pk = []
    import datetime as _dt
    since = (_dt.datetime.fromisoformat(git('log', '-1', '--format=%cI', parent).strip()) - _dt.timedelta(days=120)).date().isoformat()  # relative to the fix, not to today
    for t in rare:
        for line in git('log', '--first-parent', f'--since={since}', '--format=%s', '-S', t, parent).splitlines():
            m = PR_RE.search(line)
            if m and m.group(1) not in pk:
                pk.append(m.group(1))
    src['pickaxe'] = by_recency(pk, amap, parent)[:8]
    for k in src:
        src[k] = [p for p in src[k] if p != fix]
    return src


def pool(src):
    out, i = [], 0
    names = ['blame_del', 'blame_ctx', 'recent', 'pickaxe']
    while len(out) < CAP and any(i < len(src.get(n, [])) for n in names):
        for n in names:
            L = src.get(n, [])
            if i < len(L) and L[i] not in out and len(out) < CAP:
                out.append(L[i])
        i += 1
    return out


if __name__ == '__main__':
    from concurrent.futures import ThreadPoolExecutor
    name = sys.argv[2]
    T = load_truth(name)
    fixes = sorted(T)
    with ThreadPoolExecutor(8) as ex:
        S = dict(zip(fixes, ex.map(sources, fixes)))
    json.dump(S, open(os.path.dirname(os.path.abspath(__file__)) + f'/pool-{name}.json', 'w'))
    def hit(f, L): return bool(set(L) & T[f]['truth'])
    era = lambda f: 'all'
    rows = {n: sum(hit(f, (S[f] or {}).get(n, [])) for f in fixes) for n in ('blame_del', 'blame_ctx', 'recent', 'pickaxe')}
    union = sum(hit(f, sum((S[f] or {}).values(), [])) for f in fixes)
    capped = sum(hit(f, pool(S[f] or {})) for f in fixes)
    avg = sum(len(pool(S[f] or {})) for f in fixes) / len(fixes)
    print(f"{name}: {len(fixes)} fixes | truth in pool per source: {rows} | union {union} | capped pool (<= {CAP}) {capped} | avg pool size {avg:.1f}")
    from harness import fix_commit as _fc
    yr = lambda f: git('log', '-1', '--format=%cs', _fc(f)[0])[:4]
    for y in sorted({yr(f) for f in fixes}):
        F = [f for f in fixes if yr(f) == y]
        print(f"   {y}: {len(F):3d} fixes | capped pool {sum(hit(f, pool(S[f] or {})) for f in F):3d} ({sum(hit(f, pool(S[f] or {})) for f in F) / len(F):.0%}) | blame_del {sum(hit(f, (S[f] or {}).get('blame_del', [])) for f in F) / len(F):.0%}")
