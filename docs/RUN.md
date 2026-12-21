# How to run

## Tests ($0)

From this repo alone: `cd n8n-workflows/code && python3 -m unittest -q test_agent_pr_check test_agent_pr_risk test_bug_attribution`.

## Full stack

The full stack needs the original layout below one folder, `PROJECT_ROOT` (`research/.../mas-exec/` = `reviewer/`,
`.../attr-judge/` = `attribution/`, `.../reviewer-eval/` = `reviewer/eval/`, `.../newset2/` = `attribution/newset2/`,
`n8n/` = `n8n-workflows/`), the evaluation data, and folders that are not included: a full n8n git clone
(`bench-work/n8n-history`), `upstream/n8n`, `ci-work/`. The files
here are sanitized copies, so their hashes differ from the frozen hashes that the runners check before a paid run.

n8n workflows (the `build_*.py` scripts write the workflow JSON again; the JSON here has placeholder webhook ids):

1. Copy `n8n-workflows/.env.example` to `n8n-workflows/.env` and fill in the values.
2. `cd n8n-workflows && docker compose up -d`, then run the `deploy-*.sh` scripts (`deploy-agent-pr-check-mas.sh --restart`).
3. On the host: `python3 mas-service/mas_service.py --allow-paid` (without the flag, each job is a $0 dry run).
4. `curl -X POST localhost:5678/webhook/agent-pr-check-mas -H 'content-type: application/json' -d '{"pr": 41937, "reviewer": "v4"}'`

Without n8n: `python3 reviewer/prcheck_run.py review <pr> --reviewer l3.1` (the code name of v4) gives a $0 plan; `--go` makes a paid run
(cap about 0.9 % of a weekly limit, $14, per PR).
