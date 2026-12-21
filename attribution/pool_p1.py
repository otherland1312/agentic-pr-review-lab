"""P1 (ADJUDICATION-DESIGN): git-only recall sources for causes outside the fix's files. No LLM.
All queries bounded to the fix's parent; PRs via the parent's first-parent ancestry.
New sources (in addition to pool.py's four):
  dir_hist   PRs touching the directories of the fix's files (path depth 4), newest first, up to 300
  imports    PRs (last 300 first-parent commits) touching files the fix's files import (relative and in-repo package imports)
             or files that import them
  deps       PRs touching package.json of the fix's package(s) or pnpm-lock.yaml within 120 days before the fix
  log_L      PRs in the line history (`git log -L :func:file`) of the functions the fix changed
    python3 pool_p1.py <truthset>     recall on the current pool's misses and overall, per source and union, with set sizes"""
import datetime as dt, json, os, re, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import git, ancestry_map, fix_commit, load_truth, PR_RE
from pool import sources, pool, changed_files

TEST = re.compile(r'(\.test\.|\.spec\.|__tests__/)')
IMPORT = re.compile(r"""(?:from|import|require\()\s*['"]([^'"]+)['"]""")


def prs_from_log(args):
    out = []
    for line in git('log', '--first-parent', '--format=%s', *args).splitlines():
        m = PR_RE.search(line)
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out


def pkg_root(path):
    parts = path.split('/')
    if parts[0] != 'packages':
        return None
    if len(parts) > 2 and parts[1] in ('@n8n', 'frontend'):
        return '/'.join(parts[:3]) if not (parts[1] == 'frontend' and parts[2] == '@n8n') else '/'.join(parts[:4])
    return '/'.join(parts[:2])


def resolve(base_file, spec, parent, pkg_names):
    if spec.startswith('.'):
        d = os.path.normpath(os.path.join(os.path.dirname(base_file), spec))
        for ext in ('', '.ts', '.vue', '.js', '/index.ts', '/index.js'):
            if git('cat-file', '-t', f'{parent}:{d}{ext}').strip() == 'blob':
                return d + ext
        return None
    for name, root in pkg_names.items():
        if spec == name or spec.startswith(name + '/'):
            return root   # in-repo package: use its root directory
    return None


def new_sources(fix):
    sha, parent = fix_commit(fix)
    files = [f for f in changed_files(sha) if not TEST.search(f)] or changed_files(sha)
    if not files:
        return {}
    src = {}
    dirs = sorted({'/'.join(f.split('/')[:4]) for f in files})
    src['dir_hist'] = [p for p in prs_from_log(['-n', '1500', parent, '--', *dirs]) if p != fix][:300]
    # import graph at the parent
    pkg_names = {}
    for pj in git('ls-tree', '-r', '--name-only', parent, '--', 'packages').splitlines():
        if pj.endswith('/package.json') and pj.count('/') <= 4 and 'node_modules' not in pj:
            try:
                pkg_names[json.loads(git('show', f'{parent}:{pj}'))['name']] = os.path.dirname(pj)
            except Exception:
                pass
    neigh = set()
    for f in files[:6]:
        body = git('show', f'{parent}:{f}')
        for spec in IMPORT.findall(body)[:60]:
            r = resolve(f, spec, parent, pkg_names)
            if r and r not in files:
                neigh.add(r)
        stem = os.path.splitext(os.path.basename(f))[0]
        if len(stem) >= 5 and stem != 'index':
            for hit in git('grep', '-l', '-F', f'/{stem}', parent, '--', os.path.dirname(f).split('/src')[0] or '.').splitlines()[:40]:
                path = hit.split(':', 1)[1] if ':' in hit else hit
                if path not in files and not TEST.search(path):
                    neigh.add(path)
    src['imports'] = [p for p in prs_from_log(['-n', '300', parent, '--', *sorted(neigh)[:80]]) if p != fix][:60] if neigh else []
    # dependency / lockfile changes in the 120 days before the fix
    since = (dt.datetime.fromisoformat(git('log', '-1', '--format=%cI', parent).strip()) - dt.timedelta(days=120)).date().isoformat()
    pkgs = sorted({pkg_root(f) for f in files if pkg_root(f)})
    src['deps'] = [p for p in prs_from_log([f'--since={since}', parent, '--', 'pnpm-lock.yaml', *[f'{p}/package.json' for p in pkgs]]) if p != fix][:60]
    # line history of the changed functions
    funcs = set()
    for h in git('diff', '-U0', parent, sha, '--', *files).split('\n'):
        m = re.match(r'@@[^@]*@@\s*(?:export\s+)?(?:async\s+)?(?:function\s+)?([A-Za-z_$][\w$]{3,})\s*[(<=:]', h)
        if m:
            funcs.add(m.group(1))
    lh = []
    for f in files[:4]:
        for fn in sorted(funcs)[:6]:
            for p in prs_from_log(['-L', f':{fn}:{f}', '--no-patch', parent]):
                if p not in lh and p != fix:
                    lh.append(p)
    src['log_L'] = lh[:60]
    return src


if __name__ == '__main__':
    from concurrent.futures import ThreadPoolExecutor
    name = sys.argv[1]
    T = load_truth(name)
    fixes = sorted(T)
    def both(f):
        try:
            return f, sources(f) or {}, new_sources(f)
        except Exception as e:
            return f, {}, {'error': str(e)}
    with ThreadPoolExecutor(8) as ex:
        R = list(ex.map(both, fixes))
    json.dump({f: {'old': o, 'new': n} for f, o, n in R}, open(os.path.dirname(os.path.abspath(__file__)) + f'/pool-p1-{name}.json', 'w'))
    hit = lambda f, L: bool(set(L) & T[f]['truth'])
    miss = [f for f, o, n in R if not hit(f, pool(o))]
    print(f"{name}: {len(fixes)} fixes | current capped pool misses {len(miss)}")
    for s in ('dir_hist', 'imports', 'deps', 'log_L'):
        rec = [f for f, o, n in R if f in miss and hit(f, n.get(s, []))]
        sizes = [len(n.get(s, [])) for f, o, n in R]
        print(f"  {s:9s} recovers {len(rec):3d} of {len(miss)} misses | overall truth-in-source {sum(hit(f, n.get(s, [])) for f, o, n in R):3d} | median size {statistics.median(sizes):.0f}")
    for cap in (50, 170, 300):
        rec = [f for f, o, n in R if f in miss and hit(f, n.get('dir_hist', [])[:cap])]
        print(f"  dir_hist top-{cap:3d}: recovers {len(rec)} of {len(miss)}")
    U = {f: set(sum(o.values(), [])) | set(sum((n.get(s, []) for s in ('dir_hist', 'imports', 'deps', 'log_L')), [])) for f, o, n in R}
    print(f"  UNION old+new: recovers {sum(hit(f, U[f]) for f in miss)} of {len(miss)} misses | overall {sum(hit(f, U[f]) for f in fixes)}/{len(fixes)} | median union size {statistics.median(len(U[f]) for f in fixes):.0f}")
    print(f"  unreachable even by the union: {sorted(f for f in miss if not hit(f, U[f]))}")
