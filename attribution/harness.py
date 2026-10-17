"""Evaluation harness for attribution pipelines (ADJUDICATION.md protocol; PLAN-attr-v2 step 1).
- truth sets: rows {fix, named_pr, label} (label 'yes' = developer-named origin)
- stripping: PR numbers/links AND the developer's culprit sentence(s) are removed from all text a pipeline sees
- look-ahead control: every git query is bounded to the fix's parent; PR numbers are mapped to commits via the
  parent's first-parent ancestry (backport duplicates with the same PR number are ignored)
- scoring: right / wrong / none, primary = right - 2*wrong; clustered by shared origin; exact McNemar between methods
- baselines: strict SZZ, basic SZZ, recency (newest PR touching the fix's files before the fix)
    python3 harness.py baselines <truthset>       truthset: window61 | older
    python3 harness.py score <truthset> <results.jsonl> [<results2.jsonl>]"""
import json, math, os, re, subprocess, sys
from functools import lru_cache

GIT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/bench-work/n8n-history'
D = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-defect-backtest/data/'
P2 = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/'
SZZ = {str(r['pr']): r for f in ('szz_all.json', 'szz_older.json') if os.path.exists(D + f) for r in json.load(open(D + f))}
PR_RE = re.compile(r'\(#(\d+)\)\s*$')
CAUSAL = re.compile(r'(regress|introduc|caus|broke|broken|since|after|because of|due to|revert|follow-?up)', re.I)


@lru_cache(maxsize=1)
def load_meta():
    """PR number -> {title, body, mergedAt}: window cache + study B's older fix texts + fetched older candidates (step 1a).
    Earlier sources win on overlap, so window data is unchanged."""
    meta = {}
    for path in (P2 + 'v3/dataset-study/B/text_old.json', D + 'prmeta_older.json', D + 'prmeta.json'):
        if os.path.exists(path):
            for k, v in json.load(open(path)).items():
                meta[str(k)] = {'title': v.get('title', ''), 'body': v.get('body') or '', 'mergedAt': v.get('mergedAt')}
    return meta


def git(*a):
    return subprocess.run(['git', '-C', GIT, *a], capture_output=True, text=True, errors='replace').stdout


@lru_cache(maxsize=None)
def ancestry_map(parent_sha):
    """PR number -> commit, from the first-parent history of the fix's parent only (no look-ahead, no backports)."""
    out = {}
    for line in git('log', '--first-parent', '--format=%H %s', parent_sha).splitlines():
        sha, _, subj = line.partition(' ')
        m = PR_RE.search(subj)
        if m and m.group(1) not in out:
            out[m.group(1)] = sha
    return out


def strip_text(text, quotes=()):
    """Remove PR refs everywhere and drop sentences that carry the developer's culprit statement."""
    text = text or ''
    sents = re.split(r'(?<=[.!?\n])\s+', text)
    keep = []
    for s in sents:
        if any(q and q[:60].lower() in s.lower() for q in quotes):
            continue
        if CAUSAL.search(s):  # protocol: drop every causal sentence, with or without a PR reference
            continue
        keep.append(s)
    return re.sub(r'(https?://github\.com/n8n-io/n8n/(pull|issues)/\d+)|#\d{3,6}|\b(PR|pr|pull request)\s+\d{4,6}\b', '#…', ' '.join(keep))


def load_truth(name):
    """-> {fix: {'truth': set(prs), 'quotes': [..]}}"""
    rows = []
    if name == 'window61':
        rows = [d for d in json.load(open(P2 + 'devrefs/devrefs.json')) if d['label'] == 'yes' and d['named_in_window']]
    elif name == 'window86':
        # ADJUDICATION-DESIGN fix 1: all developer-named pairs of window fixes, incl. the 25 whose origin predates the window
        rows = [d for d in json.load(open(P2 + 'devrefs/devrefs.json')) if d['label'] == 'yes']
    elif name == 'window-oldorigin':
        rows = [d for d in json.load(open(P2 + 'devrefs/devrefs.json')) if d['label'] == 'yes' and not d['named_in_window']]
    elif name in ('older', 'older-T1'):
        # adjudicated merge of studies A + B (dataset-study/ADJUDICATED-DATASET.md; merge/merged.json), non-product pairs excluded
        rows = [dict(d, label='yes') for d in json.load(open(P2 + 'v3/dataset-study/merge/merged.json'))
                if 'non_product' not in d['flags'] and (name == 'older' or d['tier'] == 'T1')]
    out = {}
    for d in rows:
        f = str(d['fix'])
        out.setdefault(f, {'truth': set(), 'quotes': []})
        out[f]['truth'].add(str(d['named_pr']))
        out[f]['quotes'].append(d.get('quote') or '')
    return out


def fix_commit(fix):
    if fix in SZZ:
        return SZZ[fix]['sha'], SZZ[fix]['parent']
    for line in git('log', '--first-parent', '--format=%H %P %s', 'master', f'--grep=(#{fix})').splitlines():
        sha, parent = line.split()[:2]
        if line.rstrip().endswith(f'(#{fix})'):
            return sha, parent
    return None, None


# ---------- baselines (no LLM) ----------
def recency(fix):
    sha, parent = fix_commit(fix)
    if not sha:
        return None
    files = [f for f in git('show', '--name-only', '--format=', sha).split() if not re.search(r'(\.test\.|\.spec\.|__tests__/|CHANGELOG|pnpm-lock)', f)]
    if not files:
        return None
    import datetime as _dt
    since = (_dt.datetime.fromisoformat(git('log', '-1', '--format=%cI', parent).strip()) - _dt.timedelta(days=120)).date().isoformat()
    for line in git('log', '--first-parent', f'--since={since}', '--format=%s', parent, '--', *files).splitlines():  # protocol: 120 days before the fix
        m = PR_RE.search(line)
        if m:
            return m.group(1)
    return None


def baselines(name):
    T = load_truth(name)
    res = {'strict SZZ': {}, 'basic SZZ (single candidate only)': {}, 'recency': {}}
    for f in T:
        r = SZZ.get(f)
        res['strict SZZ'][f] = (r['strict'][0] if r and len(r['strict']) == 1 else None) if r else None
        res['basic SZZ (single candidate only)'][f] = (list(r['intro'])[0] if r and len(r['intro']) == 1 else None) if r else None
        res['recency'][f] = recency(f)
    return T, res


# ---------- scoring ----------
def clusters(T):
    """fixes sharing an origin form one cluster (scored by majority)"""
    parent = {f: f for f in T}
    def root(x):
        while parent[x] != x:
            x = parent[x]
        return x
    by_origin = {}
    for f, t in T.items():
        for o in t['truth']:
            if o in by_origin:
                parent[root(f)] = root(by_origin[o])
            else:
                by_origin[o] = f
    cl = {}
    for f in T:
        cl.setdefault(root(f), []).append(f)
    return list(cl.values())


def outcome(pred, truth):
    if not pred:
        return 'none'
    return 'right' if pred in truth else 'wrong'


def score(T, preds, label):
    oc = {f: outcome(preds.get(f), T[f]['truth']) for f in T}
    r, w, n = (sum(v == k for v in oc.values()) for k in ('right', 'wrong', 'none'))
    cl = clusters(T)
    clr = sum(2 * sum(oc[f] == 'right' for f in c) > len(c) for c in cl)  # deterministic: strict majority of the cluster is right
    print(f"{label:38s} right {r:3d}  wrong {w:3d}  none {n:3d}  | right-2*wrong {r - 2 * w:+4d} | precision {r / max(1, r + w):.2f} | clusters right {clr}/{len(cl)}")
    return oc


def mcnemar(oc1, oc2):
    b = sum(oc1[f] == 'right' and oc2[f] != 'right' for f in oc1)
    c = sum(oc1[f] != 'right' and oc2[f] == 'right' for f in oc1)
    n = b + c
    p = sum(math.comb(n, k) for k in range(0, min(b, c) + 1)) / 2 ** n * 2 if n else 1.0
    print(f"McNemar (right vs not): only first right {b}, only second right {c}, exact two-sided p = {min(1.0, p):.3f}")


def load_results(path):
    preds = {}
    for l in open(path):
        r = json.loads(l)
        preds[r['fix']] = r.get('origin')
    return preds


if __name__ == '__main__':
    cmd, name = sys.argv[1], sys.argv[2]
    if cmd == 'baselines':
        T, res = baselines(name)
        print(f"truth set {name}: {len(T)} fixes, {len(clusters(T))} origin clusters")
        for k, p in res.items():
            score(T, p, k)
    elif cmd == 'score':
        T = load_truth(name)
        ocs = [score(T, load_results(p), os.path.basename(p)) for p in sys.argv[3:]]
        if len(ocs) == 2:
            mcnemar(*ocs)
