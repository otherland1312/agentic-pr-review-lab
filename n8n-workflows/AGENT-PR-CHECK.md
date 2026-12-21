# Agent PR check (n8n workflow)

One PR of github.com/n8n-io/n8n goes in. One draft evidence comment comes out, as a local file.
The workflow never writes to GitHub: it has no GitHub credential and sends only GET requests.

![The workflow in the n8n editor](../docs/img/n8n-agent-pr-check.png)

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
| 8 Result | `CI clean?`, `Reviewer answered?` + 4 result nodes | Shows the outcome as the branch taken |

Logic is in Python Code nodes: `code/pick_ci_jobs.py`, `code/reviewer_input.py`, `code/evidence_comment.py`.
Unit tests: `cd code && python3 -m unittest test_agent_pr_check` (19 tests; the Docker watchdog test runs only with `RUN_DOCKER_TESTS=1`). The generator is
`build_agent_pr_check.py`.
`docker-compose.yml` has one new mount: `./drafts` → `/home/node/.n8n-files`, the only folder n8n 2.x file nodes can write.

## How to run it on a PR

1. Deploy (tests, build, import, publish, recreate only the n8n container): `./deploy-agent-pr-check.sh`
2. Start: `curl -X POST localhost:5678/webhook/agent-pr-check -H 'content-type: application/json' -d '{"pr": 40218}'`
3. Optional fields: `maxJobs` (default 6), `budgetMinutes` (40), `jobTimeoutMinutes` (25), `onlyJobs` (list of name parts, for dry runs).
4. Result: the draft file, and the execution in the n8n editor. Green = the workflow ran. The CI result is the
   branch taken at "CI clean?"; the reviewer result is the branch at "Reviewer answered?".
5. Run one PR at a time (parallel runs put several 8-CPU job containers on the host).

Inputs for the 3 real runs: `{"pr": 40218}`; `{"pr": 36318, "budgetMinutes": 60, "jobTimeoutMinutes": 45}` (its tests are in the full "Backend Unit Tests" job); one clean PR with default limits.

## Cost and time per PR (estimate)

- Reviewer: 1 call on the subscription. Dry run: 3.1k tokens in, 0.7k out, $0.03 list. Larger PRs with CI logs: about
  $0.10–0.50 list (the impact pilot measured $0.35 per PR). 3 PRs: below $1.5 list.
- CI: local compute only, no money. Fixed part: about 1 min (GitHub, plan, checkout 11 s, poll step 30 s, reviewer 10–60 s).
  Measured job times from earlier executor runs (warm cache): Install & Build 100 s, Typecheck 130 s, Format check 15 s,
  one frontend test shard 110 s. Expected: #40218 3–6 min (install fails on the lockfile in each job); a clean PR 10–25 min;
  #36318 20–45 min (full backend unit test suite). Hard limit for waiting: sum of job limits + 3 min per job + 10 min.

## Open problems

1. If ci-executor restarts during a run, "Poll run" gets 404 (runs are in memory until they end). The execution is red
   and no draft is written. This is correct; start the PR again.
2. Job containers have network access (pnpm install needs the registry). The agent sandbox of the multi-agent review is stricter.
   They run PR code as root and share `pnpm-store` and `turbo-cache` across runs: PR code can change the cache and so
   change the results of later runs (cache poisoning). The draft lists this under "Not checked".
3. The CI plan uses n8n's current workflow files, not the files at the PR's base. The checkout is the head commit, not the merge ref.
4. Job time estimates in the cap are fixed guesses per job type, not measured for each PR. Sharded test jobs count one by one.
5. Unauthenticated GitHub API: 60 requests per hour per IP (2 per run). The files API returns max 100 files; the draft says so.
6. The reviewer prompt is the impact-pilot prompt plus a CI section. It is not the frozen sealed-eval prompt.
7. Checkouts stay in `ci-work/runs/<id>/repo` (about 350 MB each without node_modules, owned by root). No cleanup yet.

The log of the two fix rounds is in [../method/records/AGENT-PR-CHECK-LOG.md](../method/records/AGENT-PR-CHECK-LOG.md).
