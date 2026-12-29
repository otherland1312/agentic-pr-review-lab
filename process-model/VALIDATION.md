# Validation of the local n8n CI model (2026-10-04)

## 1. Planning model (which jobs run or skip)

`node validate.mjs <PR numbers>` compares the model's decisions with GitHub's check runs on the PR head commit.
15 PRs (8 cat-bot, 3 other bots, 4 humans): **521 of 526 job decisions match**, 2 jobs had no check run.
Misses: 3× E2E and 1× engine e2e (runtime e2e impact analysis not modelled), 1× unit tests on an older PR (today's filters differ).
Log: `validation-2026-10-04.log`.

## 2. Local execution (do the jobs pass or fail like on GitHub)

`node run-local-ci.mjs <PR> '<job regex>'` runs the model's plans in `n8n-ci-runner:26.5.1` (node 26.5.1, pnpm 12.4.2) and compares each job with GitHub.

| PR | Job | Local | GitHub | Same cause |
|---|---|---|---|---|
| #40152 | Install & Build, Format check, Typecheck | passed | passed | not needed |
| #39493 | Install & Build, Format check | passed | passed | not needed |
| #39493 | Typecheck | failed | failed | yes |
| #39493 | Unit tests / Frontend (2/4) | failed | failed | yes |
| #40218 | Install & Build, Static Analysis, Unused Dependencies | failed | failed | yes: `ERR_PNPM_OUTDATED_LOCKFILE` (dependency added without lockfile update), identical in GitHub's job log |

**10 of 10 jobs match, including 5 real failures.** Logs: `validate-exec-39493.log`, `validate-exec-40218.log`, run directories in `../ci-work/runs/`.

## Known differences from GitHub

- Not executed locally: e2e (browsers, container stack, runtime shard matrix), Docker image builds, Chromatic, Codecov, jobs that call the GitHub API (required reviews, CLA, title action).
- Jobs run sequentially in one checkout (GitHub: parallel machines). Install once, build per job (turbo cache shared).
- Checkout is the PR head commit, not GitHub's merge ref `refs/pull/N/merge`.
- Only the `pull_request: opened` event is modelled.
- Runner resources: 8 CPUs / 16 GB per job container (GitHub: Blacksmith 4 to 8 vCPU).
