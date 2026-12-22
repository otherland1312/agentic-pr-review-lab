# Agent PR check: multi-agent review (n8n workflow)

One PR of github.com/n8n-io/n8n goes in. One draft evidence comment comes out, as a local file. The workflow runs
n8n's CI jobs for the PR and then the multi-agent reviewer (reviewer v4, the current version). It never writes to
GitHub: it has no GitHub credential and sends only GET requests.

The full work log of this workflow (fix rounds, stub runs, earlier reviewer v1 mode) is in
[../method/records/AGENT-PR-CHECK-MAS-LOG.md](../method/records/AGENT-PR-CHECK-MAS-LOG.md).

![A successful run of the workflow in n8n (open PR #48273, 21 Dec 2026; all nodes green)](../docs/img/n8n-agent-pr-check-mas.png)

## Flow

```
webhook (PR number)
  -> fetch PR and diff (GitHub GET only)
  -> CI plan and CI jobs (same stages and sub-workflow as "Agent PR check", see AGENT-PR-CHECK.md)
  -> reviewer service on the host: prepare PR tree and base tree, run reviewer v4
       P0 facts by code -> P1 idea agents -> P2 merge -> P3 a test per idea, run on PR and base
       -> P4 tracer -> P5 at most 3 shown alerts
  -> draft evidence comment as a local file
```

Reviewer v4 writes and runs a test for each idea itself. So the workflow has no separate "reproduce the top finding"
step. The first version of this workflow had one for reviewer v1, which wrote no tests. We removed it on 21 Dec 2026.

## Draft evidence comment

1. A 3-line summary: CI result, top alert, cost.
2. The CI section ("Measured and computed"): which jobs ran, which failed, which were skipped and why.
3. "Test-backed findings": at most 3 alerts. Each has the problem, the test file and code, and the measured result
   of the test on the PR and on the base.
4. A folded section "More findings below the top 3 (N)": the other alerts.

The text keeps measured facts (CI results, test results) apart from model claims.

## Safety

- All agents run in containers without direct network access. A proxy outside the container holds the real login
  token. The agents get a dummy token only.
- Paid runs only with an explicit flag (`--allow-paid` on the service, `--go` on the command line). Without it, each
  job is a $0 dry run (fetch, prepare, plan; no agent).
- Cost cap: $14 per PR. A weekly-limit stop line in the code ends the run before the cap when the subscription use is
  too high. No `ANTHROPIC_*` key may be in the environment; all model calls use the subscription login.
- Only open PRs and PRs merged on or after 4 Oct 2026 that are in no evaluation set are allowed. All other PRs get
  one generic refusal, so a live run cannot leak or change an evaluation set.

## Files

| File | What it does |
|---|---|
| `build_agent_pr_check_mas.py` -> `agent-pr-check-mas.json` | Builds the workflow (webhook `POST /webhook/agent-pr-check-mas`) |
| `code/evidence_mas_tail.py` | Reviewer part of the draft. It is appended to the CI part from `code/evidence_comment.py` |
| `mas-service/mas_service.py` | Host service, one job at a time: `POST /review`, `GET /review/<id>`, `GET /health` |
| `mas-service/relay.py` | Relay from the n8n compose network to the host service socket (no published port) |
| `../reviewer/prcheck_run.py`, `../reviewer/prcheck_l3v1.py` | Runner for one live PR with reviewer v4 |
| `deploy-agent-pr-check-mas.sh` | Tests, build, import, publish |
| `code/test_agent_pr_check_l3v1.py`, `code/test_agent_pr_check_mas.py` | Tests: routing, default reviewer, draft layout, environment check, cap, quota refusal |
| `../reviewer/tests_ticket.py` | Tests of the ticket context: same `pr.md` without a ticket, issue lookup, pasted text, limits |

## How to run

1. `./deploy-agent-pr-check-mas.sh --restart` when n8n is idle.
2. On the host: `python3 mas-service/mas_service.py --allow-paid`.
3. `curl -X POST localhost:5678/webhook/agent-pr-check-mas -H 'content-type: application/json' -d '{"pr": 48273}'`

The default reviewer is v4. `"reviewer": "v1"` runs the first reviewer (no tests, cap $40). Optional: `operatorW`, the current use of the weekly
subscription limit (0 to 1). The service needs it when it cannot read a fresh value itself.

### Optional ticket context (v4 only)

Most misses need product intent that the diff does not show. The ticket often states that intent. Two request fields add it:

| Field | What the service does |
|---|---|
| `"ticket": "auto"` | Reads the public GitHub issues that the PR body closes ("Fixes #123", max 3). It lists linked Linear tickets, but does not read them |
| `"ticketText": "..."` | Uses pasted ticket text (max 6,000 characters), for example from a private Linear ticket |

The text goes into `pr.md` under "Linked ticket", with a note that the code and the diff are the facts. The draft trail shows
the source, the issue numbers, the length and a hash. Without these fields, `pr.md` is the same as before, byte for byte.
A second run on the same PR with a different ticket text is refused, because the first run's files are reused.

We have no access to n8n's Linear tickets. About 87 % of n8n PRs link one, and about 4 % close a public GitHub issue. So the
evaluation sets do not use ticket context, and we have no measured effect.

## Result so far

Three paid runs. Nobody checked yet if the shown alerts are real bugs.

| Run | Cost | Time | Ideas | Alerts | With a test that fails on the PR and passes on the base |
|---|---|---|---|---|---|
| Merged PR #41937, 27 Oct 2026 | $5.53 | 16 min | 9 | 5 (3 shown) | 5 |
| Open PR #48273, 21 Dec 2026 (after the reproduce step was removed; v4 by default) | $3.91 | 10 min | 6 | 1 | 0 |
| Merged PR #46667, 22 Dec 2026 (with `"ticket": "auto"`: public issue #46472, 1,640 characters) | $5.69 | 16 min | 11 | 1 | 0 |

The third run is a check of the ticket input, not a measure of its effect. One run cannot show if the ticket helps.

## Open problems

- The host service is a manual process (no system service). If it stops, polls get an error.
- The relay has no shared secret: each container in the compose network can start a job (inside the gates).
- The reviewer uses the merge commit; CI uses the head commit. For an open PR, the merge commit changes when the base
  moves.
- The prepared trees are not cleaned up.
