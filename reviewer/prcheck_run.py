"""Agent PR check (MAS): our l1 multi-agent reviewer on one live n8n PR. New ops script, 2026-10-15. Called by n8n/mas-service.
It imports run.py unchanged and patches it at runtime only (same pattern as run_detect.py and fa_slice.py):
  R.SB.MX                           ci-work/prcheck/mx/ (NEW tree dir; prep uses C=ci-work/prcheck: own pnpm-store, own turbo-cache)
  R.git                             ci-work/prcheck-git (NEW bare repo; its object store uses n8n-history as an alternate, read only)
  R.pr_text                         title + body from the GitHub API (read only), not from prmeta.json
  R.DEV, R.ALLOWED, R.SPL['sha']    the PR key "<pr>-<sha8>" and its single-parent commit (merge ref tree, parent = base)
  R.OUT                             prcheck-out/l1/  (NEW; outside every out-* glob; never out-detect-*, out-l1-* or step-5 dirs)
  R.S0D                             prcheck-out/s0/  (NEW); FA output: prcheck-out/fa/ (outside the fa-out/[0-9]* globs)
  R.lenses_for                      l1 skeleton = GEN-1, GEN-2, L-contracts, L-logic (as run_detect.py; GEN-fill still runs)
  R.MAX_REFUTE 16, R.PR_CAP_USD 40  ($40 cap per PR, reserve-based as in run.py; agent budgets as evaluated: $6 each)
  R.E.run_job                       dedup: refused after QUOTA_STOP or above the cap ($2 reserve); its cost is stored as agents/dedup-*.json
  R.v1b_candidates                  None
Usage guard (stops before the subscription's weekly limit): no new work at W >= 0.88 before 15 Oct 19:00, W >= 0.78 after it. W = max(newest reading W,
operator W) until that reading's W_resetsAt (an operator W never lowers W); a reading older than 30 min needs an operator W.
During a run, a guard thread sets R.QUOTA_STOP when W reaches the limit. No ANTHROPIC_* key, token or base URL may be set.
Commands (PAID only with --go; without --go everything is $0: GitHub GET, git fetch, local prep, S0 tests, plan):
    python3 prcheck_run.py check                                   -> $0: imports, dirs, quota gate, hash files untouched
    python3 prcheck_run.py prepare <pr>                            -> $0: fetch, single-parent commit, prep.sh (patched paths)
    python3 prcheck_run.py review <pr> [--go] [--w-now W] [--result F]   -> without --go: prepare + S0 + plan; with --go: l1 run
    python3 prcheck_run.py result <key>                            -> top-3 ranked alerts as JSON ($0); key = <pr>-<sha8>
    python3 prcheck_run.py reproduce <key> <rank> [--go] [--w-now W] [--result F]   -> FA verifier + harness replay
    python3 prcheck_run.py review <pr> --reviewer l3.1 [--go] [--w-now W] [--result F]   -> l3.1 (prcheck_l3v1.py): without
                                                                   --go prepare + S0 + P0 plan ($0); with --go the l3.1 run, cap $14
                                   [--ticket auto | --ticket-file F]  optional ticket context (l3.1 only): auto = public GitHub
                                                                   issues that the PR body closes; F = pasted ticket text. Added to pr.md.
    python3 prcheck_run.py result <key> --reviewer l3.1           -> $0: test-backed top alerts (with test code) + untested list
Rules: never posts to GitHub; GitHub calls are unauthenticated GETs. Only open PRs and PRs merged on or after 2026-10-04 are
allowed; PRs in an evaluation set are refused too, with the same message."""
import glob, hashlib, json, os, re, subprocess, sys, threading, time, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
ROOT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/v3/'
CI_WORK = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/ci-work/'
HIST = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/bench-work/n8n-history'
GITDIR = CI_WORK + 'prcheck-git'
PREP_C = CI_WORK + 'prcheck'         # prep C: trees, pnpm-store, turbo-cache of prcheck only (the only rw mount of prep)
MXP = PREP_C + '/mx/'
PCO = HERE + 'prcheck-out/'
OUT, S0P, FAP = PCO + 'l1/', PCO + 's0/', PCO + 'fa/'
CUTOFF = '2026-10-04T00:00:00Z'      # merged PRs before it are refused (evaluation data ends before it)
REFUSED = 'refused: only open PRs and PRs merged on or after 2026-10-04 that are in no evaluation set are allowed'
ENV_BAN = re.compile(r'^ANTHROPIC_.*(KEY|TOKEN|BASE_URL|AUTH)')
GH = 'https://api.github.com/repos/n8n-io/n8n'
REMOTE = 'https://github.com/n8n-io/n8n.git'
ROLES = ('GEN-1', 'GEN-2', 'L-contracts', 'L-logic')
CAP_USD, MAX_REFUTE, FA_USD, DEDUP_RESERVE = 40.0, 16, 6.0, 2.0
REVIEWERS = ('l1', 'l3.1')   # l3.1: prcheck_l3v1.py (new 2026-10-27); default l1 as before
Q_MAX_AGE = 1800
SWITCH = time.mktime((2026, 10, 15, 19, 0, 0, 0, 0, -1))   # Thu 15 Oct 19:00 local time (Europe/Berlin)
W_BEFORE, W_AFTER = 1.0, 0.78   # usage stop lines, set by the operator
PREP_LINE = 'G=$PROJECT_ROOT/bench-work/n8n-history; C=$PROJECT_ROOT/ci-work; W=$C/mx'
sys.path.insert(0, HERE)
import quota as Q   # noqa: E402  (light: stdlib only)

STATE = {'stop': None, 'done': False}


def env_check():
    """F2: subscription only. Refuse if an API key, auth token or base URL for Anthropic is set (names only; values never read)."""
    bad = sorted(k for k in os.environ if ENV_BAN.match(k))
    if bad:
        raise SystemExit(f'refused: environment sets {", ".join(bad)} (subscription only; unset them)')


def jload(p, default=None):
    try:
        return json.load(open(p)) if os.path.exists(p) else default
    except json.JSONDecodeError:
        return default


def jdump(o, p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    t = f'{p}.tmp{os.getpid()}'
    with open(t, 'w') as fh:
        json.dump(o, fh, indent=1)
    os.replace(t, p)


# ---------------- quota gate ----------------
def gate(w_now=None, running=False, now=None):
    """Returns (ok, why, info). Before a start: a reading older than 30 min needs w_now. During a run (running=True) an old
    reading does not stop the run (agents write transcripts only when they end); only W and the status stop it."""
    now = time.time() if now is None else now
    q = Q.newest()
    age = None if q is None else int(now - q['mtime'])
    fresh = q is not None and age <= Q_MAX_AGE
    lim = W_BEFORE if now < SWITCH else W_AFTER
    reset = q and q.get('W_resetsAt')
    known = q is not None and (reset is None or now < float(reset))   # the reading's W holds until its weekly reset
    info = {'age_s': age, 'reading_W': q and q.get('W'), 'reading_H': q and q.get('H'), 'status': q and q.get('status'),
            'W_resetsAt': reset, 'operator_W': w_now, 'limit_W': lim}
    if not fresh and w_now is None and not (running and q):
        return False, f'quota reading too old ({age} s > {Q_MAX_AGE} s); give operatorW from /usage', info
    if (fresh or running) and q and q.get('status') not in ('allowed', 'allowed_warning'):   # allowed_warning: a provider warning, not a block
        return False, f"quota status {q.get('status')}", info
    w = max((q.get('W') or 0) if known else 0, w_now or 0)   # F1: an operator W never lowers a known W
    info['W'] = w
    if w >= lim:
        return False, f'W {w:.2f} >= {lim} (usage guard)', info
    return True, f'W {w:.2f} < {lim}', info


# ---------------- PR set guard ----------------
def eval_prs():
    """Every PR id of the evaluation sets (membership test only; nothing is printed). A PR in a set is refused."""
    out = set()

    def add(v):
        if isinstance(v, dict):
            for k, x in v.items():
                if k in ('pr', 'host') and isinstance(x, (str, int)):
                    out.add(str(x))
                elif k == 'sha' and isinstance(x, dict):
                    out.update(str(y) for y in x)
                else:
                    add(x)
        elif isinstance(v, list):
            for x in v:
                if isinstance(x, (str, int)) and str(x).isdigit():
                    out.add(str(x))
                else:
                    add(x)
    for p in (HERE + 'splits.json', ROOT + 'reviewer-dev/sets.json', HERE + 'refuter-test.json', HERE + 'detect-draw.json'):
        add(jload(p) or {})
    return out | eval_prs_later()


def eval_prs_later():
    """2026-10-27: the later evaluation sets (set 1 newset-run, set 2 newset2-run-v1, h2h/cubic h2h-run, idea checks, cubic
    data). PR ids only (bug PRs, fix PRs, order, removed); no other field is read."""
    out = set()
    for f in ('newset-run/newset-set.json', 'newset2-run-v1/newset-set.json', 'h2h-run/newset-set.json'):
        s = jload(HERE + f) or {}
        out |= {str(x) for x in list(s.get('bugs') or {}) + list(s.get('fix_sha') or {}) + list(s.get('order') or [])}
        out |= {str(c.get('pr') if isinstance(c, dict) else c) for c in (s.get('clean') or []) + (s.get('removed') or [])}
        out |= {str(f) for b in (s.get('bugs') or {}).values() if isinstance(b, dict) for f in b.get('fixes') or []}
    out |= {str(x.get('pr') if isinstance(x, dict) else x) for x in (jload(HERE + 'idea-check/REPORT.json') or {}).get('prs') or []}
    for f in ('newset4/SET.json', 'newset4/SET-before-removal.json', 'newset5/SET.json', 'newset5/SET-before-removal.json'):
        for b in (jload(ROOT + f) or {}).get('bugs') or []:   # 2026-12-22: set 4 and set 5 (bug PR and fix PRs only)
            out |= {str(x) for x in [b.get('bug_pr'), *(b.get('fix_prs') or [])] if x is not None}
    for d in glob.glob(HERE + 'ideacheck-v2/out-l3-*/*/'):
        out.add(os.path.basename(d.rstrip('/')))
    out |= {os.path.basename(f)[:-5] for f in glob.glob(ROOT + 'reviewer-eval/cubic-data/*.json')}
    return {x for x in out if x.isdigit()}


# ---------------- GitHub + git (read only) ----------------
def gh_get(path):
    req = urllib.request.Request(GH + path, headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'agent-pr-check-mas'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def g(*a, check=True, env=None):
    p = subprocess.run(['git', '-C', GITDIR, *a], capture_output=True, text=True, env=env)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(a[:3])}: {p.stderr.strip()[-300:]}")
    return p.stdout.strip()


def ensure_git():
    if os.path.exists(f'{GITDIR}/HEAD'):
        return
    subprocess.run(['git', 'init', '--bare', '-q', GITDIR], check=True)
    with open(f'{GITDIR}/objects/info/alternates', 'w') as fh:   # read-only use of the history objects
        fh.write(HIST + '/.git/objects\n')
    g('remote', 'add', 'origin', REMOTE)


def fetch_pr(pr, meta=None):
    """Returns meta with 'sha' = a single-parent commit: tree of GitHub's merge commit, parent = its first parent (the base).
    Open PR: refs/pull/<pr>/merge. Merged PR: merge_commit_sha (squash commit on master)."""
    pr = str(int(pr))
    p = meta or gh_get(f'/pulls/{pr}')
    if p.get('merged_at') and p['merged_at'] < CUTOFF:   # F6: first the date rule, then the set rule, with the same message
        raise SystemExit(f'{pr}: {REFUSED}')
    if pr in eval_prs():
        raise SystemExit(f'{pr}: {REFUSED}')
    ensure_git()
    ref = f'refs/prcheck/{pr}/merge'
    if p.get('merged_at'):
        g('fetch', '-q', '--no-tags', 'origin', p['merge_commit_sha'])
        g('update-ref', ref, p['merge_commit_sha'])
    elif p.get('state') == 'open':
        source = 'merge-ref'
        try:
            g('fetch', '-q', '--no-tags', 'origin', f'+refs/pull/{pr}/merge:{ref}')
        except RuntimeError:   # no merge ref (conflicts, or GitHub did not compute it): PR head on its merge base
            source = 'head-on-merge-base'
            base_ref = (p.get('base') or {}).get('ref') or 'master'
            g('fetch', '-q', '--no-tags', 'origin', f'+refs/pull/{pr}/head:refs/prcheck/{pr}/head',
              f'+refs/heads/{base_ref}:refs/prcheck/{pr}/base')
            mb = g('merge-base', f'refs/prcheck/{pr}/head', f'refs/prcheck/{pr}/base')
            g('update-ref', ref, mb)   # replaced below by the one-parent commit
    else:
        raise SystemExit(f'{pr}: closed and not merged; refused')
    if p.get('merged_at'):
        source = 'merge-commit'
        par = g('rev-list', '--parents', '-n', '1', p['merge_commit_sha']).split()[1:]
        n = len(g('diff', '--name-only', '-M', par[0], p['merge_commit_sha']).splitlines()) if par else -1
        if len(par) != 1 or n != p.get('changed_files'):   # F11: e.g. a rebase merge (the parent is a PR commit, not the base)
            raise SystemExit(f"{pr}: refused: the merge commit does not show the PR diff ({n} files, GitHub {p.get('changed_files')})")
    if source == 'head-on-merge-base':
        m = g('rev-parse', f'refs/prcheck/{pr}/head')
        parents = [g('rev-parse', ref), m]   # base = merge base, tree = PR head
    else:
        m = g('rev-parse', ref)
        parents = g('rev-list', '--parents', '-n', '1', m).split()[1:]
    sha = m
    if len(parents) > 1:   # make a one-parent commit with the same tree (prep.sh and run.hunks need one parent)
        date = g('show', '-s', '--format=%cI', m)
        env = {**os.environ, 'GIT_AUTHOR_NAME': 'prcheck', 'GIT_AUTHOR_EMAIL': 'prcheck@localhost', 'GIT_AUTHOR_DATE': date,
               'GIT_COMMITTER_NAME': 'prcheck', 'GIT_COMMITTER_EMAIL': 'prcheck@localhost', 'GIT_COMMITTER_DATE': date}
        sha = g('commit-tree', f'{m}^{{tree}}', '-p', parents[0], '-m', f'prcheck: PR {pr} ({source}) {m}', env=env)
        g('update-ref', f'refs/prcheck/{pr}/squash', sha)
    key = f'{pr}-{sha[:8]}'
    meta = {'pr': pr, 'key': key, 'sha': sha, 'source': source, 'merge_ref_sha': m, 'base_sha': parents[0] if parents else None,
            'head_sha': (p.get('head') or {}).get('sha'), 'state': p.get('state'), 'merged_at': p.get('merged_at'),
            'title': p.get('title') or '', 'body': p.get('body') or '', 'fetched_at': time.strftime('%F %T')}
    os.makedirs(f'{MXP}{key}', exist_ok=True)
    jdump(meta, f'{MXP}{key}/meta.json')
    return meta


def prep(key, sha):
    """The existing prep.sh, run with G = our git dir and C = ci-work/prcheck (text patch at run time; prep.sh unchanged).
    C is prep's only read-write mount: PR code in prep sees only prcheck trees, the prcheck pnpm-store and turbo-cache (cold)."""
    if all(os.path.exists(f'{MXP}{key}/{s}/.prep-ok') for s in ('repo', 'base')):
        return 'trees ready'
    text = open(HERE + 'prep.sh').read()
    assert text.count(PREP_LINE) == 1, 'prep.sh changed: the path line is not found'
    text = text.replace(PREP_LINE, f'G={GITDIR}; C={PREP_C}; W=$C/mx')
    assert '/ci-work/mx' not in text.replace(PREP_C, '') and 'ci-work;' not in text, 'prep text still names the shared ci-work'
    os.makedirs(PREP_C, exist_ok=True)
    p = subprocess.run(['bash', '-s', '--', key, sha], input=text, capture_output=True, text=True)
    ok = all(os.path.exists(f'{MXP}{key}/{s}/.prep-ok') for s in ('repo', 'base'))
    if not ok:
        raise RuntimeError(f'prep failed: {p.stdout.strip()[-400:]}')
    return p.stdout.strip()[-400:]


def prepare(pr, meta=None):
    m = fetch_pr(pr, meta)
    m['prep'] = prep(m['key'], m['sha'])
    return m


# ---------------- run.py with runtime patches ----------------
def load_R(key=None):
    for k, v in (('MX_VARIANT', 'l1'),):
        assert os.environ.get(k, v) == v, f'{k} must be {v} (or unset)'
        os.environ[k] = v
    os.environ.pop('MX_OUT_TAG', None)
    assert not os.environ.get('MX_REUSE_MAPPER'), 'prcheck runs fresh (no MX_REUSE_MAPPER)'
    os.environ.setdefault('MX_AGENTS', '4')   # max 4 agent containers (12 GB limit each; host has 30 GB)
    cwd = os.getcwd()
    import run as R   # noqa: E402
    os.chdir(cwd)   # an import inside run.py changes the working directory
    if getattr(R, '_prcheck', False):
        return R
    R._prcheck = True
    R.SB.MX = MXP
    R.git = lambda *a: subprocess.run(['git', '-C', GITDIR, *a], capture_output=True, text=True).stdout
    R.pr_text = pr_text
    R.OUT, R.S0D = OUT, S0P
    R.MAX_REFUTE, R.PR_CAP_USD = MAX_REFUTE, CAP_USD
    R.v1b_candidates = lambda pr: None
    orig_lenses, orig_job = R.lenses_for, R.E.run_job
    R.lenses_for = lambda files, s0r, added=(): [r for r in orig_lenses(files, s0r, added) if r in ROLES]

    def run_job(job, items, model, effort, concurrency=3):
        """F2: dedup (host claude -p via llm-worker). Refused after QUOTA_STOP or when the cap has no room for $2; a running call
        is not stopped. Its list price is stored as agents/dedup-<job>.json, so R.spent() and the cap count it."""
        if not job.startswith('mx-dedup-'):
            return orig_job(job, items, model, effort, concurrency)
        pr = (items[0] if items else {}).get('pr') or ''
        d = f'{R.OUT}{pr}'
        f = f'{d}/agents/dedup-{job}.json'
        if not os.path.exists(f):
            env_check()
            if R.QUOTA_STOP.is_set():
                raise RuntimeError(f'QUOTA_STOP: dedup {job} not started')
            if not R.reserve(d, DEDUP_RESERVE):
                raise RuntimeError(f'cap ${R.PR_CAP_USD}: no room for dedup {job}')
            R.release(d, DEDUP_RESERVE)
        out = orig_job(job, items, model, effort, concurrency)
        if not os.path.exists(f):
            usd = sum(float((r.get('usage') or {}).get('listUsd') or 0) for r in R.E.load(job).values())
            os.makedirs(f'{d}/agents', exist_ok=True)
            R.jdump({'role': f'dedup-{job}', 'usage': {'usd': round(usd, 4)}, 'audit': [], 'is_error': False, 'models': [model]}, f)
        return out
    R.E.run_job = run_job
    if key:
        meta = jload(f'{MXP}{key}/meta.json')
        assert meta, f'{key}: meta.json missing (prepare first)'
        R.SPL['sha'][key] = meta['sha']
        R.DEV.add(key)
        R.ALLOWED.add(key)
    return R


def pr_text(key):
    m = jload(f'{MXP}{key}/meta.json') or {}
    s = f"# PR #{m.get('pr')}: {m.get('title', '')}\n\n## Description\n{(m.get('body') or '').strip()[:6000]}\n"
    t = f'{MXP}{key}/ticket.md'   # optional ticket context (2026-12-22); without it the text is the same as before
    if os.path.exists(t):
        s += ("\n## Linked ticket\nContext from the ticket that the PR links. It can be old or incomplete. "
              "The code and the diff are the facts.\n\n" + open(t, errors='replace').read().strip() + "\n")
    return s


# ---------------- optional ticket context (new 2026-12-22) ----------------
TICKET_MAX = 6000
CLOSES = re.compile(r'\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+(?:https://github\.com/n8n-io/n8n/issues/|#)(\d+)', re.I)
LINEAR = re.compile(r'https://linear\.app/[\w-]+/issue/([A-Za-z][A-Za-z0-9]*-\d+)')


def ticket_auto(meta):
    """Public GitHub issues that the PR body closes (closing keywords, max 3). Linear tickets are private: listed, not read."""
    body = meta.get('body') or ''
    parts, used, errors = [], [], []
    for n in list(dict.fromkeys(CLOSES.findall(body)))[:3]:
        try:
            i = gh_get(f'/issues/{n}')
        except Exception as e:   # noqa: BLE001  (a missing issue is not a reason to stop the review)
            errors.append(f'#{n}: {type(e).__name__}')
            continue
        if i.get('pull_request'):
            continue
        parts.append(f"### GitHub issue #{n}: {i.get('title') or ''}\n\n{(i.get('body') or '').strip()[:3000]}")
        used.append(f'#{n}')
    return '\n\n'.join(parts), {'issues': used, 'linear_not_read': list(dict.fromkeys(LINEAR.findall(body))), 'errors': errors}


def set_ticket(meta, mode=None, text_file=None):
    """Writes (or removes) <tree dir>/ticket.md before S0, so pr_text and pr.md include it. mode: None or 'auto'."""
    f = f"{MXP}{meta['key']}/ticket.md"
    if mode not in (None, 'auto'):
        raise SystemExit(f'refused: ticket mode {mode!r} unknown (auto)')
    if text_file:
        text, info = open(text_file, errors='replace').read().strip(), {'source': 'text'}
    elif mode == 'auto':
        text, info = ticket_auto(meta)
        info['source'] = 'auto'
    else:
        text, info = '', {'source': 'none'}
    text = text[:TICKET_MAX]
    if text:
        open(f, 'w').write(text + '\n')
    elif os.path.exists(f):
        os.remove(f)
    return {**info, 'used': bool(text), 'chars': len(text), 'sha': hashlib.sha256(text.encode()).hexdigest()[:12] if text else None}


def guard_thread(R, w_now):
    while not STATE['done']:
        try:
            ok, why, _ = gate(w_now, running=True)
        except Exception as e:   # F16: an error in the guard stops the run (fail safe)
            ok, why = False, f'guard error: {type(e).__name__}: {e}'[:200]
        if not ok and not STATE['stop']:
            STATE['stop'] = why
            R.QUOTA_STOP.set()   # no new agent container after this
            print(f'QUOTA STOP: {why}', flush=True)
        time.sleep(60)


def plan(R, key):
    """$0: S0 (code facts, probes and the PR's own tests in throwaway containers, network none) and the lens plan."""
    s0d = f'{S0P}{key}'
    os.makedirs(s0d, exist_ok=True)
    s0r = R.s0(key, s0d)
    if s0r.get('skipped'):
        return {'skipped': s0r['skipped']}
    hs = open(f'{s0d}/pub/hunks/index.tsv').read().splitlines()[1:]
    life = lambda f: not R.TESTFILE.search(f) and not f.startswith('packages/frontend/') and '/migrations/' not in f
    added = [l[1:] for h in hs if life(h.split('\t')[1]) for l in open(f"{s0d}/pub/hunks/{h.split(chr(9))[0]}.patch").read().splitlines()[1:]
             if l.startswith('+') and not l.startswith('+++') and not l[1:].lstrip().startswith(('//', '*', '/*'))]
    probes = {pd: (r.get('probe') or {}).get('status') for pd, r in (s0r.get('packages') or {}).items()}
    return {'hunks': len(hs), 'files': len(s0r['files']), 'lenses': R.lenses_for(s0r['files'], s0r, added), 'probes': probes,
            'own_tests': [o['verdict'] for o in s0r.get('own_tests') or []], 'max_refute': R.MAX_REFUTE, 'cap_usd': R.PR_CAP_USD,
            'agent_usd': R.AGENT_USD, 'out': R.OUT + key, 's0': s0d, 'prompt_sha': R.PROMPT_SHA, 'run_sha': R.RUN_SHA}


def spent_usd(d):
    tot = 0.0
    a = f'{d}/agents'
    for f in os.listdir(a) if os.path.isdir(a) else []:
        if f.endswith('.json') or '.failed' in f:
            if f.endswith('.input.json'):
                continue
            tot += ((jload(f'{a}/{f}') or {}).get('usage') or {}).get('usd') or 0
    return round(tot, 2)


def result(key):
    """Top-3 ranked alerts (reviewers/mas_exec.ranked: alertable = UNREFUTED or CONFIRMED_BY_EXECUTION with trigger shown)."""
    d = OUT + key
    s = jload(f'{d}/summary.json')   # F9: summary first; a FAILED file of an earlier attempt does not hide a later success
    if not s and os.path.exists(f'{d}/FAILED'):
        tb = open(f'{d}/FAILED').read().strip().splitlines()
        return {'status': 'failed', 'error': (tb[-1] if tb else 'failed')[:300], 'usd': spent_usd(d), 'alerts': []}
    if not s:
        return {'status': 'incomplete', 'usd': spent_usd(d), 'alerts': [],
                'infra': open(f'{d}/INFRA').read().split() if os.path.exists(f'{d}/INFRA') else []}
    sys.path.insert(0, ROOT + 'reviewer-eval')
    from reviewers import mas_exec as MX
    ranked = MX.ranked(OUT, key) or []
    verdicts = {v.get('cand'): v for v in jload(f'{d}/verdicts.json') or []}
    uniq = {f['id']: f for f in jload(f'{d}/unique.json') or []}
    dg = lambda v, k: v.get(k) if isinstance(v.get(k), dict) else {}
    alerts = []
    for i, a in enumerate(ranked[:3], 1):
        v, f = verdicts.get(a['cand'], {}), uniq.get(a['cand'], {})
        rr = dg(v, 'rerun')
        wo = f.get('wrong_outcome')
        alerts.append({'rank': i, 'cand': a['cand'], 'claim': str(f.get('claim') or a['problem'])[:600],
                       'refuter_problem': str(v.get('problem') or '')[:600], 'file': a['file'], 'line': a['line'],
                       'score': a['score'], 'families': a['families'], 'roles': f.get('roles'), 'verdict': v.get('verdict'),
                       'confirmed_by_execution': v.get('verdict') == 'CONFIRMED_BY_EXECUTION' and bool(rr.get('ok')),
                       'rerun': {'ok': rr.get('ok'), 'why': rr.get('why'), 'kind': rr.get('kind')} if rr else None,
                       'trigger': str(f.get('trigger') or '')[:300],
                       'wrong_outcome': str(wo.get('what') if isinstance(wo, dict) else wo or '')[:300]})
    vs = s.get('verdicts') or []
    return {'status': 'done', 'usd': s.get('usd'), 'secs': s.get('secs'), 'lenses': s.get('lenses'),
            'n_candidates': s.get('n_candidates'), 'n_unique': s.get('n_unique'), 'n_alertable': len(ranked),
            'verdict_counts': {k: vs.count(k) for k in sorted({str(x) for x in vs})}, 'capped': s.get('capped'),
            'capped_agents': s.get('capped_agents'), 'audit': s.get('audit'), 'void_by_audit': bool(s.get('audit')),
            'agent_errors': s.get('agent_errors'), 'parse_fail': s.get('parse_fail'),
            'unchecked_hunks': len(s.get('unchecked_hunks') or []), 'prompt_sha': s.get('prompt_sha'), 'run_sha': s.get('run_sha'),
            'mapper_sha': s.get('mapper_sha'), 'out_dir': d, 'cap_usd': CAP_USD, 'agent_usd': 6.0, 'alerts': alerts}


def review(pr, go, w_now=None):
    m = prepare(pr)
    key = m['key']
    R = load_R(key)
    p = plan(R, key)
    base = {'pr': m['pr'], 'key': key, 'sha': m['sha'], 'source': m['source'], 'merge_ref_sha': m['merge_ref_sha'], 'state': m['state'],
            'merged_at': m['merged_at'], 'plan': p}
    if p.get('skipped'):   # F14: not "done" (no reviewer ran)
        return {**base, 'status': 'skipped', 'alerts': [], 'note': f"S0 skipped the PR ({p['skipped']}): no MAS agent ran"}
    if not go:
        return {**base, 'status': 'dry-done', 'alerts': [], 'note': 'dry run: no agent was started (no --go)'}
    ok, why, info = gate(w_now)
    if not ok:
        return {**base, 'status': 'refused', 'error': why, 'quota': info, 'alerts': []}
    threading.Thread(target=guard_thread, args=(R, w_now), daemon=True).start()
    if os.path.exists(f'{OUT}{key}/FAILED') and not os.path.exists(f'{OUT}{key}/summary.json'):
        os.rename(f'{OUT}{key}/FAILED', f"{OUT}{key}/FAILED.{time.strftime('%Y%m%d-%H%M%S')}")   # F9: a resume starts clean
    R.safe_review(key)
    STATE['done'] = True
    res = result(key)
    if STATE['stop'] and res['status'] != 'done':
        res['status'], res['error'] = 'stopped', f"quota stop: {STATE['stop']}"
    return {**base, **res, 'quota_start': info}


# ---------------- FA reproduction of one alert ----------------
def fa_item(key, a):
    """Neutral FA item (FA-METHOD section 4) from the generator finding; max 600 characters of text."""
    clip = lambda s, n: (s or '')[:n]
    it = {'id': f"prc{a['rank']}-{hashlib.sha1((key + a['cand']).encode()).hexdigest()[:8]}", 'pr': key,
          'file': a['file'], 'line_range': str(a['line']), 'claim': clip(a['claim'], 320), 'trigger': clip(a['trigger'], 130),
          'wrong_outcome': clip(a['wrong_outcome'], 130), 'expected_outcome': '(not given)'}
    over = sum(len(it[k]) for k in ('claim', 'trigger', 'wrong_outcome', 'expected_outcome')) - 600
    if over > 0:
        it['claim'] = it['claim'][:len(it['claim']) - over]
    return it


def reproduce(key, rank, go, w_now=None):
    assert re.fullmatch(r'\d{1,7}-[0-9a-f]{8}', key), f'bad key {key}'
    pr = key.split('-')[0]
    res = result(key)
    if res['status'] != 'done' or len(res['alerts']) < rank:
        return {'pr': str(pr), 'key': key, 'status': 'refused', 'error': f'no alert with rank {rank} (review status {res["status"]})'}
    a = res['alerts'][rank - 1]
    os.environ['FA_OUT_DIR'] = FAP.rstrip('/')
    os.makedirs(FAP, exist_ok=True)
    R = load_R(key)
    import fa_verify as FV
    import prompts_fa as PF
    it = fa_item(key, a)
    assert FV.item_chars(it) <= FV.ITEM_MAX_CHARS
    base = {'pr': str(pr), 'key': key, 'rank': rank, 'item': it, 'alert': {k: a[k] for k in ('file', 'line', 'verdict')},
            'tip_run': False, 'tip_note': 'off: the pinned main (2026-10-04) is older than every allowed PR'}
    total = (res.get('usd') or 0) + spent_usd(FAP + key) + FA_USD
    if go and total > CAP_USD and not os.path.exists(f"{FAP}{key}/agents/verifier-{it['id']}.json"):
        return {**base, 'status': 'refused', 'error': f'cost cap: review ${res.get("usd")} + FA so far + ${FA_USD} > ${CAP_USD}'}
    if not go:
        return {**base, 'status': 'dry-done', 'prompt_chars': len(PF.verifier_prompt(it)), 'note': 'dry run: no verifier call (no --go)'}
    ok, why, info = gate(w_now)
    if not ok:
        return {**base, 'status': 'refused', 'error': why, 'quota': info}
    FV.pub_dir(key)
    r = FV.verify(it, go=True, tip=False)
    if r is None:
        return {**base, 'status': 'stopped', 'error': 'infra or quota stop of the verifier'}
    rep, v, t = r.get('replay_merge') or {}, r.get('verifier') or {}, r.get('tip') if isinstance(r.get('tip'), dict) else {}
    return {**base, 'status': 'done', 'usd': (r.get('usage') or {}).get('usd'), 'verifier_result': v.get('result'),
            'kind': v.get('kind'), 'test_file': v.get('test_file'), 'reproduced': bool(rep.get('reproduced')), 'why': rep.get('why'),
            'n_runs': rep.get('n_runs'), 'signature': (rep.get('signature') or [])[:4], 'oracle_ok': (r.get('oracle') or {}).get('ok'),
            'criteria': r.get('criteria'), 'tip_status': t.get('status'), 'audit': r.get('audit'),
            'file': f"{FAP}{key}/verify-{it['id']}.json"}


# ---------------- check ($0) ----------------
def check():
    sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
    hv = json.load(open(HERE + 'VALIDATION-HASHES.json'))
    changed = [k for grp in ('prereg', 'changed_files', 'new_files', 'arm_code_frozen') for k, v in hv.get(grp, {}).items()
               if os.path.exists(ROOT + k) and sha(ROOT + k) != v and k not in ('mas-exec/USER-DECISIONS.md', 'mas-exec/exposure.json')]
    print('VALIDATION-HASHES:', 'clean' if not changed else f'CHANGED {changed}')
    for f in ('review/DETECT-HASHES.json', 'review/C2-HASHES.json'):
        d = jload(HERE + f) or {}
        bad = [k for k, v in (d.get('files') or {}).items() if os.path.exists(ROOT + k) and sha(ROOT + k) != v]
        print(f'{f}:', 'clean' if not bad else f'CHANGED {bad}')
    print('own files in hash lists:', [n for n in ('prcheck_run.py', 'prcheck_l3v1.py') if n in json.dumps(hv)])
    assert open(HERE + 'prep.sh').read().count(PREP_LINE) == 1, 'prep.sh path line not found'
    R = load_R()
    print('run.py imported; MX patched:', R.SB.MX == MXP, '| OUT', R.OUT, '| S0D', R.S0D, '| cap', R.PR_CAP_USD,
          '| max_refute', R.MAX_REFUTE, '| prompt_sha', R.PROMPT_SHA, '| run_sha', R.RUN_SHA)
    import glob
    pre = set(glob.glob(HERE + 'out-*')) | set(glob.glob(HERE + 'fa-out/[0-9]*'))   # collect_preexisting.py and register.py globs
    for dname in (OUT, S0P, FAP, MXP):
        assert not re.search(r'out-detect-|out-l1-|fa-out|/ci-work/mx/', dname), dname
        assert not any(dname.startswith(x.rstrip('/') + '/') for x in pre), dname
    print('prcheck dirs outside the out-* and fa-out/[0-9]* globs: ok')
    env_check()
    print('eval PRs known:', len(eval_prs()))
    print('quota gate (no operator W):', gate()[:2])
    return 0 if not changed else 1


def main(a):
    opt = lambda k: a[a.index(k) + 1] if k in a else None
    w_now = float(opt('--w-now')) if opt('--w-now') else None
    cmd = a[0] if a else 'check'
    if cmd == 'check':
        return check()
    try:
        env_check()
        rv = opt('--reviewer') or 'l1'
        if rv not in REVIEWERS:
            raise SystemExit(f'refused: reviewer {rv!r} unknown (one of {", ".join(REVIEWERS)})')
        if cmd == 'prepare':
            out = prepare(a[1])
        elif cmd == 'review' and rv == 'l3.1':   # new 2026-10-27: l3.1 per-PR run (prcheck_l3v1.py)
            import prcheck_l3v1 as V
            out = V.review(a[1], '--go' in a, w_now, ticket=(opt('--ticket'), opt('--ticket-file')))
        elif cmd == 'review' and (opt('--ticket') or opt('--ticket-file')):
            raise SystemExit('refused: ticket context is for reviewer l3.1 (v4) only')
        elif cmd == 'review':
            out = review(a[1], '--go' in a, w_now)
        elif cmd == 'result' and rv == 'l3.1':
            import prcheck_l3v1 as V
            out = V.result(a[1])
        elif cmd == 'result':
            out = result(a[1])
        elif cmd == 'reproduce' and rv != 'l1':
            raise SystemExit('refused: reproduce is for the l1 reviewer only (l3.1 tests each finding itself)')
        elif cmd == 'reproduce':
            out = reproduce(a[1], int(a[2]), '--go' in a, w_now)
        else:
            print(__doc__)
            return 2
    except SystemExit as e:   # refusals become a result, so n8n can show them
        if not isinstance(e.code, str):
            raise
        out = {'pr': (a[1] if len(a) > 1 else '').split('-')[0], 'status': 'refused', 'error': e.code, 'alerts': []}
    if opt('--result'):
        jdump(out, opt('--result'))
    print('RESULT ' + json.dumps({k: v for k, v in out.items() if k != 'body'}, default=str), flush=True)
    return 0


if __name__ == '__main__':
    if '<PROJECT_ROOT>' in ROOT:
        sys.exit('Set PROJECT_ROOT to the full stack layout (docs/RUN.md). This repo alone cannot prepare or run a review.')
    sys.exit(main(sys.argv[1:]))
