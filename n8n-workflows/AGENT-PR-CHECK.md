# Agent PR check (n8n workflow)

One PR of github.com/n8n-io/n8n goes in. One draft evidence comment comes out, as a local file.
The workflow never writes to GitHub: it has no GitHub credential and sends only GET requests.
Decision: `research/2026-10-04-phase2/v3/next-steps-review/ADJUDICATION.md`, item (c), plan step 3.

## Nodes (left to right; each stage has a sticky note on the canvas)

| Stage | Node(s) | What it does |
|---|---|---|
| 1 PR in | `PR in` | Webhook `POST /webhook/agent-pr-check`, answers at once |
| 2 Fetch PR + diff | `Fetch PR`, `Fetch diff` | Unauthenticated GET of the PR and its files with patches |
| 3 CI plan | `CI plan`, `PR + plan`, `Pick CI jobs (cap)` | process-model `/pr/plan` names the jobs of n8n's CI. The cap selects jobs by a max count and a time budget. Every job that does not run is listed with a reason |
| 4 Run CI jobs | `Run CI jobs` (sub-workflow "Agent PR check: run CI jobs") | ci-executor runs the jobs in throwaway containers on a checkout of the head commit. A watchdog step stops each job at its limit. Polls every 30 s; waits up to the sum of all job limits + 10 min |
| 5 Impact reviewer | `Reviewer input`, `Impact reviewer`, `Review result` | One claude-bridge call (Opus 5.5, effort medium). Input: diff with new-file line numbers, CI results, log tails of failed jobs. Output: max 3 risks with file:line |
| 6 Evidence comment (draft) | `Evidence comment (draft)` | Markdown: "Measured and computed (no LLM)" with the CI result line, then "Model claims", "Not checked", "Trail" |
| 7 Store draft | `Draft as file`, `Store draft` | Writes `n8n/drafts/agent-pr-check/pr-<n>-<time>.md` |
| 8 Result | `CI clean?`, `Reviewer answered?` + 4 result nodes | Shows the outcome as the branch taken (see "Screenshot") |

Logic is in Python Code nodes: `code/pick_ci_jobs.py`, `code/reviewer_input.py`, `code/evidence_comment.py`.
Unit tests: `cd code && python3 -m unittest test_agent_pr_check` (19 tests; the Docker watchdog test runs only with `RUN_DOCKER_TESTS=1`). The generator is
`build_agent_pr_check.py` (`build_workflows.py` also calls it). Existing workflows are not changed.
`docker-compose.yml` has one new mount: `./drafts` → `/home/node/.n8n-files`, the only folder n8n 2.x file nodes can write.

## How to run it on a PR

1. Deploy (tests, build, import, publish, recreate only the n8n container): `./deploy-agent-pr-check.sh`
2. Start: `curl -X POST localhost:5678/webhook/agent-pr-check -H 'content-type: application/json' -d '{"pr": 40218}'`
3. Optional fields: `maxJobs` (default 6), `budgetMinutes` (40), `jobTimeoutMinutes` (25), `onlyJobs` (list of name parts, for dry runs).
4. Result: the draft file, and the execution in the n8n editor. **Screenshot:** green = the workflow ran. The CI result is the
   branch taken at "CI clean?"; the reviewer result is the branch at "Reviewer answered?". Show the draft next to the screenshot.
5. Run one PR at a time (parallel runs put several 8-CPU job containers on the host).

Inputs for the 3 real runs: `{"pr": 40218}`; `{"pr": 36318, "budgetMinutes": 60, "jobTimeoutMinutes": 45}` (its tests are in the full "Backend Unit Tests" job); one clean PR with default limits.

## Cost and time per PR (estimate)

- Reviewer: 1 call on the subscription. Dry run: 3.1k tokens in, 0.7k out, $0.03 list. Larger PRs with CI logs: about
  $0.10–0.50 list (the impact pilot measured $0.35 per PR). 3 PRs: below $1.5 list.
- CI: local compute only, no money. Fixed part: about 1 min (GitHub, plan, checkout 11 s, poll step 30 s, reviewer 10–60 s).
  Measured job times from earlier executor runs (warm cache): Install & Build 100 s, Typecheck 130 s, Format check 15 s,
  one frontend test shard 110 s. Expected: #40218 3–6 min (install fails on the lockfile in each job); a clean PR 10–25 min;
  #36318 20–45 min (full backend unit test suite). Hard limit for waiting: sum of job limits + 3 min per job + 10 min.

## Test results (2026-10-14)

- First round: dry run (PR #41069, `onlyJobs: ["validate"]`), all 13 nodes with success in 41 s (execution 9047).
  Results after the fix round: see "Fix round".
- The other workflows still run (the pilot poll after the n8n recreate: success). No mx-* container was touched.

## Open problems

1. If ci-executor restarts during a run, "Poll run" gets 404 (runs are in memory until they end). The execution is red
   and no draft is written. This is correct; start the PR again.
2. Job containers have network access (pnpm install needs the registry). They are not `--network none` like the gate.
   They run PR code as root and share `pnpm-store` and `turbo-cache` across runs: PR code can change the cache and so
   change the results of later runs (cache poisoning). The draft lists this under "Not checked".
3. The CI plan uses n8n's current workflow files, not the files at the PR's base. The checkout is the head commit, not the merge ref.
4. Job time estimates in the cap are fixed guesses per job type, not measured for each PR. Sharded test jobs count one by one.
5. Unauthenticated GitHub API: 60 requests per hour per IP (2 per run). The files API returns max 100 files; the draft says so.
6. The reviewer prompt is the impact-pilot prompt plus a CI section. It is not the frozen sealed-eval prompt.
7. Checkouts stay in `ci-work/runs/<id>/repo` (about 350 MB each without node_modules, owned by root). No cleanup yet.

## Fix round (2026-10-14, from AGENT-PR-CHECK-REVIEW.md)

- F1 (watchdog): `pick_ci_jobs.py` puts a watchdog step first in each job: `(sleep <limit>; echo ::watchdog::; kill -KILL -1) &`.
  At the limit it stops all processes in the container except PID 1; the step exits 137, the container ends, and the
  next job never shares the checkout with a live job. The executor limit is set 3 min later as a backstop.
  Tested: a unit test for the plan, and a Docker test that builds the script with the executor's own `jobScript()` and runs
  it in `n8n-ci-runner:26.5.1` (network none): exit 137 after 3 s, later steps did not run. The fallback was not necessary.
- F2: exit 137 with the watchdog marker, or no exit code, shows as "⏱ timed out"; the reviewer reads "timed out (not a test failure)".
- F3: the wait limit is now 10 min + Σ(job limit + 3 min), so the workflow does not stop while its run goes on.
- F4: the draft says "k of n selected jobs finished" and lists "Selected but not reached".
- F5: heading "Measured and computed (no LLM)"; the CI plan line says "computed by a model … not measured";
  jobs without local commands say "not run here (no local commands, e2e or GitHub API)".
- F6: a passed job with skipped external steps shows "passed (k steps skipped)"; "Not checked" says so.
- F7: a reviewer risk whose file is not changed, or whose line is not a numbered diff line, gets "⚠️ location not in diff".
- F8: new stage 8: `CI clean?` → "Result: selected CI jobs passed" / "Result: CI failed, partial or env error", and
  `Reviewer answered?` → "Result: reviewer answered" / "Result: no reviewer answer". "CI clean" = run done, every selected job passed.
- Small items: `classify()` matches "test" only at a word start ("latest" does not match); notes on executor restart (404) and cache poisoning added.
- Tests: 19 new + 10 existing pass, the Docker watchdog test included (RUN_DOCKER_TESTS=1). Redeployed (only the n8n container recreated).
- Dry run (execution 9056, sub-workflow 9057): PR #41069, `onlyJobs: ["validate"]`. 17 nodes ran with success in 41 s.
  `validate` passed in 0.2 s with the watchdog step. Branches taken: "Result: selected CI jobs passed", "Result: reviewer answered".
  Reviewer: 3.1k tokens in, 0.7k out, $0.01 list. Draft: `drafts/agent-pr-check/pr-41069-20261014204106.md`.
  Note: with `onlyJobs` only 1 of 34 jobs runs, so "CI clean" there means only that this one job passed.

### Fix round 2: toolchain of older PRs (2026-10-14)

- Problem: in the real runs, every job of #34914 and #36318 failed in about 12 s at `pnpm install` (`ELIFECYCLE … exit code 1`).
  Cause, from a local reproduction: the native module `isolated-vm@6.1.2` does not compile on Node 26.5.1 (the image).
  These PRs pin Node 24.18.0 (default in `.github/actions/setup-nodejs/action.yml`) and `pnpm@10.32.1` (`packageManager`).
  The pnpm version was not the cause: pnpm 12 already switched to 10.32.1 by itself. Node was the cause.
- Fix (in `pick_ci_jobs.py`; no change to the executor or the image): a "toolchain" step after the watchdog reads both
  pins from the checkout. If they differ from the image, it downloads the pinned Node (nodejs.org) and pnpm (npm) into the
  job container's `/tmp` and writes `/tmp/ci-env.sh`. Every later step loads that file first. With equal versions it does nothing.
- Test ($0, local Docker, the job script from the executor's own `jobScript()`): on the #34914 checkout,
  "toolchain: node 24.18.0 … pnpm 10.32.1", then `pnpm install --frozen-lockfile` exit 0 in 11 s (warm store).
  On the current upstream checkout (network none): no download, node v26.5.1, exit 0 (this is also a Docker unit test).
- New rule "setup failure": every job that ran failed in under 60 s with the same last log line. If the PR changes no
  dependency files (`package.json`, `pnpm-lock.yaml`, `pnpm-workspace.yaml`, `.npmrc`, `patches/`), the draft says
  "⚠️ environment failure (not the PR)" and the reviewer is told this is no evidence about the PR. If the PR changes such
  files (as #40218 does), the draft says "setup failure … the PR is a likely cause". The false branch is now named
  "Result: CI failed, partial or env error".
- Tests: 24 new + 10 existing pass, both Docker tests included (`RUN_DOCKER_TESTS=1`). Redeployed (no execution was running).
  Dry run (execution 9083, sub-workflow 9084): PR #41069, `onlyJobs: ["validate"]`, success; the toolchain step ran as a no-op.
- Not yet verified: a full real run of #34914 / #36318 with the new step. Other tools (e.g. a pinned Python) are not pinned.

### Fix round 3: #36318 setup (2026-10-14)

- Finding: the Node pin of #36318 was found. Its checkout pins Node 26.5.1 (setup-nodejs input default), the same as the
  image. The real causes, from a local reproduction with full logs:
  1. `pnpm install` failed. `@confluentinc/kafka-javascript@1.9.1` has no prebuilt binary for Node 26, and its source build
     fails. n8n's CI at that commit removes it from `pnpm.onlyBuiltDependencies` in a step of its own setup-nodejs composite
     action ("Skip Kafka native build"). The CI model keeps only that action's install and build commands, so the step did not run.
  2. `validate` failed in 1.3 s: `.github/scripts/owners/owners.mjs` does not exist at that commit. The CI plan comes from
     today's workflow files.
- Fix 1 (pin detection, as requested): the toolchain step looks for the Node pin in this order: setup-nodejs action input
  default (any input with "node" and "version" in its name, quoted or not), `.nvmrc`, `.node-version`, `package.json`
  `volta.node`, `engines.node` (exact versions only), the job's workflow file, then the CI plan. It logs the source.
  If no source has a pin and install or build fails, the log ends with "node pin not found", and the draft shows
  "⚠️ Node pin not found".
- Fix 2 (the real cause): for jobs with a setup step, the toolchain step replays the local bash steps of the checkout's
  own setup-nodejs action that come before its install step. It evaluates `if:` for `inputs.*` and `runner.*`. It skips
  `uses:` steps and steps that need other GitHub context. A replayed step that fails is logged and ignored.
- Fix 3: if the CI script of a job does not exist in the checkout (failure under 60 s, `/w/.github/...` not found), the
  job shows "➖ not applicable (CI script missing at this commit)". This is not a PR failure. "CI clean" then needs at
  least 1 passed job and no failed job.
- Verified ($0, local Docker, job script from the executor's `jobScript()`, executor mounts): #36318 checkout, Install & Build.
  Log: "node pin 26.5.1 from .github/actions/setup-nodejs/action.yml", "pnpm 10.32.1", "::prep:: Skip Kafka native build".
  Then `pnpm install` and `pnpm build` passed ("Tasks: 70 successful, 70 total") in 31 s. Turbo cache hits made the build fast.
- Tests: 30 new + 10 existing pass, including 3 Docker tests (`RUN_DOCKER_TESTS=1`), with a composite-action replay test.
  Redeployed when no execution was running. Dry run (execution 9108): PR #41069, `validate`, success; the pin log is correct.
- Limits: the composite-action parser reads only the simple YAML form that n8n's action uses. Typecheck and tests of #36318
  were not run locally in this round.
