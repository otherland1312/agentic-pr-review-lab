# Agent PR check (MAS): our multi-agent reviewer in n8n

A copy of "Agent PR check": our multi-agent reviewer (MAS l1) replaces the "Impact reviewer"; an optional step reproduces
the top finding with our FA pipeline. v1 and its runs stay valid. Draft only; nothing goes to GitHub (GitHub: GET only).

## Files
| File | What it does |
|---|---|
| `build_agent_pr_check_mas.py` → `agent-pr-check-mas.json` | Workflow "Agent PR check: multi-agent review" (was "Agent PR check (MAS)"), id `AgentPrCheckMas1`, webhook `POST /webhook/agent-pr-check-mas`. Same CI stages and CI sub-workflow as v1 |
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
3. Review: `run.py` l1 as evaluated (prompts_l1, agent budget $6, max 16 refuters) with the skeleton lenses GEN-1, GEN-2,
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
   Other fields as v1: `maxJobs`, `budgetMinutes`, `jobTimeoutMinutes`, `onlyJobs`. Draft: `drafts/agent-pr-check/pr-<n>-mas-<time>.md`.
4. Without n8n: `python3 prcheck_run.py review <pr> [--go] [--w-now W]`, `result <key>`, `reproduce <key> 1 [--go]`.

## Cost and time per PR (estimate)
- MAS: earlier l1 runs, skeleton roles: median $8 (p90 $14) for mapper + generators; refuters median $0.45, max $1.19
  (median 4 sent). Expected $10–20, cap $40. FA: one verifier, max $6. Dedup about $0.2 (now in the cap).
- Time: prep with cold caches 3.5 min (#40218), S0 2 min; MAS median 30 min, max 4 h; FA 10–30 min. CI as v1; the MAS starts after CI.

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
5. Not yet verified: a paid run, a real quota stop, prep of an open PR (only its fetch was checked).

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
  "Expected-behaviour check"); no "n/a" or "None" lines. v1 and this draft: "CI plan (code, no LLM)"; the failed CI line names
  the jobs ("1 of 6 jobs failed: Backend Unit Tests").
- Stub rule: a stub review, a stub reproduction or a STUB note gives the banner, `summary.stub`, and a `STUB-` file name;
  a dry review gives `DRY-`. Old drafts renamed: STUB-pr-41069-mas-20261015103421, STUB-pr-40218-mas-20261015110210,
  STUB-pr-40218-mas-20261015110515, DRY-pr-41069-mas-20261015103215/103718. Execution 9185 had no banner because it ran
  the previous published version (732c…, from before the banner fix); the restart right after publish did not load the new one.
