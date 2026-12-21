# Agent PR check (MAS): work log

This is the old work log of the workflow, as written during the work (2026-10-15 to 2026-10-27). It keeps internal
names (MAS = the multi-agent reviewer, FA = an old reproduction step) and old budget gates. The current notes are in
[../../n8n-workflows/AGENT-PR-CHECK-MAS.md](../../n8n-workflows/AGENT-PR-CHECK-MAS.md).

A copy of "Agent PR check": our multi-agent reviewer (MAS, reviewer v1) replaces the "Impact reviewer"; an optional step
reproduces the top finding with our FA pipeline. The first workflow ("Agent PR check") and its runs stay valid.
Version names (reviewer v1, v3, v4): see [method/RESULTS.md](../RESULTS.md#version-names). Reviewer v4 is the
current reviewer. Draft only; nothing goes to GitHub (GitHub: GET only).

## Files
Paths are relative to `n8n-workflows/`.
| File | What it does |
|---|---|
| `build_agent_pr_check_mas.py` → `agent-pr-check-mas.json` | Workflow "Agent PR check: multi-agent review" (was "Agent PR check (MAS)"), id `AgentPrCheckMas1`, webhook `POST /webhook/agent-pr-check-mas`. Same CI stages and CI sub-workflow as the first workflow |
| `code/evidence_mas_tail.py` | MAS part of the draft. The builder appends it to the CI part of `code/evidence_comment.py` (one source for the CI section) |
| `mas-service/mas_service.py` | Host service (stdlib HTTP on a Unix socket). `POST /review`, `GET /review/<id>`, `POST /reproduce`, `GET /reproduce/<id>`, `GET /health`. One job at a time |
| `mas-service/relay.py` + compose service `mas-relay` | `http://mas-relay:8093` (compose network only, no published port) → `mas-service/run/mas.sock`. The host firewall drops container → host traffic |
| `research/.../mas-exec/prcheck_run.py` | Runtime wrapper of `run.py` (pattern of `run_detect.py`), FA via `fa_verify.py` (pattern of `fa_slice.py`). No frozen file changed |
| `deploy-agent-pr-check-mas.sh`, `code/test_agent_pr_check_mas.py` | Deploy (tests, build, import, publish, relay); tests (evidence, quota gate, env check, service stub) |

New dirs: `ci-work/prcheck-git` (bare; `n8n-history` objects as read-only alternate); `ci-work/prcheck/` (prep C: trees in `mx/`,
own `.pnpm-store`, own `turbo-cache`); `mas-exec/prcheck-out/{l1,s0,fa}` (outside the `out-*` and `fa-out/[0-9]*` globs).

## How it works
1. Allowed PRs: open PRs, and PRs merged on or after 2026-10-04. Other PRs and PRs in an evaluation set get one generic message.
2. Prep: open PR → `refs/pull/<n>/merge` (no merge ref → PR head on its merge base); merged PR → its merge commit (the file
   count must equal GitHub's). One-parent commit with the same tree, then the existing `prep.sh` with `C=ci-work/prcheck`.
3. Review: `run.py` with reviewer v1 as evaluated (prompts_l1, agent budget $6, max 16 refuters) with the skeleton lenses GEN-1, GEN-2,
   L-contracts, L-logic (+ GEN-fill). Top 3 = `reviewers/mas_exec.ranked()`. CONFIRMED_BY_EXECUTION counts as measured only
   if the harness re-run is ok; the text follows `rerun.kind` (regression / new behaviour).
4. Reproduce (`"reproduce": true`): FA verifier on the top alert of the last done review (by key), harness replay, oracle check. No tip replay.
5. Gates: quota (W ≥ 0.88 before Thu 15 Oct 19:00, ≥ 0.78 after; W = max(reading W, operatorW) until the reading's weekly
   reset; a reading older than 30 min needs `operatorW`); guard thread → QUOTA_STOP (also before dedup); cap $40 per PR
   (reserve-based; agents, dedup and FA count); no `ANTHROPIC_*` key, token or base URL in the environment; paid only with `--allow-paid`.

## How to run (real run, after code review)
1. `cd n8n && ./deploy-agent-pr-check-mas.sh --restart` when n8n is idle. Check that the next execution has the new
   `workflowVersionId`; once a restart right after publish still ran the old version, and a second restart fixed it.
2. `python3 mas-service/mas_service.py --allow-paid` (host process; keep it running, e.g. in tmux).
3. `curl -X POST localhost:5678/webhook/agent-pr-check-mas -H 'content-type: application/json' -d '{"pr": 40218, "operatorW": 0.6, "reproduce": true}'`
   Other fields as in the first workflow: `maxJobs`, `budgetMinutes`, `jobTimeoutMinutes`, `onlyJobs`. Draft: `drafts/agent-pr-check/pr-<n>-mas-<time>.md`.
4. Without n8n: `python3 prcheck_run.py review <pr> [--go] [--w-now W]`, `result <key>`, `reproduce <key> 1 [--go]`.

## Reviewer v4 mode (current reviewer; code name l3.1; 2026-10-27)
Request field `"reviewer": "l3.1"` (default `"l1"`, as before). Path: webhook → mas-service (`--reviewer l3.1`) →
`prcheck_run.py review <pr> --reviewer l3.1` → `prcheck_l3v1.py` → the reviewer v4 per-PR run (`l3v1.py` + `l3_run.py`, frozen,
patched in memory only) on the prcheck trees (`C=ci-work/prcheck`). Output: `mas-exec/prcheck-out/l3v1/<key>/`.
- Stages: P0 facts ($0: S0, dossier, jobs), P1 idea agents, P2 merge, P3 a test per idea + harness replay on PR and base,
  P4 tracer, P5 show rule + top-3 cap. No FA reproduction step (reviewer v4 tests each finding itself).
- Gates: same as the reviewer v1 mode. Quota W stop 0.78 (start gate, guard thread, and the reviewer v3 code check before
  each agent; H pause 0.55); no `ANTHROPIC_*` variable; paid only with `--allow-paid` (service) or `--go` (CLI). Cap $14 per PR = reviewer v4 `CAP_PR` $13
  (idea agents, provers, intent checks, tracer; reserve-based) + $1 for duplicate-pair checks. Expected about $7.5.
- Draft: "Test-backed findings" = the top-3 alerts with state SHOWN-T (tier T): problem, test file path, test code (max 40
  lines), "fails on PR, passes on base". Then a folded `<details>` "Untested findings (N)": tier U, tier R, a T test that the
  reviewer v4 tier rules ranked down, and alerts below the top 3. The CI section stays the same.
- Evaluation-set guard now also covers set 1 (newset-run), set 2 (newset2-run-v1), h2h, the idea checks and the cubic data.
- Without n8n: `python3 prcheck_run.py review <pr> --reviewer l3.1 [--go] [--w-now W]`; `result <key> --reviewer l3.1`.
- Tests: `code/test_agent_pr_check_l3v1.py` (routing, draft layout, result files, env check, cap, quota refusal).
- Checks ($0, 2026-10-27): dry run #41937 (key 41937-8addd396, merge commit, probe VERIFIED, 6 agents planned:
  GEN, READERS, TEST-FIRST, DELETED, L-STORED-DATA, L-INTENT; no agent ran). n8n stub run, execution 9202 (new version
  2fc9d755), success: STUB-pr-41937-mas-20261027134546.md. 9198 and 9200 ran the version before the wording fix (9200 after
  a restart that did not load the new version; a second restart fixed it again). Do not use stub runs as screenshots.
- Paid run (2026-10-27): #41937 through n8n, reviewer v4, job rev-41937-20261027135426-d8e5, status done. $5.53,
  965 s, 9 ideas, 5 alerts (all with a test that fails on the PR and passes on the base), 3 shown. Draft:
  `drafts/agent-pr-check/pr-41937-mas-20261027134824.md`. Nobody checked if the 3 shown alerts are real bugs.

Exact run command (real run; n8n idle; operatorW = the current weekly value from /usage). First, on the host (tmux):
`cd n8n && python3 mas-service/mas_service.py --allow-paid`, then:
`curl -X POST localhost:5678/webhook/agent-pr-check-mas -H 'content-type: application/json' -d '{"pr": 41937, "reviewer": "l3.1", "operatorW": 0.6}'`

## Cost and time per PR (estimate)
- MAS: earlier reviewer v1 runs, skeleton roles: median $8 (p90 $14) for mapper + generators; refuters median $0.45, max $1.19
  (median 4 sent). Expected $10–20, cap $40. FA: one verifier, max $6. Dedup about $0.2 (now in the cap).
- Time: prep with cold caches 3.5 min (#40218), S0 2 min; MAS median 30 min, max 4 h; FA 10–30 min. CI as in the first workflow; the MAS starts after CI.

## Checks done ($0, 2026-10-15)
- `prcheck_run.py check`: VALIDATION, DETECT, C2 hashes clean; prcheck dirs outside the evaluation globs; env clean.
- Dry review #40218 (cold): merge commit, 10 files = GitHub, install 0 / build 0 on both sides, 3 probes VERIFIED, 4 lenses.
  After it, no file in `ci-work/mx/`, `ci-work/pnpm-store` or `ci-work/turbo-cache` was newer than the start.
- Refusals: a PR merged before the cutoff and a PR in an evaluation set get the same message. Dedup guard: refused at QUOTA_STOP and at the cap.
- Tests: 11 new + 40 existing pass. n8n: execution 9187 (stub, `reproduce: true`) success; the draft starts with the STUB banner.
  Executions 9179/9183 (real service, dry) and 9181 (stub) are from the first round; do not use the stub runs as screenshots.

## Open problems
1. mas-service is a manual host process (no systemd unit). If it stops, a running job goes on, but polls get 503 from the relay.
2. F3 (low, not done): the relay has no shared secret; every container in the compose network can start a job (inside the gates).
3. The MAS reviews the merge ref; CI runs on the head commit. An open PR's merge ref changes when the base moves (new key, new cap).
4. A running dedup call is not stopped by QUOTA_STOP (only a new one). Trees stay in `ci-work/prcheck/` (4.7 GB now); no cleanup.
5. Not yet verified: a real quota stop, prep of an open PR (only its fetch was checked). A paid reviewer v4 run is done (see the reviewer v4 mode).

## Fix round (2026-10-15, from AGENT-PR-CHECK-MAS-REVIEW.md)
- F1 operatorW never lowers a known W (until its `W_resetsAt`). F2 env check in service, worker and dedup; dedup in the cap,
  refused after QUOTA_STOP. F4 dirs → `prcheck-out/`. F5 prep `C=ci-work/prcheck` (asserted in the patched text; verified).
- F6 date cutoff first, set check second, one message. F7/F8 agent budget $6 as evaluated, cap $40; trail shows cap, budget,
  capped agents; "Not checked" lists capped agents. F9 summary read first; a stale FAILED is renamed before a resume.
- F10 reproduce uses the key of the last done review. F11 merged PR: file count of the merge commit must equal GitHub's
  (the review's "parent = API base sha" test fails for every squash merge: #40218 and #41069 both differ).
- F12 confirmed text from `rerun.kind`. F13 STUB banner + `summary.stub`. F14 S0-skipped → status `skipped`, note shown.
- F15 "that the test checks the claim is a model claim"; UNREFUTED = "no harness re-run". F16 guard errors stop the run.
- Canvas notes 1, 5, 6 show the cutoff, budgets, cap and gates. `usd_so_far` uses the newest key by mtime. Tip replay removed.

## Wording round (2026-10-15, from WORKFLOW-WORDING-REVIEW.md; built and tested, NOT deployed)
- MAS = our multi-agent reviewer; FA = our reproduction step. On the canvas only plain words: title sticky (in / our part /
  out / never), notes 1-8 and node names as in the review part B; workflow name "Agent PR check: multi-agent review".
- Layout: each poll loop on one row (wait + poll at y 160); reproduction result at y 300; notes do not cover nodes.
- Draft: 3-line summary on top (CI result, top finding + measured/model claim, cost); "DRY RUN: k of n CI jobs" with onlyJobs;
  plain labels (disproved / not disproved, not tested / test fails on PR, passes on base; "found by N independent agents";
  "Expected-behaviour check"); no "n/a" or "None" lines. The first workflow and this draft: "CI plan (code, no LLM)"; the failed CI line names
  the jobs ("1 of 6 jobs failed: Backend Unit Tests").
- Stub rule: a stub review, a stub reproduction or a STUB note gives the banner, `summary.stub`, and a `STUB-` file name;
  a dry review gives `DRY-`. Old drafts renamed: STUB-pr-41069-mas-20261015103421, STUB-pr-40218-mas-20261015110210,
  STUB-pr-40218-mas-20261015110515, DRY-pr-41069-mas-20261015103215/103718. Execution 9185 had no banner because it ran
  the previous published version (732c…, from before the banner fix); the restart right after publish did not load the new one.
