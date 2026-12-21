"""impact v1b as specified in design-review/V1B-DECISION.md (adversarially reviewed 2026-10-10): impact v1b = the impact v1 spine with
(1) context: changed-file list, source diffs before test/lock/snapshot diffs, diff cap 200k characters, every omitted
    file named (v1 cut at 80k and named nothing);
(2) severity: "major" = a maintainer would ship a fix (existing users break, OR the new feature fails in a common case,
    OR data loss/security); v1 counted only "existing users break";
(3) a 0-100 fix-likelihood per finding, used to rank alerts and to set an alert budget;
(4) effort: medium (cost pilot; PREREG Deviations a). Frozen 2026-10-10 (design-review/FREEZE-DECISION.md); the sealed
    run uses THRESHOLD = None and sealed_analysis.py applies T = 61."""
import hashlib, json, re
from reviewers import impact_v1 as base

MAX_ALERTS = 3
EFFORT = 'medium'   # effort pilot: high projected $97.5 > $65 (V1B-DECISION section 3) -> medium re-pilot
THRESHOLD = None   # fix-likelihood cut, fixed after screen2 at <= 10 % flagged clean PRs, then frozen

TEST = re.compile(r'(\.test\.|\.spec\.|__tests__/|/test/|/tests/|__snapshots__|\.snap$|pnpm-lock|package-lock|yarn\.lock|/fixtures?/'
                  r'|packages/testing/|__fixtures__/|__mocks__/|-test-utils|/e2e/|playwright)')   # C9
SKIP = re.compile(r'(\.svg$|/dist/|i18n/.*\.json$|locales?/.*\.json$|\.min\.)')
MAX_DIFF, MAX_FILE, MAX_FILES = 200_000, 30_000, 120_000

IMPACT_V1B = """You review a pull request to the n8n monorepo (workflow automation platform; nodes, editor UI, backend, public API,
self-hosted and cloud, many existing installs) before it is merged. You see only merge-time material: title,
description, the list of changed files, the diff and changed files after the change. Check the PR's ASSUMPTIONS against
its environment, and check that what it adds actually works:
1. Existing data: workflows, credentials, settings, names, DB rows created by older versions. Does anything stored become
   invalid, rejected, migrated wrongly or silently changed?
2. Other users of what changed: callers of changed functions/APIs/events, frontend vs backend, other nodes, public API clients.
3. Roles, permissions, licences: who can no longer see or do something; who now can that should not? A scope or permission check does not
   prove the caller owns that row.
4. External services: does the change rely on an assumption about a third-party API, OAuth scopes, protocols, platforms
   (Windows, queue mode, multi-main, proxies)?
5. Upgrades and defaults: what changes for an existing install after upgrading? Changed defaults? Migrations on old SQLite
   and Postgres data?
6. Real user workflows: multi-item data, expressions, partial executions, pinned data, sub-workflows.
7. The new behaviour itself: does the feature or fix this PR adds fail in a common case it is meant to handle?
Do not report style, naming, missing tests, or problems whose trigger is rare for n8n users; Windows, queue mode, multi-main, proxies, SQLite and Postgres are normal setups. That the description announces a change does not make it safe: report it if existing users, data or integrations break.
Report only problems introduced by the lines this PR adds or changes, not ones already in the surrounding code. Lint and type errors are caught by CI and are not findings. Do not hunt for line-level code slips; report one only if it makes item 7 true.
Report only concrete problems with a realistic trigger and a wrong outcome.
Most PRs have none; an empty list is normal.
Return ONLY JSON:
{"findings": [{"file": "path", "line": <int>, "assumption": "the assumption that is wrong", "trigger": "realistic situation",
  "wrong_outcome": "what breaks for whom", "severity": "major|minor", "confidence": "high|medium|low",
  "fix_likelihood": <0-100>}]}
"major" = a maintainer would ship a fix: existing users, data or integrations break in a realistic situation, OR the new feature fails in a common case it is meant to handle, OR data loss or a security problem with a realistic trigger. "minor" = cosmetic, rare or speculative. A finding you would give fix_likelihood below 50 is minor.
"fix_likelihood" (0-100, give it for EVERY finding, major or minor) = how likely a follow-up fix for exactly this problem gets merged. Anchors: 90 = a common path is broken for existing users or for the feature's main use (must fix before merge); 60 = real, but needs a specific supported setup or input (fixed in a follow-up PR); 30 = real but rare or low impact (would be filed as a task); 10 = speculative. "confidence" stays your judgement of whether the problem is real."""


JOB = f"v1b-{EFFORT}-{hashlib.sha256(IMPACT_V1B.encode()).hexdigest()[:8]}"   # C2


def context_v1b(pr):
    from bughunt_prep import META, git
    import analysis as A, szz
    sha = A.F[pr]['sha']
    meta = META.get(pr, {})
    stat = [l.split('\t') for l in git('show', '--numstat', '--no-renames', '--format=', sha).splitlines() if l.count('\t') >= 2]   # C1
    names = [p for *_, p in stat if not SKIP.search(p)]
    order = sorted(names, key=lambda n: (bool(TEST.search(n)), names.index(n)))
    parts, size, omitted = [], 0, []
    for n in order:
        d = git('show', '--format=', '-U5', sha, '--', n)
        if size + len(d) > MAX_DIFF:
            omitted.append(n)
            continue
        parts.append(d); size += len(d)
    shown = {n for n, d in zip([n for n in order if n not in omitted], parts) if d.strip()}
    lost = [n for n in order if n not in shown and n not in omitted and git('show', '--format=', sha, '--', n).strip()]
    assert not lost, f'C1: changed files neither shown nor listed as omitted: {lost}'
    files = '\n'.join(f'+{a} -{d}\t{p}' for a, d, p in stat)
    out = [f"# PR #{pr}: {meta.get('title', '')}\n\n## Description\n{(meta.get('body') or '').strip()[:6000]}\n",
           f"## Changed files (+added -removed path)\n{files}",
           "## Diff\n" + ''.join(parts) + (('\n\n## Diff omitted for size (still changed by this PR)\n' + '\n'.join(omitted)) if omitted else '')]
    budget = MAX_FILES
    for n in order:
        if TEST.search(n) or not szz.is_src(n) or budget <= 0:
            continue
        body = git('show', f'{sha}:{n}')
        if not body:
            continue
        body = body[:min(MAX_FILE, budget)]
        budget -= len(body)
        out.append(f"## File after change: {n}\n```\n{body}\n```")
    return '\n\n'.join(out)


STAGES = [{'name': 'review', 'model': 'claude-opus-5-5', 'effort': EFFORT,   # C3: no shared stage, one run
           'build': lambda pr, ctx, prev: [{'id': 'main', 'system': IMPACT_V1B, 'prompt': context_v1b(pr)}]}]


def parse(text):
    """C8: raw_decode from the first {"findings", else the generic parser. None = unparsable."""
    text = text or ''
    i = text.find('{"findings"')
    if i < 0:
        i = text.find('{\n  "findings"')
    if i >= 0:
        try:
            d, _ = json.JSONDecoder().raw_decode(text[i:])
            return d.get('findings') or []
        except Exception:
            pass
    m = re.search(r'\{[\s\S]*\}', text)
    if not m:
        return [] if not text.strip() else None
    try:
        return json.loads(m.group(0)).get('findings', []) or []
    except Exception:
        return None


def ok(text):
    return parse(text) is not None


def score(f):
    """C8: int, float or "NN%"; a value in (0,1] written with a '.' is a probability. Missing -> None."""
    v = f.get('fix_likelihood')
    if v is None:
        return None
    try:
        sv = str(v).strip().rstrip('%')
        x = float(sv)
        if 0 < x <= 1 and '.' in sv:
            x *= 100
        return max(0, min(100, x))
    except Exception:
        return None


qualifies = lambda f: f.get('severity') == 'major' and f.get('confidence') in ('high', 'medium')


def scores(pr, outs):
    """C6: per-PR scores for operating points; stored in state, never shown to the judge."""
    fs = parse((outs.get('review') or {}).get('main')) or []
    q = [score(f) for f in fs if qualifies(f)]
    a = [score(f) for f in fs]
    return {'max_q': max([x for x in q if x is not None], default=None) if q else None,
            'max_any': max([x for x in a if x is not None], default=None),
            'n_noscore': sum(x is None for x in a), 'n_findings': len(fs), 'unparsed': parse((outs.get('review') or {}).get('main')) is None,
            'conf_of_top': max(fs, key=lambda f: score(f) or -1).get('confidence') if fs else None}


def alerts(pr, outs):
    """C7: qualifying = major and high/medium; with THRESHOLD set, no alert unless the PR's top score >= THRESHOLD."""
    fs = parse((outs.get('review') or {}).get('main')) or []
    keep = [f for f in fs if qualifies(f)]
    keep.sort(key=lambda f: -(score(f) or 0))
    if THRESHOLD is not None and (not keep or (score(keep[0]) or 0) < THRESHOLD):
        return []
    return [{'file': f.get('file'), 'line': f.get('line'), 'severity': 'major', 'confidence': f.get('confidence'),
             'score': score(f), 'problem': ' '.join(str(f.get(k, '')) for k in ('assumption', 'trigger', 'wrong_outcome')).strip()}
            for f in keep]
