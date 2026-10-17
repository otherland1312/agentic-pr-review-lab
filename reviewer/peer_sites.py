"""s0 peer-site query for variant l2a (DETECT-DECISION 2.4). Code only, no model, $0.
For each non-test source hunk: an added line that declares a member of a family (union literal `| 'x'`, enum member,
object key, string literal in an array) whose UNCHANGED context lines in the same hunk have >= MIN_SIB members of the same
shape. The new name has 3+ characters and is not in run.IDENT_STOP. Then rg over the tree: files outside files.txt that contain
>= 2 sibling names as whole words and do not contain the new name. Non-test files first. Cap 8 families x 6 files; a family with more than MAX_HITS files lists no files.
Output = facts only (no verdict words). The mapper never sees this section (l2a reuses the l1 mapper output).
    python3 peer_sites.py <tree> <pubdir> [--min-sib N]   -> prints the section (stdout)"""
import os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
TESTFILE = re.compile(r'(\.test\.|\.spec\.|__tests__/|/test/|__fixtures__/|\.fixtures?\.|test-utils|/mocks?/|__mocks__/)')   # = run.py
NOREVIEW = re.compile(r'(^docs/|pnpm-lock\.yaml|package-lock\.json|yarn\.lock|__snapshots__/|\.snap$|CHANGELOG\.md$|\.(png|jpg|jpeg|gif|svg|ico|woff2?|ttf|pdf|zip)$)')
IDENT_STOP = set('if for while switch return function new await async typeof catch then map filter forEach push get set has join split '
                 'includes some every find reduce keys values entries toString parse stringify log error warn info debug expect it '
                 'describe test mock fn assign isArray from of resolve reject length slice concat replace trim constructor'.split())   # = run.py
HEADER = '## Peer sites (code facts; hints, may be incomplete)'
SHAPES = (   # (shape name, regex on the line without the diff marker; group 1 = member name)
    ('union literal', re.compile(r"""^\s*\|\s*['"]([^'"\s]{3,60})['"]\s*;?\s*$""")),
    ('enum member', re.compile(r"""^\s*([A-Za-z_][\w]{2,60})\s*=\s*(?:['"][^'"]*['"]|-?\d+)\s*,?\s*$""")),
    ('object key', re.compile(r"""^\s*['"]?([A-Za-z_$][\w$-]{2,60})['"]?\s*:\s*\S""")),
    ('array string', re.compile(r"""^\s*['"]([^'"\s]{3,60})['"]\s*,?\s*$""")),
)
CAP_FAM, CAP_FILES, CAP_SIB = 8, 6, 8
MAX_HITS = 40   # build choice (noise): a family with more matching files is too common to be a family; its files are not listed


def shape_of(line):
    for name, rx in SHAPES:
        m = rx.match(line)
        if m and m.group(1) not in IDENT_STOP:
            return name, m.group(1)
    return None


def families(hunks, min_sib=2):
    """hunks: list of dicts with id, file, text (the hunk patch as in /pr/hunks). Returns a list of families (dict)."""
    out, seen = [], set()
    for h in hunks:
        f = h['file']
        if TESTFILE.search(f) or NOREVIEW.search(f) or not re.search(r'\.(ts|vue|js)$', f):
            continue
        lines = h['text'].splitlines()[2:]   # skip '--- file' and the @@ line
        ctx = {}
        for l in lines:
            if l.startswith(' '):
                s = shape_of(l[1:])
                if s:
                    ctx.setdefault(s[0], []).append(s[1])
        for l in lines:
            if not l.startswith('+') or l.startswith('+++'):
                continue
            s = shape_of(l[1:])
            if not s:
                continue
            sib = [x for x in dict.fromkeys(ctx.get(s[0], [])) if x != s[1]]
            if len(sib) >= min_sib and (s[1], f) not in seen:
                seen.add((s[1], f))
                out.append({'new': s[1], 'shape': s[0], 'hunk': h['id'], 'file': f, 'siblings': sib[:CAP_SIB]})
    return out


def rg_files(tree, word):
    p = subprocess.run(['rg', '-l', '-F', '-w', '-g', '!**/node_modules/**', '-g', '!**/dist/**', '-g', '!*.map',
                        '-g', '*.ts', '-g', '*.vue', '-g', '*.js', '-e', word, tree], capture_output=True, text=True)
    return {x.replace(tree.rstrip('/') + '/', '') for x in p.stdout.split()}


def query(tree, hunks, changed, min_sib=2):
    """Returns (markdown section, number of lines)."""
    fams = families(hunks, min_sib)[:CAP_FAM]
    md = [HEADER, f'Rule: an added member whose unchanged neighbours in the same hunk have >= {min_sib} members of the same shape; '
          'files outside /pr/files.txt that contain >= 2 sibling names (whole words) and not the new name. Non-test files first.']
    if not fams:
        md.append('(no family found)')
    for fa in fams:
        cnt = {}
        for s in fa['siblings']:
            for f in rg_files(tree, s):
                cnt.setdefault(f, []).append(s)
        has_new = rg_files(tree, fa['new'])
        hits = [f for f, s in cnt.items() if len(s) >= 2 and f not in has_new and f not in changed]
        hits.sort(key=lambda f: (bool(TESTFILE.search(f)), -len(cnt[f]), f))
        md.append(f"### new {fa['shape']} `{fa['new']}` ({fa['hunk']}, {fa['file']}); siblings in the hunk: "
                  + ', '.join(f'`{s}`' for s in fa['siblings']) + f'. Files with >= 2 siblings and without `{fa["new"]}`: {len(hits)}'
                  + (f', first {CAP_FILES}' if len(hits) > CAP_FILES else ''))
        if len(hits) > MAX_HITS:
            md[-1] += f' (more than {MAX_HITS}: files not listed)'
            continue
        md += [f"- {f} (siblings: {', '.join(cnt[f])})" for f in hits[:CAP_FILES]]
    return '\n'.join(md), len(md)


def load_pub(pub):
    idx = open(f'{pub}/hunks/index.tsv').read().splitlines()[1:]
    hs = [{'id': l.split('\t')[0], 'file': l.split('\t')[1], 'text': open(f"{pub}/hunks/{l.split(chr(9))[0]}.patch").read()} for l in idx]
    changed = {l.split('\t')[-1] for l in open(f'{pub}/files.txt').read().splitlines() if l.count('\t') >= 2}
    return hs, changed


if __name__ == '__main__':
    a = sys.argv[1:]
    ms = int(a[a.index('--min-sib') + 1]) if '--min-sib' in a else 2
    hs, ch = load_pub(a[1])
    txt, n = query(a[0], hs, ch, ms)
    print(txt)
