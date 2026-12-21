"""FA-METHOD section 5, step 4: oracle check by code ($0, no model).
The verifier's `oracle_quote` must exist verbatim (whitespace normalised) at `oracle_location` in one of:
  - /base: code, type, doc or existing test of the parent tree;
  - pr.md (PR title + description as the verifier got it);
  - /repo: a file that the PR did not add, on lines that the PR did not add, and the same text is also in the /base file.
A quote found only in new PR lines, or only in the verifier's own test, fails the check.
    python3 fa_oracle.py check <pr> <quote> <location> [--diff diff.patch] [--prmd pr.md]"""
import os, re, sys

MIN_CHARS = 20          # a shorter quote matches too easily ("return true")
LINE_WINDOW = 20        # agents give approximate line numbers; the match must touch [line-W, line+W]
MAX_FILE = 4_000_000


def norm(s):
    return re.sub(r'\s+', ' ', s or '').strip()


def added_lines(diff_text):
    """Parse a unified diff (git show). Returns (added: {path: set(new-file line numbers)}, new_files: set(paths))."""
    added, new_files = {}, set()
    path, ln, in_hunk = None, 0, False
    for line in (diff_text or '').splitlines():
        if line.startswith('diff --git '):
            path, in_hunk = None, False
            m = re.match(r'diff --git a/(.+?) b/(.+)$', line)
            if m:
                path = m.group(2)
            continue
        if not in_hunk and line.startswith('new file mode'):
            if path:
                new_files.add(path)
            continue
        if not in_hunk and line.startswith('+++ '):
            t = line[4:].strip()
            path = None if t == '/dev/null' else re.sub(r'^b/', '', t)
            continue
        if not in_hunk and line.startswith('--- '):
            continue
        m = re.match(r'@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@', line)
        if m:
            ln, in_hunk = int(m.group(1)), True
            continue
        if not in_hunk or path is None:
            continue
        if line.startswith('+'):
            added.setdefault(path, set()).add(ln)
            ln += 1
        elif line.startswith('-'):
            pass
        elif line.startswith('\\'):
            pass
        else:
            ln += 1
    return added, new_files


def find_spans(text, quote):
    """All occurrences of the normalised quote in the normalised text, as sets of 1-based line numbers."""
    q = norm(quote)
    if not q:
        return []
    buf, owner = [], []
    for i, raw in enumerate(text.splitlines(), 1):
        t = norm(raw)
        if not t:
            continue
        if buf:
            buf.append(' ')
            owner.append(i)
        buf.append(t)
        owner.extend([i] * len(t))
    s = ''.join(buf)
    out, start = [], 0
    while True:
        k = s.find(q, start)
        if k < 0:
            break
        out.append(set(owner[k:k + len(q)]))
        start = k + 1
    return out


def parse_location(loc):
    """Returns (kind, path, line): kind in pr.md | base | repo | rel | bad."""
    loc = str(loc or '').strip().strip('`')
    if loc in ('pr.md', '/pr/pr.md', 'pr'):
        return 'pr.md', None, None
    m = re.match(r'^(.+?)(?::(\d+)(?:-\d+)?)?(?::\d+)?$', loc)
    if not m:
        return 'bad', None, None
    path, line = m.group(1), int(m.group(2)) if m.group(2) else None
    if '..' in path.split('/'):
        return 'bad', None, None
    for side in ('base', 'repo'):
        if path.startswith(f'/{side}/'):
            return side, path[len(side) + 2:], line
    if path.startswith('/'):
        return 'bad', None, None
    return 'rel', path, line


def _read(tree, path):
    """D6: the real path must stay inside the real tree (no symlinked directory to outside)."""
    p = os.path.join(tree, path)
    rt = os.path.realpath(tree)
    if not os.path.realpath(p).startswith(rt + '/'):
        return None
    if not os.path.isfile(p) or os.path.islink(p) or os.path.getsize(p) > MAX_FILE:
        return None
    return open(p, errors='replace').read()


def _near(span, line):
    return line is None or any(abs(x - line) <= LINE_WINDOW for x in span)


def check(quote, location, repo_tree, base_tree, prmd_text, diff_text, own_test_texts=None, tracked=None):
    """Returns dict(ok, where, why, in_own_test, line_checked). own_test_texts: {relpath: text} of ALL files the verifier wrote.
    tracked: {'base': set, 'repo': set} of files tracked at the parent / merge commit (D6); None skips this check (unit tests only)."""
    q = norm(quote)
    own = own_test_texts or {}
    in_own = any(find_spans(t, q) for t in own.values()) if q else False
    res = {'ok': False, 'where': None, 'why': None, 'in_own_test': in_own, 'quote_chars': len(q), 'location': location}
    if len(q) < MIN_CHARS:
        res['why'] = f'quote shorter than {MIN_CHARS} characters'
        return res
    kind, path, line = parse_location(location)
    res['line_checked'] = line is not None
    if kind == 'bad':
        res['why'] = 'location cannot be parsed or leaves the trees'
        return res
    if kind == 'pr.md':
        if find_spans(prmd_text or '', q):
            res.update(ok=True, where='pr.md')
        else:
            res['why'] = 'quote not found in pr.md'
        return res
    if line is None:   # D5: the spec needs path:line
        res['why'] = 'location needs path:line'
        return res
    if path in own or any(path == p or path.endswith('/' + p) for p in own):
        res['why'] = "location is the verifier's own test file"
        return res
    added, new_files = added_lines(diff_text)
    sides = [kind] if kind in ('base', 'repo') else ['base', 'repo']
    whys = []
    for side in sides:
        if tracked is not None and path not in tracked.get(side, set()):
            whys.append(f'/{side}: file not tracked at that commit')
            continue
        if side == 'base':
            t = _read(base_tree, path)
            if t is None:
                whys.append('/base: file not found')
                continue
            sp = find_spans(t, q)
            if any(_near(s, line) for s in sp):
                res.update(ok=True, where=f'/base/{path}', why=None)
                return res
            whys.append('/base: quote not near the cited line' if sp else '/base: quote not in file')
        else:
            t = _read(repo_tree, path)
            if t is None:
                whys.append('/repo: file not found')
                continue
            if path in new_files:
                whys.append('/repo: file was added by the PR')
                continue
            sp = find_spans(t, q)
            if not sp:
                whys.append('/repo: quote not in file')
                continue
            add = added.get(path, set())
            old = [s for s in sp if not (s & add)]
            if not old:
                whys.append('/repo: quote only in lines that the PR added')
                continue
            if not any(_near(s, line) for s in old):
                whys.append('/repo: quote not near the cited line')
                continue
            bt = _read(base_tree, path) if tracked is None or path in tracked.get('base', set()) else None
            if bt is None or not find_spans(bt, q):
                whys.append('/repo: quote not in the /base version of the file')
                continue
            res.update(ok=True, where=f'/repo/{path}', why=None)
            return res
    res['why'] = '; '.join(whys)
    if in_own:
        res['why'] += "; quote is in the verifier's own test"
    return res


if __name__ == '__main__':
    import argparse
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['check'])
    ap.add_argument('pr'); ap.add_argument('quote'); ap.add_argument('location')
    ap.add_argument('--diff', required=True); ap.add_argument('--prmd', required=True)
    ap.add_argument('--mx', default=os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/ci-work/mx/')
    a = ap.parse_args()
    import json
    print(json.dumps(check(a.quote, a.location, f'{a.mx}{a.pr}/repo', f'{a.mx}{a.pr}/base', open(a.prmd).read(), open(a.diff).read()), indent=1))
