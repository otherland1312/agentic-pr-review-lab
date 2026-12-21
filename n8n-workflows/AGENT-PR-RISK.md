# Agent PR risk check (n8n workflow)

One n8n PR goes in. A short note for the reviewer comes out: which rules ask for a person, how large the PR is, and what
can go wrong. It is a local file. The workflow never writes to GitHub and never approves a PR.

![A successful run of the workflow in n8n (all nodes green; this PR took the branch "No rule applies")](../docs/img/n8n-agent-pr-risk-run.png)

## Flow

<p align="center">
<img src="../docs/img/risk-flow.svg" width="900" alt="The workflow reads the PR with GET requests only. Fixed code rules decide if a person must look. One model question says what can go wrong. The note goes to the reviewer; the workflow never approves a PR.">
</p>

- **Code rules** (`code/risk_input.py`): paths that `OWNERS` marks as `required`, CI, database migrations, login and access,
  credentials, package files, container images, enterprise-licensed files, and each file that the model cannot
  see in full (except images).
- **Model question**: Opus 5.5, no tools. The PR text is data, not an instruction. It cannot switch off a code rule.
- **Enterprise-licensed code** (`.ee.` files and `.ee` folders) is never sent to the model.

## Example (real output, PR #41937)

> **Risk check: no code rule applies (this does not mean: safe)**
>
> Size: 316 changed lines in 10 files
>
> **What can go wrong (model opinion):** This changes the UPDATE that soft-deletes unsaved production executions on every instance
> that has pruning on. A wrong WHERE condition or a bad outcome value could leave rows not soft-deleted, so they are never pruned and
> stay in the database, or could overwrite a canceled status. The rows are hidden in the UI, so a mistake would show up only as
> database growth or confusing status data.
>
> **Look at first:** Check that 'buildEntityWhereCondition(id, { requireNotCanceled: true })' only adds 'status != canceled' and no
> other filter, such as 'deletedAt IS NULL'. Then check that the 'affected' fallback still sets 'deletedAt' on SQLite, Postgres and
> MySQL. [...]

This is one example. Nobody checked yet if such hints are right or if they help reviewers. The model gives a hint for any PR, so a
hint does not mean that the PR is risky.

## Why it gives no risk tier

The first version did: "low" = no extra person, "medium" = one, "high" = two. We tested it on past PRs before use, with
pass rules that were fixed first. It failed, and PR size alone did better. So we removed the tier from the prompt. The prompt of
today is therefore not the tested prompt. The tested one is in the
audit repo (not public yet). Numbers:
[../method/RESULTS.md](../method/RESULTS.md#11-risk-step-does-a-model-tier-find-risky-prs), section 11.

## How to run

1. `./deploy-agent-pr-risk.sh` (tests, build, import, publish, restart of the local n8n).
2. `curl -X POST localhost:5678/webhook/agent-pr-risk -H 'content-type: application/json' -d '{"pr": 41937}'`
3. The note is in `drafts/agent-pr-risk/`.

Tests: `cd code && python3 -m unittest -q test_agent_pr_risk`.
