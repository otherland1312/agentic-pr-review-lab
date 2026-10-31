# Agentic PR review lab

Author: PI. Status: 30 October 2026.

This is an independent project. It uses only public data of the open-source repository
[n8n-io/n8n](https://github.com/n8n-io/n8n). n8n did not make it and does not endorse it. All runs used a local n8n
instance. Nothing was posted to GitHub.

## Goal

Find real bugs in n8n pull requests (PRs) before merge, with comments that a developer can check fast. Measure this on
bugs that really got through review, that the system did not see during design, with a known denominator.

## What we built

1. **Bug attribution.** Input: a merged fix PR. Agents name the earlier PR that wrote the faulty code, or abstain when
   the evidence is weak. Output: labelled test data: bugs that got through review, each traced to a PR (about 8 of
   10 labels right).
2. **Multi-agent PR reviewer.** Input: one PR. Agents write bug ideas. For each idea, a "prover" agent writes a test.
   The harness runs the test on the PR tree and on the base tree. A finding is **test-backed** when the test fails on
   the PR and passes on the base. Such a test shows the behaviour change that the alert names. It does not prove
   that the change is a bug.

Both systems also run as n8n workflows on a local n8n, together with n8n's CI (continuous integration) jobs. The
reviewer workflow has one paid live run so far. All agents run in containers without direct network access. The real
token never enters an agent container. All model calls use a Claude subscription login, no API key.

```
PR + base -> P0 facts by code ($0): changed lines, "dossier" (readers and tests of the changed code)
          -> P1 idea agents: one per package slice (the change in one package), plus lenses (agents with one
             fixed view): readers, test-first, deleted code, risk;
             each agent gets 1 of 10 general bug classes; a gap agent covers code that no idea touched
          -> P2 merge duplicates, rank
          -> P3 prover per idea writes a test; replay: fails on PR AND passes on base -> test-backed
          -> P4 tracer: a quoted code path for ideas that no test can reach
          -> P5 one alert per root cause, test-backed first, show the top 3
```

## What we reached

All reviewer results are an **offline replay of merged PRs**. The PR authors never saw our alerts. All judges are
Opus models. **No human checked the hits yet.** A **hit** = a frozen judge (fixed by sha256 hash before the run)
says that an alert names the bug that a later fix repaired. **Set 1** (39 bug PRs) and **set 2** (24 other bug PRs)
were merged after the model's training cutoff, were labelled by the attribution system, and were not used for design.

![Share of bug PRs with a hit and cost per PR, per reviewer version](docs/cost-and-hits.svg)

| Result | Number | 95 % interval |
|---|---|---|
| Reviewer, set 2, current version: hits (Opus judge), all alerts (pre-registered primary) | 9 of 24 (38 %) | 19-59 % |
| Reviewer, set 2, current version: hits (Opus judge) in the top 3 shown | 6 of 24 (25 %) | 10-47 % |
| Reviewer, set 1, earlier version: hits (Opus judge), all alerts | 11 of 39 (28 %) | 15-45 % |
| Hits that are test-backed, set 1 and set 2 pooled | 19 of 20 (set 1: 11 of 11; set 2: 8 of 9) | |
| Judge null control (alerts paired with an unrelated bug) | 0 "yes" of 53 (set 1), 0 of 24 (set 2) | |
| Attribution, holdout: past fixes with a culprit that the developer named | 23 of 24 answers right (0.96); abstained on 9 of 33 | 0.80-0.99 |
| Attribution, set-1 labels / set-2 labels (checked by Opus code reviewers) | 45 of 59 (0.76) / 25 of 30 (0.83) | 0.64-0.85 / 0.66-0.93 |

- **Versions.** The set-1 result came from an earlier version (reviewer v3). The set-2 result came from the current
  version (reviewer v4 = v3 plus bug-class spread, two risk lenses and a cap of 3 shown comments). The difference
  between the two is within noise. The code uses internal names (l3 = v3, l3.1 = v4, l3.2 = v5, l3.3 = v6), and
  the reviewer file suffixes `_v1`, `_v2`, `_v3` mean v4, v5, v6 ([table](method/RESULTS.md#version-names)).
- **Fewer comments.** The top-3 cap gives 3.0 shown comments per PR instead of 8.3, but it loses 4 of the 9 hits.
- **Same-commit comparison** (earlier version, 76 other merged PRs): defects that the author repaired before merge,
  per 100 PRs: ours 63 (41-88), cubic\* (the AI reviewer that n8n uses on its PRs) 45 (24-70). The intervals overlap,
  so this is no ranking. Our reviewer wrote about 3 times more comments.
  \* cubic as configured at that date; public data only. No cubic comment text is used.
- **Cost.** $8.27 per PR (current version), about 0.5 % of a weekly subscription limit. Dollar values are
  subscription use, priced at list price.

How we kept it honest (all numbers with method: [method/RESULTS.md](method/RESULTS.md)):

- Before each scored run, the set, code, judge and analysis plan were frozen by sha256 hash. Each new version got a
  new, unseen set. New prompt rules must be general bug classes; tests reject PR numbers and file names.
- Precision in the same-commit comparison: 14 % of our comments were a repaired defect, 30 % of cubic's. The authors
  saw cubic comments, not ours. This favours cubic.
- Label check: Opus label reviewers rejected 9 of 10 planted wrong labels. Blind reviewers removed 14 of 53 labels
  (set 1) and 5 of 31 (set 2) before the reviewer results were opened.
- Null controls: hit judge 0 "yes" (table above); repair judge 0 "repaired" of 223 pairs with another PR's defect.

## What did not work ([details](method/NEGATIVE-RESULTS.md))

- **Overfit.** On its design PRs, reviewer v3 found 15 of 23 (65 %). On the unseen set 1, it found 28 %.
- **More effort, more context (reviewer v5).** Effort "max" plus caller and callee code windows: 0 of 4 against 0 of 4
  on 4 seen set-2 misses. The check failed ($75.24).
- **Repo explorer (reviewer v6).** An agent collected callers, callees, types and tests from outside the diff. On the
  6 set-2 misses that needed repo context, a blind Opus judge found the needed fact in 0 briefs (2 partial). NO-GO by
  the frozen rule, so no A/B run. Cost $5.69 (about 0.4 % of a weekly limit). So, on these 6 PRs, a brief of callers,
  callees, types and tests of the changed code was not sufficient. One run, one judge, in-sample.
- **Attribution v4.** A defect gate and a verifier accepted too few right answers in the pre-check. Stopped.
- **"Is this a real defect?" judges.** Two judges that saw only the code said "yes" on 8 and 14 of 36 known real
  defects. The gate needed 24. We used a repair rule instead.

## Limits

- Small sets (n = 39, n = 24), so the intervals are wide. Model judges only; no human checked the hits yet.
- Alerts of the current reviewer on clean PRs (PRs without a known bug) are not measured.
- The attribution holdout fixes are older than the model's training cutoff (a memory probe recalled about 2 %).
- Offline replay. The sets hold only bugs that got through human review and cubic, so they do not measure cubic.
- One live n8n workflow run (merged PR #41937): $5.53, 16 minutes, 5 test-backed alerts, 3 shown. Nobody checked them.
- The evaluation data (sets, labels, most judge records, transcripts) is not in this repo. You can read the runs,
  but you cannot repeat them as they are.

## Next

- A human check of the hits.
- Set 3, a new unseen set: attribution ran on the 77 fixes (merged 26-29 Oct) that had a candidate bug PR, and
  answered 23 (12 bug PRs before the label check). The label check and the reviewer run are not done.

## Repository map

| Folder | Content |
|---|---|
| `reviewer/` | the reviewer, its runners and judges; file table: [reviewer/README.md](reviewer/README.md) |
| `attribution/` | bug attribution: `cascade_v3.py` (current), `cascade_v4.py` (stopped), scoring |
| `n8n-workflows/` | the n8n workflows (one is a CI sub-workflow; `build_*.py`, `deploy-*.sh`), host services `mas-service/`, `attr-service/`; notes: [AGENT-PR-CHECK-MAS.md](n8n-workflows/AGENT-PR-CHECK-MAS.md), [AGENT-PR-CHECK.md](n8n-workflows/AGENT-PR-CHECK.md), [BUG-ATTRIBUTION.md](n8n-workflows/BUG-ATTRIBUTION.md) |
| `process-model/` | a local model of n8n's PR CI: which jobs run, and a container executor |
| `method/` | `RESULTS.md`, `NEGATIVE-RESULTS.md`; design notes, pre-registrations: [method/records/](method/records/README.md) |

## How to run

From this repo alone, $0: `cd n8n-workflows/code && python3 -m unittest -q test_agent_pr_check test_bug_attribution`.

The full stack needs the original layout below one folder, `PROJECT_ROOT` (`research/.../mas-exec/` = `reviewer/`,
`.../attr-judge/` = `attribution/`, `.../reviewer-eval/` = `reviewer/eval/`, `.../newset2/` = `attribution/newset2/`,
`n8n/` = `n8n-workflows/`), the evaluation data, and folders that are not included: a full n8n git clone
(`bench-work/n8n-history`), `upstream/n8n`, `ci-work/`. The files
here are sanitized copies, so their hashes differ from the frozen hashes that the runners check before a paid run.

n8n workflows (the `build_*.py` scripts write the workflow JSON again; the JSON here has placeholder webhook ids):

1. Copy `n8n-workflows/.env.example` to `n8n-workflows/.env` and fill in the values.
2. `cd n8n-workflows && docker compose up -d`, then run the `deploy-*.sh` scripts (`deploy-agent-pr-check-mas.sh --restart`).
3. On the host: `python3 mas-service/mas_service.py --allow-paid` (without the flag, each job is a $0 dry run).
4. `curl -X POST localhost:5678/webhook/agent-pr-check-mas -H 'content-type: application/json' -d '{"pr": 41937, "reviewer": "l3.1", "operatorW": 0.6}'`
   (`l3.1` = current version; `operatorW` = current use of the weekly limit, 0 to 1).

Without n8n: `python3 reviewer/prcheck_run.py review <pr> --reviewer l3.1` gives a $0 plan; `--go` makes a paid run
(cap $14 per PR).

## License

MIT, see [LICENSE](LICENSE).
