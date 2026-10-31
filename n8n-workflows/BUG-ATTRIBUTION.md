# Bug attribution (n8n workflow)

One merged fix PR of n8n-io/n8n goes in. One draft note comes out: the PR that caused the bug (the "origin PR"),
or an honest "abstained". The attribution is our frozen attribution check (attribution v3, see
[method/RESULTS.md](../method/RESULTS.md#version-names)). The note is a local file. It is never posted to GitHub.

Workflow name: "Bug attribution: which PR caused this bug?". A title sticky above the flow says: in, our part, out, never.

| # | Node | What it does |
| - | ---- | ------------ |
| 1 | `Fix PR in (webhook)` | `POST /webhook/bug-attribution`, `{"fix_pr": 25146}`. Optional: `mode`, `operator_W` |
| 2 | `Fetch fix PR`, `Fetch fix diff` | GitHub API, GET only, no credential (read only) |
| 3 | `Find origin PR: start job` → `: poll` → `Job finished?` ⟲ `Wait 20 s` | Job in the attr-service container (max 30 min) |
| 4 | `Job ran?` → `Origin PR named?` | No at `Job ran?` = `Not run (refused or error)`. No at `Origin PR named?` = `Abstained (no origin PR)` |
| 5 | `Fetch origin PR` | GitHub API, GET only |
| 6 | `Collect facts for note` → `Write draft note` | First line: REPLAY, FRESH RUN, REFUSED or ERROR. Answer = model claim; the measured holdout numbers are on a separate line. A "Known case" line for a holdout fix, a dev fix, or a fix merged before 2026-07-01 (model training cutoff 2026-06) |
| 7 | `Note to file` → `Save note (local only)` | `n8n/drafts/bug-attribution/fix-<pr>-<replay\|run\|refused\|error>-<time>-e<execution>.md` |

## attr-service (`attr-service/attr_service.py`, compose service, no published port)
- `POST /attribute` gives a job id. `GET /attribute/<id>` gives status, cost, answer (origin PR or none), stage
  (judge, agent or hunt), confidence and evidence (quoted line from the origin PR's diff, the judge's reason with PR numbers).
- A fresh run imports `judge_v3`, `agent_p3` and `cascade_v3` without changes and drives them like `check_attr.py`:
  judge runs 1-2 (run 3 only if not settled), agent if the judge abstains, trigger hunt if the pick is an old writer,
  then `cascade_v3.final()`. Same stages and rules as the holdout; the input text and tool versions can differ
  (no culprit sentences to remove; Python 3.11, git 2.39, CLI 2.1.300 in the container).
- `mode`: `replay` = stored answer of an earlier frozen v3 run (sets holdout, checkattr, dev, silver), $0, no model call.
  `run` = fresh run. `auto` (default) = replay if a complete stored answer exists, else run. A replay from set dev is in-sample.
- Gates for a fresh run: the fix must be in the local clone `bench-work/n8n-history` (master ends at #40237, 4 Oct).
  Quota: refuse if W >= 0.93 before Thu 15 Oct 19:00 (Berlin; owner decision 15 Oct, was 0.88) or W >= 0.78 after (`mas-exec/quota.py`). A reading taken
  after the last weekly reset is a lower limit for W, also when it is old. Without a reading younger than 30 min, the
  operator must give `operator_W`. `operator_W` can only raise W. One job at a time.
- Cost cap $3 per fix: the check occurs only before each stage (reserve: judge run $0.20, agent or hunt $2.00).
  A running stage is not stopped. The highest agent cost seen is $1.80. A skipped stage is shown as "skipped by cost cap".
- Subscription only: `claude -p` with `CLAUDE_CODE_OAUTH_TOKEN` (same as claude-bridge). The service removes
  `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and `ANTHROPIC_BASE_URL` at start.
- Container: read-only root, `cap_drop: ALL`, `no-new-privileges`, `PYTHONDONTWRITEBYTECODE=1`. All mounts are read-only,
  except `attr-service/jobs` and `attr-service/results`. `results/` holds symlinks to the stored result files and the
  own files `results-*-n8nflow-<job>-*.jsonl`; `C.HERE` points there. Why a container: ufw blocks container-to-host traffic.

## Run it
1. Deploy: `./deploy-bug-attribution.sh` (builds the JSON, runs the $0 tests, starts attr-service, imports, publishes, restarts n8n).
2. Demo, $0, same answer each time: `curl -X POST localhost:5678/webhook/bug-attribution -H 'content-type: application/json' -d '{"fix_pr": 25146}'`
   - Fix #25146: origin PR #24876, stage judge (holdout, answer right). Fix #24040: abstained (holdout), the "no" branch.
3. Fresh run (spends quota): add `"mode": "run", "operator_W": <W>`. Estimate: #25146 about $0.20, #24040 about $0.75.
4. Stronger demo (after the training cutoff, not holdout): the workflow named #33561 for fix #39112 (automatic, not
   human-checked; merged 18 Sep; stage judge). Use `"mode": "run"`.

## Checks done ($0, no model call)
- Unit tests (after the wording round): attr-service 19, Code node 12 (incl. branches, node references, sticky length). Before: attr-service 19 (mocked judge and agent; the frozen cascade runs on mock files), Code node 6 (incl. workflow is read only).
- n8n: 2 replay executions after the fix round (#25146, #24040), both succeeded. Before: a fresh run refused by the quota gate.
- Frozen files: `sha256sum -c ROUND-v3.sha256` is OK for judge_v3, agent_p3, rules, pool, pool_p1, harness. `cascade_v3.py`
  fails on the first line and matches the second line: the documented scoring-only `--corrected` change in `__main__`
  (ROUND-v3.md). `ROUND-v3.md` itself fails (edited after hashing; not by this work). No `n8nflow` result file exists.

## Fix round (review 2026-10-15, items 1-9)
- (1) Mounts read-only; the 6 `*.cpython-311.pyc` files that the container wrote into `attr-judge/__pycache__/`
  (15 Oct 10:00:30, uid 1000) are deleted. A check in the container: attr-judge, service code and root are not writable;
  an append to a stored result file fails; no new `.pyc` file. (2) REPLAY / FRESH RUN first line, mode in file name and summary,
  canvas note on `auto`. (3) Role-aware label, holdout 23 of 24 right and 9 of 33 abstained, in-sample label for dev.
  (4) This file. (5) Quota lower limit. (6) Cost-cap wording. (7) "host" changed to "container". (8) Candidate letters
  changed to PR numbers (mapping checked: 108 of 108 stored judge claims); runs marked "Accepted yes/no", rejected claims
  shown. (9) Caveat sentence in fresh-run notes and here.

## Wording round (review 2026-10-15; built and tested, not deployed)
- Plain node names and sticky texts; title sticky; sticky 1 widened (340) and shortened. A refused or failed job takes
  its own branch `Not run (refused or error)`, and its note starts with REFUSED or ERROR, never "abstained".
- Note: measured holdout numbers apart from the model claim; "Known case" line in every mode; raw codes in plain words; no "n/a" lines.
