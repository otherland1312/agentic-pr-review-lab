"""Agent PR check, reviewer l3.1: the l3.1 per-PR run (l3v1.py + l3_run.py, frozen) on one live n8n PR. New ops file
2026-10-27. Called by prcheck_run.py ("review <pr> --reviewer l3.1"). It changes no frozen file. Runtime patches only:
  prcheck_run.load_R(key)   trees ci-work/prcheck/mx/<key> (prep C = ci-work/prcheck), git ci-work/prcheck-git, PR text from
                            the GitHub API, the key "<pr>-<sha8>" and its one-parent commit (same as the l1 mode)
  FA_OUT_DIR                prcheck-out/l3v1-fa (set before l3_run imports fa_verify)
  l3_run.out_dir            prcheck-out/l3v1/<key> (outside every out-* glob)
  l3_run.practice_prs       ([], [key]): l3_run.review runs only on known PRs; p0.json "kind" = "clean" has no meaning here
  l3_run.patch_run          no-op (load_R did it)
  l3_run.total_spent        prcheck-out/l3v1 only (run_many is not used)
Stages as in the l3.1 run: P0 facts ($0: S0, dossier, jobs), P1 generators, P2 merge, P3 provers + harness replay,
P4 tracer, P5 show (C4 cap: top 3; alerts-all.json keeps all alerts).
Cap per PR: l3v1.CAP_PR_V1 $13 (generators, provers, intent checks, tracer; reserve-based) + l3_run.DUP_RESERVE $1 for pair
checks = $14. Quota: prcheck_run.gate before the start (W stop 0.78), the prcheck guard thread, and l3_run.quota_mid before
each agent (W stop 0.78, H pause 0.55). Subscription only (no ANTHROPIC_* variable). Paid only with go=True."""
import json, os, re, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
import prcheck_run as PR   # noqa: E402

VERSION = 'l3.1'
OUT3 = PR.PCO + 'l3v1/'
FA3 = PR.PCO + 'l3v1-fa'
TAG = 'prcheck'
CODE_MAX = 40          # lines of test code in the draft
CAP_TOTAL = 14.0       # l3v1.CAP_PR_V1 13 + l3_run.DUP_RESERVE 1 (asserted in install)
_L = {}


def install(key):
    """Import l3_run switched to l3.1 and patch it for the prcheck key. Once per process."""
    if _L.get('key'):
        assert _L['key'] == key, 'install once per process'
        return _L['L']
    if 'fa_verify' in sys.modules:
        assert sys.modules['fa_verify'].FA_OUT.rstrip('/') == FA3, 'fa_verify was imported with another FA_OUT_DIR'
    os.environ['FA_OUT_DIR'] = FA3   # before l3_run imports fa_verify
    PR.load_R(key)                   # imports run.py and patches trees, git, PR text, key sha (same as l1)
    import l3v1   # noqa: F401      (switches l3_run to l3.1 in memory)
    import l3_run as L
    assert L.VERSION == VERSION and L.CAP_PR + L.DUP_RESERVE == CAP_TOTAL, 'l3.1 switch or cap changed'
    assert L.SB.MX == PR.MXP, 'tree dir not patched'
    def out_dir(tag):
        assert tag == TAG, f'prcheck l3.1 uses tag {TAG}, not {tag}'
        return OUT3
    L.out_dir = out_dir
    L.practice_prs = lambda: ([], [key])
    L.patch_run = lambda: None
    L.total_spent = lambda: round(sum(L.agent_spent(OUT3 + k, include_old=True) for k in os.listdir(OUT3)
                                      if os.path.isdir(OUT3 + k)), 2) if os.path.isdir(OUT3) else 0.0
    os.makedirs(OUT3, exist_ok=True)
    _L.update({'key': key, 'L': L})
    return L


def plan(L, key):
    """$0: l3.1 P0 (S0 in throwaway containers, dossier, runner.md, jobs). The paid run reuses this p0.json."""
    d = OUT3 + key
    os.makedirs(d, exist_ok=True)
    L.install_harness_env()
    p0 = L.stage_p0(key, d)
    if p0.get('skipped'):
        return {'skipped': p0['skipped']}
    jobs = [tuple(j) for j in p0['jobs']]
    buds = L.gen_budgets(jobs)
    return {'reviewer': VERSION, 'jobs': [j[0] for j in jobs], 'gen_budgets': buds, 'gen_phase_cap': L.GEN_PHASE_CAP,
            'cap_usd': CAP_TOTAL, 'lenses': p0.get('lenses'), 'n_slices': len(p0.get('slices') or []),
            'n_ui_files': len(p0.get('ui_files') or []), 'intent_lens': p0.get('intent_ok'), 'out': d}


def review(pr, go, w_now=None, ticket=(None, None)):
    m = PR.prepare(pr)
    key = m['key']
    tk = PR.set_ticket(m, *ticket)   # writes or removes ticket.md before S0 writes pr.md
    L = install(key)
    base = {'reviewer': VERSION, 'pr': m['pr'], 'key': key, 'sha': m['sha'], 'source': m['source'],
            'merge_ref_sha': m['merge_ref_sha'], 'state': m['state'], 'merged_at': m['merged_at'], 'cap_usd': CAP_TOTAL,
            'ticket': tk}
    prmd = f'{OUT3}{key}/pub/pr.md'   # an earlier run on this key keeps its pr.md: refuse if the PR text or the ticket changed
    if os.path.exists(prmd) and open(prmd, errors='replace').read() != PR.pr_text(key):
        return {**base, 'status': 'refused', 'alerts': [],
                'error': f'the PR text or the ticket context differs from an earlier run on {key}; move {OUT3}{key} to run again'}
    p = plan(L, key)
    base['plan'] = p
    if p.get('skipped'):
        return {**base, 'status': 'skipped', 'alerts': [], 'note': f"S0 skipped the PR ({p['skipped']}): no agent ran"}
    if not go:
        return {**base, 'status': 'dry-done', 'alerts': [], 'note': 'dry run: P0 only, no agent was started (no --go)'}
    ok, why, info = PR.gate(w_now)
    if not ok:
        return {**base, 'status': 'refused', 'error': why, 'quota': info, 'alerts': []}
    spent = L.agent_spent(OUT3 + key)
    if spent >= L.CAP_PR:
        return {**base, 'status': 'refused', 'error': f'cap: ${spent:.2f} already spent on {key} (cap ${L.CAP_PR})', 'alerts': []}
    threading.Thread(target=PR.guard_thread, args=(L.R, w_now), daemon=True).start()
    L.GO['on'] = True
    L.safe_review(key, TAG, None)
    PR.STATE['done'] = True
    res = result(key)
    if PR.STATE['stop'] and res['status'] != 'done':
        res['status'], res['error'] = 'stopped', f"quota stop: {PR.STATE['stop']}"
    return {**base, **res, 'quota_start': info}


# ---------------- result ($0; reads files only, no import of run.py) ----------------
def jl(p, default=None):
    return PR.jload(p, default)


def test_code(d, ev):
    """(rel path, text) of the prover's replayed test (tree-diff of its keep dir), or (rel, None)."""
    m = re.match(r'^/(repo|base)/(.+)$', os.path.normpath(str(ev.get('test_file') or '')))
    if not m or '..' in m.group(2).split('/') or not ev.get('role'):
        return None, None
    rel = m.group(2)
    for side in ('repo', 'base'):
        p = f"{d}/keep/{ev['role']}/tree-diff/{side}/{rel}"
        if os.path.isfile(p) and not os.path.islink(p):
            with open(p, errors='replace') as fh:
                return rel, fh.read()
    return rel, None


def trim(text, n=CODE_MAX):
    ls = (text or '').rstrip('\n').splitlines()
    return '\n'.join(ls[:n]) + (f'\n// ... {len(ls) - n} more lines (full file in the run dir)' if len(ls) > n else ''), len(ls)


def ev_of(p3, iid):
    v = ((p3 or {}).get('ideas') or {}).get(iid) or {}
    return v.get(v.get('evidence_from') or 'sonnet') or {}


def tier_of(state):
    s = str(state or '').split(' ')[0]
    return {'SHOWN-T': 'T', 'SHOWN-U': 'U', 'SHOWN-R': 'R'}.get(s, '?')


def replay_line(ev):
    n = ev.get('n_runs')
    runs = f' ({n} runs per side)' if isinstance(n, int) else ''
    if ev.get('kind') == 'regression':
        return f'fails on PR, passes on base{runs}'
    if ev.get('kind') == 'new_feature':
        return f'fails on PR; new behaviour, so the base has no such code to pass{runs}'
    return f"fails on PR{runs}"


def short(a, state, p3):
    ev = ev_of(p3, a['iid'])
    return {'iid': a['iid'], 'tier': tier_of(state), 'state': state, 'file': a.get('file'), 'line': a.get('line'),
            'problem': str(a.get('problem') or '')[:400], 'evidence': str(a.get('evidence') or '')[:240],
            'impact': a.get('impact'), 'test_file': ev.get('test_file')}


def result(key):
    """reviewer l3.1 result: tested = shown top-3 alerts with state SHOWN-T and tier rank 0 (with test code and replay line);
    untested = all other alerts of alerts-all.json (tier U, R, a T test ranked down by the l3.1 tier rules, and alerts below
    the top 3), except alerts merged into a shown one."""
    d = OUT3 + key
    s = jl(f'{d}/summary.json')
    base = {'reviewer': VERSION, 'key': key, 'out_dir': d, 'cap_usd': CAP_TOTAL}
    spent = lambda: round(sum(((jl(f'{d}/agents/{f}') or {}).get('usage') or {}).get('usd') or 0
                              for f in (os.listdir(f'{d}/agents') if os.path.isdir(f'{d}/agents') else [])
                              if f.endswith('.json') or '.failed' in f), 2)
    if os.path.exists(f'{d}/FAILED'):
        tb = open(f'{d}/FAILED', errors='replace').read().strip().splitlines()
        return {**base, 'status': 'failed', 'error': (tb[-1] if tb else 'failed')[:300], 'usd': spent(), 'alerts': [], 'untested': []}
    if not s:
        return {**base, 'status': 'incomplete', 'usd': spent(), 'alerts': [], 'untested': []}
    if s.get('skipped'):
        return {**base, 'status': 'skipped', 'note': f"S0 skipped the PR ({s['skipped']})", 'usd': 0, 'alerts': [], 'untested': []}
    shown = jl(f'{d}/alerts.json', []) or []
    alla = jl(f'{d}/alerts-all.json', []) or []
    states = (jl(f'{d}/p5.json') or {}).get('states') or {}
    p3 = jl(f'{d}/p3.json') or {}
    tested, untested = [], []
    for a in shown:
        st = states.get(a['iid'])
        ev = ev_of(p3, a['iid'])
        if str(st).startswith('SHOWN-T') and a.get('tier_rank', 0) == 0:
            rel, text = test_code(d, ev)
            code, n = trim(text) if text is not None else (None, 0)
            tested.append({**short(a, st, p3), 'rank': len(tested) + 1, 'test_rel': rel, 'test_code': code,
                           'test_lines': n, 'kind': ev.get('kind'), 'replay': replay_line(ev),
                           'signature': [str(x)[:200] for x in (ev.get('signature') or [])[:3]],
                           'merged_iids': a.get('merged_iids') or []})
        else:
            untested.append({**short(a, st, p3), 'why': 'in the top 3, but no tier-T test'
                             + (' (ranked down by the l3.1 tier rules)' if str(st).startswith('SHOWN-T') else '')})
    hidden = {a['iid'] for a in shown} | {m for a in shown for m in a.get('merged_iids') or []}
    for a in alla:
        if a['iid'] in hidden:
            continue
        untested.append({**short(a, states.get(a['iid']), p3), 'why': 'below the top 3'})
    v1 = s.get('v1') or {}
    return {**base, 'status': 'done', 'usd': s.get('usd'), 'secs': s.get('secs'), 'n_ideas': s.get('n_ideas'),
            'n_alerts_all': v1.get('n_alerts_all', len(alla)), 'n_shown': len(shown), 'states': s.get('states'),
            'lenses': s.get('lenses'), 'agents': sorted((s.get('agents') or {}).keys()),
            'capped_agents': sorted(k for k, v in (s.get('agents') or {}).items() if isinstance(v, dict) and v.get('capped')),
            'n_open_budget': v1.get('n_open_budget'), 'prompt_sha': s.get('prompt_sha'), 'code_sha': s.get('code_sha'),
            'alerts': tested, 'untested': untested, 'n_tested': len(tested), 'n_untested': len(untested)}
