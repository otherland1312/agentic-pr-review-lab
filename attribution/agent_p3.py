"""Agent v3 = agent_p2 + the round in failures/ADJUDICATION-FAILURES.md: robust JSON extraction, invalid output shown back,
forced final answer on the last step, failed-call cost recorded, v3 validator, grep_recent tool, trigger-hunt mode.
(Below: the original P2 description.)
P2 (ADJUDICATION-DESIGN): Simple-SZZ-Agent pattern on n8n, with tools bounded by construction.
The model never runs git. It asks for named tools; this script executes them pinned to the fix's parent commit
(no look-ahead possible: every query is `<parent>`-relative, candidates are PRs in the parent's first-parent history).
Candidate PRs = merged P1 pool (cap 300), shown with neutral IDs (C001..), stripped titles and dates; numbers hidden.
Tools:
  grep(pattern)               candidates whose diff ADDS or REMOVES a line containing the pattern (case-sensitive, >= 3 chars)
  show(id, path_filter?)      a candidate's diff (optionally only paths containing path_filter), max 6,000 chars
  log_file(path)              candidate IDs (and other PRs, unnamed) that touched path, newest first
  blame(path, start, end)     which candidate last wrote these lines at the fix's parent
Final answer (same contract as judge_v2, same code checks): writer, trigger (with quotes), confidence, cause_absent.
Budget: <= 14 tool calls, <= $0.60 per fix.
    python3 agent_p2.py <set> <run> [--only misses|all] [--limit N]"""
import json, os, random, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import judge_v3 as J   # also patches pool.changed_files (cypress/e2e filter, test-only fixes keep their files)
from harness import git, fix_commit, load_meta, strip_text, ancestry_map, PR_RE
from pool import sources, pool
changed_files = J.changed_files_v3

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
MAX_TOOLS, MAX_USD, CAP = 14, 0.60, 300

SYSTEM = """You find the earlier pull request that caused a bug in the n8n monorepo (TypeScript/Vue), given the fix.
You see the fix (references removed) and a list of candidate PRs (IDs C001.., title, date, newest first). The cause may
be among them, or not. Two roles exist: WRITER = wrote the faulty code; TRIGGER = changed something (API, store, default,
dependency, layout, schema) after which older code failed. Migrations count as behaviour changes; pure renames/moves do not.
TRIGGER also covers EXPOSURE changes that made a dormant flaw reachable. Generic examples (not from this repository): a flag
switched on by default; an input newly accepting expressions; callers moved onto a shared helper; a stricter validation; a
producer emitting a new field or shape; a wrapper component or event-handling change; an SDK/compiler/module migration.
Work like this: derive short, specific search patterns from the fix (removed/changed code, identifiers, string literals,
config keys), use grep to find candidates that touched them, inspect the best ones with show, and decide.
Each turn, output EXACTLY ONE JSON object and nothing else:
  {"tool": "grep", "pattern": "<text>"}
  {"tool": "show", "id": "C012", "path_filter": "<optional substring>"}
  {"tool": "log_file", "path": "<repo path>"}
  {"tool": "blame", "path": "<repo path>", "start": <int>, "end": <int>}
  {"tool": "grep_recent", "pattern": "<text>"}   (ALL merged PRs of the 90 days before the fix, not only the candidates;
                                                  new matches get IDs R001..)
or the final answer:
  {"final": true, "writer": "<Cxxx|none>", "writer_quote": "<exact added line from its diff>", "trigger": "<Cxxx|none>",
   "trigger_quote": "<exact added or removed line from its diff>", "confidence": "high|medium|low", "cause_absent": true|false}
Use at most 14 tool calls. If no candidate's diff shows the mechanism, answer with cause_absent true and none."""


class Fix:
    def __init__(self, fix, quotes):
        self.fix = fix
        self.sha, self.parent = fix_commit(fix)
        self.amap = ancestry_map(self.parent)
        o = sources(fix) or {}
        import pool_p1
        n = pool_p1.new_sources(fix)
        merged = []
        for L in [pool(o)] + [n.get(s, []) for s in ('log_L', 'imports', 'deps')] + [sum(o.values(), []), n.get('dir_hist', [])]:
            for p in L:
                if p not in merged and p in self.amap and p != fix:
                    merged.append(p)
        self.cands = merged[:CAP]
        order = {s: i for i, s in enumerate(git('rev-list', '--first-parent', '-n', '5000', self.parent).split())}
        self.cands.sort(key=lambda p: order.get(self.amap[p], 10 ** 9))   # newest first; the judge sees no source order
        self.ids = {f'C{i + 1:03d}': p for i, p in enumerate(self.cands)}
        self.rid = {p: k for k, p in self.ids.items()}
        self._diff = {}
        meta = load_meta().get(fix, {})
        files = changed_files(self.sha)
        code = [f for f in files if not J.TEST.search(f)]
        tests = [f for f in files if J.TEST.search(f)]
        self.files = files
        self.fix_text = strip_text(f"{git('log', '-1', '--format=%s', self.sha).strip()}\n{(meta.get('body') or '')[:1500]}", quotes)
        self.fix_diff = git('diff', '-U3', '-w', self.parent, self.sha, '--', *code)[:12000] if code else ''
        self.test_diff = git('diff', '-U2', self.parent, self.sha, '--', *tests)[:4000] if tests else ''

    def diff(self, pid):
        if pid not in self._diff:
            self._diff[pid] = git('show', '--format=', '-U2', self.amap[self.ids[pid]])
        return self._diff[pid]

    def grep_recent(self, pat):
        import datetime as dt
        since = (dt.datetime.fromisoformat(git('log', '-1', '--format=%cI', self.parent).strip()) - dt.timedelta(days=90)).date().isoformat()
        found = []
        for line in git('log', '--first-parent', f'--since={since}', '--format=%s', '-G', re.escape(pat), self.parent).splitlines():
            m = PR_RE.search(line)
            if m and m.group(1) in self.amap and m.group(1) != self.fix:
                pr = m.group(1)
                if pr not in self.rid:
                    k = f'R{sum(1 for x in self.ids if x.startswith("R")) + 1:03d}'
                    self.ids[k] = pr; self.rid[pr] = k
                found.append(f"{self.rid[pr]} {git('log', '-1', '--format=%cs', self.amap[pr]).strip()} {strip_text(line)[:100]}")
        return f"{len(found)} PRs in the 90 days before the fix change a line matching it:\n" + '\n'.join(found[:30])

    def listing(self):
        lines = []
        for k, p in self.ids.items():
            subj = strip_text(git('log', '-1', '--format=%s', self.amap[p]).strip())
            lines.append(f"{k} {git('log', '-1', '--format=%cs', self.amap[p]).strip()} {subj[:110]}")
        return '\n'.join(lines)

    def tool(self, req):
        t = req.get('tool')
        if t == 'grep':
            pat = str(req.get('pattern', ''))
            if len(pat) < 3:
                return 'pattern too short'
            hits = [k for k in self.ids if any(pat in l for l in self.diff(k).split('\n') if l[:1] in '+-' and not l.startswith(('+++', '---')))]
            return f"{len(hits)} candidates change a line containing it: {', '.join(hits[:40])}" + (' ...' if len(hits) > 40 else '')
        if t == 'show':
            k = req.get('id')
            if k not in self.ids:
                return 'unknown id'
            d = self.diff(k)
            pf = req.get('path_filter')
            if pf:
                parts = re.split(r'(?=^diff --git )', d, flags=re.M)
                d = ''.join(x for x in parts if pf in x.split('\n', 1)[0])
            return d[:6000] + ('\n[truncated]' if len(d) > 6000 else '')
        if t == 'log_file':
            path = str(req.get('path', ''))
            out = []
            for line in git('log', '--first-parent', '--format=%H', '-n', '40', self.parent, '--', path).split():
                pr = next((p for p, s in self.amap.items() if s == line), None)
                out.append(self.rid.get(pr, '(other PR, not a candidate)'))
            return ', '.join(out) or 'no history'
        if t == 'grep_recent':
            pat = str(req.get('pattern', ''))
            return 'pattern too short' if len(pat) < 4 else self.grep_recent(pat)
        if t == 'blame':
            path = str(req.get('path', ''))
            try:
                a, b = int(req.get('start')), int(req.get('end'))
            except Exception:
                return 'bad range'
            shas = re.findall(r'^([0-9a-f]{40}) \d+ \d+', git('blame', '-w', '--line-porcelain', '-L', f'{a},{min(b, a + 80)}', self.parent, '--', path), re.M)
            inv = {s: p for p, s in self.amap.items()}
            res = [self.rid.get(inv.get(s), '(not a candidate)') for s in shas]
            return ', '.join(f'line {a + i}: {r}' for i, r in enumerate(res)) or 'no blame'
        return 'unknown tool'


def call(transcript):
    p = subprocess.run(['claude', '-p', '--model', 'claude-sonnet-5-5', '--effort', 'medium', '--tools', '', '--strict-mcp-config',
                        '--setting-sources', '', '--no-session-persistence', '--system-prompt', SYSTEM, '--output-format', 'json'],
                       input=transcript, capture_output=True, text=True, cwd='/tmp/llm-worker-empty', timeout=900)
    try:
        r = json.loads(p.stdout)
    except Exception:
        return None, 0, p.stdout[-500:]
    t = r.get('result', '') or ''
    obj = J.extract(t, 'final') or J.extract(t, 'tool')
    return obj, r.get('total_cost_usd', 0) or 0, t   # cost is counted even when the output is invalid


def run(fix, quotes, run_no, hunt_pick=None):
    F = Fix(fix, quotes)
    if not F.cands:
        return {'fix': fix, 'origin': None, 'note': 'no candidates', 'usd': 0}
    transcript = (f"# Fix\n{F.fix_text}\n\n## Fix diff\n```diff\n{F.fix_diff}\n```\n" + (f"\n## Fix test diff\n```diff\n{F.test_diff}\n```\n" if F.test_diff else '')
                  + f"\n# Candidates ({len(F.ids)}, newest first)\n{F.listing()}\n")
    if hunt_pick and hunt_pick in F.rid:
        transcript += (f"\n# Task focus (trigger hunt)\nA first review attributed this bug to {F.rid[hunt_pick]}, which WROTE the faulty code long before "
                       "the fix. Check whether that code was already failing for users, or whether a LATER change (exposure trigger) made it "
                       "fail. Use grep_recent with identifiers, flags, components and config keys from that code to find such a change.\n")
    transcript += "\n# Start. One JSON object per turn.\n"
    usd, tools, out = 0.0, 0, None
    steps = MAX_TOOLS + 3
    for step in range(steps):
        if step == steps - 1:
            transcript += "\n[system] This is your last turn. Output the final answer JSON now.\n"
        req, c, rawtext = call(transcript)
        usd += c
        if req is None:
            transcript += f"\n< {rawtext[-400:]}\n[system] That was not a single valid JSON object with \"tool\" or \"final\". Output exactly one JSON object.\n"
            continue
        if req.get('final') or tools >= MAX_TOOLS or usd > MAX_USD:
            if req.get('final'):
                out = req
                break
            transcript += f"\n> {json.dumps(req)}\n[system] Budget exhausted. Give the final answer now.\n"
            tools = MAX_TOOLS
            continue
        tools += 1
        res = F.tool(req)
        transcript += f"\n> {json.dumps(req)}\n{res}\n"
    if not out:
        return {'fix': fix, 'origin': None, 'note': 'no final answer', 'usd': usd, 'tools': tools, 'pool_size': len(F.cands), 'hunt': bool(hunt_pick)}
    # same hard checks as judge_v2 (ADJUDICATION-MAS §3 + fix 3)
    fix_idents = set(re.findall(r'[A-Za-z_][A-Za-z0-9_]{7,}', F.fix_diff))
    fix_added = [J.norm(l) for l in F.fix_diff.split('\n') if l.startswith('+') and not l.startswith('+++')]
    fix_changed = set(J.norm(l) for l in F.fix_diff.split('\n') if l[:1] in '+-' and not l.startswith(('+++', '---')))
    reasons = {}
    def valid(role):
        k = out.get(role)
        if k not in F.ids:
            return None
        q = J.norm(out.get(f'{role}_quote'))
        if len(q) < 12 and q not in fix_changed:
            reasons[role] = 'short_quote'; return None
        lines = F.diff(k).split('\n')
        added = [l for l in lines if l.startswith('+') and not l.startswith('+++')]
        removed = [l for l in lines if l.startswith('-') and not l.startswith('---')]
        ok = (any(q in J.norm(l) for l in added) or (any(q in J.norm(l) for l in removed) and any(q in a for a in fix_added))) if role == 'writer' \
             else any(q in J.norm(l) for l in added + removed)
        if not ok:
            reasons[role] = 'quote_not_found'; return None
        if role == 'writer':
            fc = set(git('show', '--name-only', '--format=', F.amap[F.ids[k]]).split())
            if not (fc & set(F.files)) and not (set(re.findall(r'[A-Za-z_][A-Za-z0-9_]{7,}', F.diff(k))) & fix_idents):
                return None
        return F.ids[k]
    w, t = valid('writer'), valid('trigger')
    if w and t and t != w:
        order = git('rev-list', '--first-parent', F.parent).split()
        if order.index(F.amap[t]) > order.index(F.amap[w]):
            t = None
    origin = None if out.get('cause_absent') is True else (t or w)
    return {'fix': fix, 'origin': origin, 'writer': w, 'trigger': t, 'confidence': out.get('confidence'),
            'cause_absent': out.get('cause_absent'), 'reject_reasons': reasons, 'writer_quote': out.get('writer_quote'),
            'trigger_quote': out.get('trigger_quote'), 'tools': tools, 'usd': usd, 'pool_size': len(F.cands), 'run': run_no,
            'hunt': bool(hunt_pick), 'hunt_pick': hunt_pick}


if __name__ == '__main__':
    os.makedirs('/tmp/llm-worker-empty', exist_ok=True)
    name, run_no = sys.argv[1], int(sys.argv[2])
    T = J.dev_sets(name)
    only = sys.argv[sys.argv.index('--only') + 1] if '--only' in sys.argv else 'all'
    fixes = sorted(T)
    if only == 'misses':
        P = json.load(open(HERE + 'pool-p1-window86.json'))
        fixes = [f for f in fixes if f in P and not (set(pool(P[f]['old'])) & T[f]['truth'])]
    hunt = {}
    if only in ('judge-none', 'hunt'):
        import cascade_v3
        J1 = cascade_v3.judge_answers(name)
        if only == 'judge-none':
            fixes = [f for f in fixes if not J1[f]['origin']]
        else:
            hunt = {f: J1[f]['origin'] for f in fixes if J1[f]['origin'] and cascade_v3.needs_hunt(f, J1[f])}
            fixes = sorted(hunt)
    lim = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else None
    if lim:
        fixes = fixes[:lim]
    out = HERE + f'results-p3-{name}-{only}-run{run_no}.jsonl'
    if name == 'holdout' and '--final-holdout' not in sys.argv:
        sys.exit('holdout runs only with --final-holdout after the freeze')
    done = {json.loads(l)['fix'] for l in open(out)} if os.path.exists(out) else set()
    def work(f):
        try:
            r = run(f, tuple(T[f]['quotes']), run_no, hunt_pick=hunt.get(f))
        except Exception as e:
            r = {'fix': f, 'origin': None, 'note': f'error {e}', 'usd': 0}
        r['truth'] = sorted(T[f]['truth'])
        with open(out, 'a') as fh:
            fh.write(json.dumps(r) + '\n')
        print(f, 'origin', r.get('origin'), 'truth', r['truth'], 'tools', r.get('tools'), f"${r.get('usd', 0):.3f}", flush=True)
    with ThreadPoolExecutor(2) as ex:
        list(ex.map(work, [f for f in fixes if f not in done]))
