# How to run

## Tests ($0)

From this repo alone: `python3 run_tests.py`. It needs Python 3.10 or newer and no packages. `python3 tools/check.py`
checks links, file formats, the README numbers, the start-page table and the frozen hashes. CI runs both on each push,
and also recomputes the numbers of all experiments and draws the chart again.

Modules that need private code or data (the reviewer core tests `tests_l3`, `tests_l3v1`, the attribution tests and
the attribution service) report `SKIPPED` with the reason. They run only in the full stack (below).

## Release

Write the new version at the top of [CHANGES.md](../CHANGES.md), push, and wait until the tests pass on `main`. Then push
the tag, for example `v0.2.0`. CI runs the tests again and makes the release with the text from the list of changes.

## Full stack

The full stack needs the private evaluation data and the original folder layout, which are not in this repo. So a
reviewer run is not possible from this repo alone. You can read the code, recompute the published numbers from the rows,
and run the n8n workflows below with your own Claude login. The files here are sanitized copies, so their hashes differ
from the frozen hashes that the runners check before a paid run.

n8n workflows (the `build_*.py` scripts write the workflow JSON again, the JSON here has placeholder webhook ids):

1. Copy `n8n-workflows/.env.example` to `n8n-workflows/.env` and fill in the values.
2. `cd n8n-workflows && docker compose up -d`, then run the `deploy-*.sh` scripts (`deploy-agent-pr-check-mas.sh --restart`).
3. On the host: `python3 mas-service/mas_service.py --allow-paid` (without the flag, each job is a $0 dry run).
4. `curl -X POST localhost:5678/webhook/agent-pr-check-mas -H 'content-type: application/json' -d '{"pr": 48273}'` (reviewer v4 is the default)

Without n8n, in the full stack: `python3 reviewer/prcheck_run.py review <pr> --reviewer l3.1` (the code name of v4) gives a $0 plan
(without `PROJECT_ROOT` it stops at once). `--go` makes a paid run
(cap $14 per PR at API list price).
