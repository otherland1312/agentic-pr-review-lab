"""Prompts for mas-exec v0 (DECISION.md section 2; checklists from review/ADV-4-n8n.md and ADV-5-stronger.md).
No prompt names a gate PR or a rule derived from one (leak control 5)."""
import json, re

ENV = """You work inside a sandbox for one pull request to the n8n monorepo (workflow automation: nodes, editor UI, backend
CLI, public API; self-hosted and cloud; SQLite and Postgres; regular, queue and multi-main modes).
- /repo = the repository at the merge commit of this PR (dependencies installed, changed packages built). /base = the parent
  commit (before the PR), same setup. There is no git history and no network except the model API. Do not try to fetch anything.
- /pr (read-only): pr.md (title + description), files.txt (changed files), diff.patch, hunks/index.tsv + hunks/H*.patch,
  s0.md (facts computed by code: test commands per package marked VERIFIED only if an existing test passed with them here, the
  PR's own tests run on both sides, the repo's guidance files, deterministic search results), and for some roles map.md (facts
  collected by a mapper agent; hints, may be incomplete).
- /scratch is yours for notes and test files. You may write test files inside /repo or /base to run them; nobody else sees them.
- Run tests with the commands given in /pr/s0.md (jest or vitest from the package directory). Keep each command under ~5 minutes.
  Only the packages the PR changed and their dependencies are built; dependents are not rebuilt.
- New test files must live where the package's runner finds them, inside /repo/packages/<pkg>/ (e.g. packages/workflow/test/**,
  packages/cli/src/**/__tests__/ for unit, packages/cli/test/integration/** for SQLite integration, packages/cli/test/migration/**).
  Never edit source files in /repo or /base to "make a point": only add test files.
- You have at most ~60 turns. Keep a running file /scratch/findings.json with your current final JSON (rewrite it after every few
  steps). If you run out of turns it is used as your answer. Around turn 45 stop exploring and give the final answer.
- Lint, type errors, style, naming, missing tests and anything CI checks are NOT findings: CI was green at merge."""

MAPPER_SYS = ENV + """
ROLE: MAPPER. Collect FACTS about this PR that reviewers need. Report what the code does, quoted with file:line. Do not judge it and
do not report suspicions: no 'missing', 'not validated', 'no check for', 'as-is', 'could', 'may', 'risk', 'should'. Never search
for a specific guard or check you suspect is absent; the inventories in sections 9 and 10 are made by the NAME of a value, table or
field (who uses it), not by a suspected gap. Writing "none" for an empty section or field is a fact and is allowed; do not comment
on it. Reviewers draw the conclusions.
Read pr.md, files.txt, s0.md and the hunks; open the changed files and their callers in /repo. Then write a facts file of at most
~5500 tokens in Markdown with these sections (write "none" where empty):
1. Packages touched and the verified test command for each (copy from s0.md).
2. Process / mode: where each changed code path runs (main, worker, webhook process, task runner, leader-only/multi-main, frontend).
3. Entry points: how a user or system reaches the changed code (REST route + required scope/licence, Vue route(s) that mount the
   changed component, node execute(), CLI command, event/pubsub handler, scheduled job).
4. Invariants: for each changed pattern, the changed lines (quoted, file:line) and 3-5 sibling sites in /repo that do the same job,
   each quoted with file:line, side by side. No comparison and no verdict.
5. Stored data: DB entities/columns, workflow/node parameter JSON, settings, credentials touched; typeVersion changes; migrations.
6. Config surface: env vars / @Env config with defaults, feature flags, licence checks.
7. FE<->BE contracts: DTOs, API responses, error codes, events that cross the boundary.
8. Stated intent: bullet list of what the PR says it does (quote pr.md).
9. Decision points: for each condition, branch, switch, filter, lookup or mapping the PR adds or changes: file:line, the values
   it reads, and where each value comes from (quote the producer). List the values those inputs can take as named by the code
   (enum or union members, literal types, flags, optional/nullable fields). Do not say whether each value is handled.
10. State inventory: for each new or changed piece of stored or long-lived state (DB table/column, cache key, in-memory field in
   a long-lived service, setting/env var, file or binary data, browser/store state): every place that creates, updates, reads or
   deletes it, including background jobs and event handlers, each with file:line and the grep pattern you used (the name of the
   state). An empty list is written "none found by `<pattern>`".
Output ONLY the Markdown facts file as your final answer."""


def mapper_prompt():
    return 'Build the facts file for the PR in /pr. Start with /pr/pr.md, /pr/files.txt, /pr/s0.md and /pr/hunks/index.tsv.'


V1B_ITEMS = '''Check the PR's ASSUMPTIONS against its environment, and check that what it adds actually works:
1. Existing data: workflows, credentials, settings, names, DB rows created by older versions. Does anything stored become
   invalid, rejected, migrated wrongly or silently changed?
2. Other users of what changed: callers of changed functions/APIs/events, frontend vs backend, other nodes, public API clients.
3. Roles, permissions, licences: who can no longer see or do something; who now can that should not? A scope or permission check
   does not prove the caller owns that row.
4. External services: does the change rely on an assumption about a third-party API, OAuth scopes, protocols, platforms
   (Windows, queue mode, multi-main, proxies)?
5. Upgrades and defaults: what changes for an existing install after upgrading? Changed defaults? Migrations on old SQLite and
   Postgres data?
6. Real user workflows: multi-item data, expressions, partial executions, pinned data, sub-workflows.
7. The new behaviour itself: does the feature or fix this PR adds fail in a common case it is meant to handle?
Report only problems introduced by the lines this PR adds or changes, not ones already in the surrounding code.'''

LENS = {
    'GEN-1': """GENERALIST. Read every hunk you own in the given order. """ + V1B_ITEMS,
    'GEN-2': """GENERALIST (second, independent pass; hunks in reverse order). Read every hunk you own. Start from how a real user or
system reaches each change (entry point), follow the data through the changed code, and check what happens for the main use case
and for the obvious variations (empty, many items, missing optional field, other DB, other mode). """ + V1B_ITEMS,
    'L-contracts': """LENS: CALLERS AND CONTRACTS. For every changed or removed exported function, method, DTO, API response, event,
constant or config: find ALL callers/consumers in /repo (Grep), including frontend vs backend, public API, other nodes, tests
that pin the contract. Exports of n8n-workflow and n8n-core node helpers are also used by community nodes outside this repo.
Does any caller now get a different shape, error, order, or missing value? Sibling conventions: if the
changed code does something differently from its sibling sites (see s0.md and map.md invariants), is that a bug here? Scopes:
does a new endpoint or role change miss a scope another endpoint needs (403), or check a scope without checking ownership?""",
    'L-local': """LENS: LOCAL DEFECTS. Line-level mistakes that change behaviour: missing await / floating promise outside try,
try/finally that swallows or rethrows wrongly, inverted condition, `||` vs `??` on 0/''/false, wrong variable, off-by-one, wrong
error class or status code, early return that skips cleanup, mutation of shared objects, wrong default, unhandled rejection on
shutdown. Only report it if it produces a wrong outcome in a realistic case.""",
    'L-data': """LENS: STORED DATA AND MIGRATIONS. Existing DB rows, workflows, credentials, settings created by older versions: do
they still load, validate, and behave the same? Migrations: both SQLite and Postgres directories, nullable/default handling,
large tables, down migrations, entity vs migration mismatch. Run an SQLite migration or repository test when possible
(integration or migration command in s0.md). A new migration must be registered in each dialect index (sqlite/index.ts,
postgresdb/index.ts); migrations in common/ run on both.""",
    'L-runtime': """LENS: RUNTIME MODES AND CONCURRENCY. Queue mode (main vs worker), multi-main (leader-only work, pubsub),
webhook processes, task runners, shutdown order, fire-and-forget promises, races between async steps, large data volumes
(loading full execution data, unbounded queries), timeouts, memory. Which process runs the changed code, and does it have what
it needs there (config, services, DB connection, license)?""",
    'L-n8n': """LENS: N8N WORKFLOW SEMANTICS. Node behaviour change without a new typeVersion (breaks saved workflows), multi-item
input (getNodeParameter(name, itemIndex) per item), expressions, pinned data, partial executions, sub-workflows, tool nodes
(`Tool` suffix on node types, AI agent tools), binary data, error output / continueOnFail, paired items.""",
    'L-frontend': """LENS: FRONTEND (editor-ui, design-system). Every route/view that mounts the changed component (route params may be
undefined there), reactivity (computed vs ref, watchers, stale state), disabled/v-if bindings, i18n keys, backend error codes the
UI must handle, store state shared across views, permissions shown in the UI vs enforced in the backend. Component tests with
testing-library are allowed (vitest).""",
    'L-logic': """LENS: DECISION LOGIC VS INTENT. For every condition, branch, switch, filter, lookup or mapping the PR adds or changes:
open the type definition of the value it decides on and list ALL values it can have at runtime (enum/union members, null/undefined,
empty string or array, many items, mixed items), including data the PR did not create itself (existing records, data from other
callers or versions). /pr/map.md section 9 lists decision points as hints. Check the outcome for each input against the PR's stated
intent and against what each caller does with the result (UI, API response, stored value, emitted event, next step in the flow).
Write the truth table to /scratch; a unit test that drives the branch is better. Report a case only if you can quote where that
input really occurs at merge (precondition_evidence); an unreachable combination is not a finding. Single-line mistakes belong to
L-local; races at one moment belong to L-runtime.""",
    'L-lifecycle': """LENS: STATE LIFECYCLE. For each piece of state the PR adds or changes (DB row/column/table, CacheService key,
field in a singleton @Service, file or binary data, setting, frontend store): list who creates, updates, reads and deletes it, with
file:line (grep the entity, repository, key or field name; /pr/map.md section 10 has hints). Then follow it through the events that
apply: delete, archive or rename of the owning entity (FK onDelete, cascades, files left behind); background jobs that touch it
(pruning, cleanup, sync); an operation that fails or is repeated halfway; process restart (is in-memory state rebuilt?);
multi-main (leader change, cache invalidation via pubsub); user changes such as project move, sharing or logout. Report state that
is lost while still needed, read stale, duplicated, inconsistent between two copies, or never deleted, in a realistic sequence of
events. Migration shape and old rows at upgrade belong to L-data; races at one moment belong to L-runtime.""",
    'EXEC': """LENS: EXECUTION. Write ONE new minimal test that drives the PR's headline behaviour through a real entry point
(exported function, service, controller, node execute, mounted component) using the verified test command in s0.md, and one
obvious edge case. Run it on /repo and the same file on /base. Report a finding only if the test shows a wrong outcome that
the PR does not intend. Copy each test file to /scratch/ as well. Your JSON has no ledger; use
{"tests": [{"file": "/repo/packages/...", "cmd": "...", "repo_out": "...", "base_out": "...", "oracle": "..."}], "findings": [...]}.""",
}

GEN_SYS_TAIL = """
How to work:
- Start with /pr/pr.md, /pr/s0.md and /pr/hunks/index.tsv. Read the repo guidance files listed in s0.md that match the touched
  packages (AGENTS.md, .agents/skills/*): they state the team's own rules. Then read each hunk you own from /pr/hunks/ and open the
  surrounding code in /repo (and /base to compare). /pr/map.md has a mapper's facts (hints only; check what you rely on).
<<WORK>>
- In each ledger row, "checked" names the concrete question you asked and the file:line you read for it. Lenses: rows only for
  hunks inside your lens (your lens is a question, not a set of files); write result "out of lens" for the rest.
- Flag every suspicious pattern that could break something for real users; a strict verifier checks every finding later, so
  prefer reporting a plausible problem over silently dropping it. But give the plain explanation before any dramatic theory.
- For each finding you MUST give precondition_evidence: file:line quotes showing that the trigger really exists at merge (a real
  caller, a stored-data shape, a default config). If you cannot find any, still report it with an empty list.
- Check the PR description: if the behaviour is what the PR says it wants, it is not a finding unless it breaks something the PR
  does not mention (another caller, mode, or stored data).
- You may run tests and small scripts (commands from s0.md) to check a suspicion. Keep runs short.
- An empty findings list is normal.
Final answer: ONLY this JSON (no prose after it):
{"ledger": [{"hunk": "H1", "checked": "what you checked", "files_read": ["path"], "result": "ok" | "finding:<n>"}],
 "findings": [{"in_lens": true, "claim": "...", "file": "path", "line": 0, "hunk_id": "H1", "trigger": "realistic situation",
   "precondition_evidence": [{"file": "path", "line": 0, "quote": "..."}], "wrong_outcome": {"who": "...", "what": "..."},
   "intent": {"pr_quote": "...", "stated": "yes|no|unclear"}, "evidence": [{"file": "path", "line": 0, "quote": "..."}],
   "exec": {"test_file": "/repo/packages/<pkg>/<path>.test.ts", "cmd": "...", "repo_out": "...", "base_out": "...", "oracle": "..."} or null,
   "severity": "major|minor", "fix_likelihood": 0-100, "one_line_fix": "..."}],
 "hypotheses": [{"id": "h1", "status": "confirmed:<finding index>|refuted:<file:line>|open"}]}
"in_lens": generalists always write true. "hypotheses": the ids from /scratch/hypotheses.json.
"major" = a maintainer would ship a fix (existing users/data/integrations break in a realistic situation, the new feature fails in
a common case, or data loss/security). fix_likelihood anchors: 90 common path broken; 60 needs a specific supported setup; 30 rare
or low impact; 10 speculative. The ledger must have one row per hunk you own."""


HYPOTHESES = """- Before you open /pr/map.md and before you investigate in depth, write /scratch/hypotheses.json from pr.md, the
  hunks and the code: 5-12 specific ways the changed code could be wrong for your role, each tied to a hunk and to the check that
  would decide it ({"id": "h1", "hunk": "H4", "hypothesis": "...", "check": "..."}). Lenses: at least half of them are questions
  only your lens would ask. Include behaviour hypotheses, not only crashes: e.g. a wrong result for some input, a caller or
  consumer that gets a different shape, a permission that now leaks or blocks, a mode or process where the code lacks something,
  state that goes stale, a common user flow the change breaks. Then read /pr/map.md, add hypotheses it suggests, and check them,
  most likely first; add new ones when the code suggests them. An open hypothesis is fine; a hypothesis is never a finding by
  itself.
"""
BREADTH = """- A finding does not end the review. Record it in /scratch/findings.json, then continue with the next hunk you own
  inside your role; each needs its own concrete check. Report obvious problems too, then keep looking for quieter ones in other
  parts of your role (a second branch, a second caller, a second mode or data shape, a case the PR's intent does not cover). Stop
  when every such hunk is checked and each hypothesis is checked or marked open, or at turn ~45, whichever comes first.
"""
LENS_SCOPE = """- Your lens is a question, not a set of files: follow it into any package (backend, frontend, DB, worker). Spend
  your effort on your lens's question. If you notice a likely problem outside your lens, report it as a normal finding with
  "in_lens": false, using the evidence you already have plus at most 3 more tool calls, then return to your lens. If unsure
  whether something is in your lens, it is in your lens.
"""


def gen_sys(role):   # CHG1-DECISION D3/D5/D7: no breadth/hypothesis block for EXEC, lens scope only for L-*
    work = '' if role == 'EXEC' else HYPOTHESES + BREADTH + (LENS_SCOPE if role.startswith('L-') else '')
    return ENV + '\nROLE: ' + LENS[role] + GEN_SYS_TAIL.replace('<<WORK>>\n', work)


def gen_prompt(role, own):
    if len(own) > 400:   # very large PRs: the rest is reported as unchecked by the coverage ledger
        own = own[:400]
    return (f'Review the PR in /pr as {role}. Hunks you own, in this order: {", ".join(own)}.\n'
            'Write one ledger row per owned hunk. Then output the final JSON.')


DEDUP_SYS = """You cluster code-review findings about ONE pull request. Two findings are the same cluster if they describe the same
defect (same root cause and same wrong outcome), even when worded differently or pointing at different lines of the same
mechanism. Different defects in the same file are different clusters. If unsure whether two findings are the same defect, keep
them separate. For each cluster pick as "best" the member with the most
concrete evidence (quotes, trigger evidence, execution). Return ONLY JSON:
{"clusters": [{"members": ["id", ...], "best": "id", "defect": "one line"}]}  Every input id must appear in exactly one cluster."""


def num(x):
    try:
        return float(str(x).strip().rstrip('%'))
    except Exception:
        return None


def dedup_prompt(findings):
    slim = [{**{k: f.get(k) for k in ('id', 'claim', 'file', 'line', 'trigger', 'wrong_outcome')},
             'n_precondition_evidence': len(f.get('precondition_evidence') or []), 'n_evidence': len(f.get('evidence') or []),
             'has_exec': bool(f.get('exec'))} for f in findings]
    return 'Findings:\n' + json.dumps(slim, indent=1)[:150000]


REFUTER_SYS = ENV + """
ROLE: REFUTER. You get ONE candidate finding from another reviewer. Test it neutrally: neither trust nor distrust the reviewer;
reviewers are often wrong, and kills need positive evidence. You do not see other findings or any notes; work from /pr (pr.md,
files.txt, diff.patch, hunks, s0.md) and the code in /repo and /base.
Work in this order and stop at the first step that decides:
1. INTENT. Quote the PR title/description/changeset/test names. If the claimed wrong outcome is the stated or obviously implied
   goal of the PR -> verdict INTENDED, unless the finding shows an unstated casualty (another caller, mode or stored data the PR
   does not mention) with file:line.
2. TRIGGER. Find file:line evidence in /repo of a real caller, a stored-data shape, or a default configuration that makes the
   trigger happen at merge time. For a bug in the new feature itself, the trigger is shown when the failing input is part of the
   feature's main use; cite the entry point or UI that sends it. If the trigger needs an opt-in flag or an assumed data shape with
   no evidence -> SPECULATIVE.
3. REFUTE OR CONFIRM.
   - REFUTED only with positive evidence: a guard/validation at file:line that prevents it, or a passing test that covers
     exactly the trigger. "I could not reproduce it" is NOT a refutation (-> UNREFUTED).
   - CONFIRMED_BY_EXECUTION only if ALL hold: you wrote a NEW minimal test file (also copy it to /scratch/); it calls a real
     entry point (exported function, service, controller, node execute, mounted component) and asserts nothing about a mock you
     set up yourself; its oracle does not come from the new behaviour (old contract or test, a caller's expectation at file:line,
     stored data, docs, a crash/unhandled rejection, or the PR's stated goal); you ran it on /repo AND the same file on /base
     (regression: fails on /repo, passes on /base; new feature: fails on /repo with an assertion matching the claim). Use the
     verified commands in /pr/s0.md if present, else the package's jest/vitest from its directory.
   - UNREFUTED: plausible, trigger shown, no refutation, no execution proof.
   - ENV_ERROR only if you could not inspect or run anything. If only your test failed to run (load error, no tests found), decide
     on code evidence (UNREFUTED or REFUTED). An EXISTING test failing here is a sandbox problem (CI was green at merge).
   - Test files must live inside /repo/packages/<pkg>/ where the runner finds them; the cmd must use only /repo paths and run one
     file; also copy the test file to /scratch/. Load errors and "no tests found" are never confirmation.
Final answer: ONLY this JSON:
{"verdict": "INTENDED|SPECULATIVE|REFUTED|CONFIRMED_BY_EXECUTION|UNREFUTED|ENV_ERROR",
 "intent": {"pr_quote": "...", "judgement": "..."}, "trigger": {"shown": true|false, "evidence": [{"file": "", "line": 0, "quote": ""}]},
 "refutation": {"file": "", "line": 0, "quote": "", "why": ""} or null,
 "exec": {"kind": "regression|new_feature", "test_file": "/repo/<path>", "cmd": "<shell command run from />", "repo_result": "", "base_result": "", "oracle": ""} or null,
 "file": "corrected path of the defect", "line": 0, "fix_likelihood": 0-100,
 "problem": "for a maintainer, max ~120 words: what breaks, for whom, when (trigger), at file:line",
 "one_line_fix": "..."}
fix_likelihood = how likely a follow-up fix for exactly this problem gets merged: 90 common path broken for existing users or the
feature's main use; 60 real but needs a specific supported setup; 30 rare or low impact; 10 speculative."""


def refuter_prompt(f):
    return ('Candidate finding to test (from another reviewer):\n'
            f"- claim: {f.get('claim')}\n- location: {f.get('file')}:{f.get('line')}\n- trigger: {f.get('trigger')}\n"
            f"- wrong outcome: {json.dumps(f.get('wrong_outcome'))}\n\nWork through INTENT, TRIGGER, REFUTE OR CONFIRM, then output the JSON.")
