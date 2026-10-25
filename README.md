# Agentic PR review lab

Author: PI. Status: 25 October 2026.

This is an independent project. It uses only public data of the open-source repository
[n8n-io/n8n](https://github.com/n8n-io/n8n). It is not made by n8n and n8n does not endorse it.
All runs used public n8n data and a local n8n instance. Nothing was posted to GitHub.

The repository has three parts:

1. **Bug attribution.** For a merged fix PR (pull request), agents name the earlier PR that wrote the faulty code.
   They abstain when the evidence is weak.
2. **Multi-agent PR reviewer.** Agents review one PR with read access to the repository and report the top 3 alerts.
3. **n8n workflows.** Both systems run as n8n workflows on a local n8n, together with n8n's CI (continuous integration) jobs.

The attribution system gives the ground truth for the reviewer test: bugs that escaped review, traced back to the PR that
caused them.

## Evidence labels

- MEASURED = pre-registered or scored run with a known denominator.
- BUILT = works and ran end to end; no quality number.
- PLANNED = not built or not run.

## Latest results, 25 October 2026 (MEASURED)

Reviewer l3 (the current multi-agent reviewer: idea generators per package and per risk lens, then a replay test that must
fail on the PR tree and pass on the base tree, then a tracer). Frozen by hash before every paid run.

**1. Recall on fresh confirmed bugs.** 53 bug PRs merged after the model's training cutoff, labelled by the attribution
system; blind code reviewers removed 14 labels before the result was opened. Denominator 39.

| | Result | 95 % interval |
|---|---|---|
| l3 flagged the later-fixed bug at PR time | **11 of 39 (28 %)** | 15-45 % |
| With 5 partial hits counted | 16 of 39 (41 %) | 26-58 % |
| Judge null control | 0 "yes" in 53 checks | |
| Cost | $6.17 per PR | |

All 11 hits came with a replay test. In-sample, on the design PRs, l3 scored 65 %: the drop to 28 % on fresh PRs is the
overfit, reported as such. Most misses (25 of 28) had no matching idea at all. cubic\* had flagged none of the 39 (5 partial);
these are bugs that got through review, so this does not measure how many bugs cubic finds.

**2. Head-to-head on 76 other merged PRs, at the commit that cubic\* reviewed first.** Both systems get the same rule and the
same judge: a comment counts when the author later changed those lines before merge and the judge says the change repaired
the named defect. The authors saw cubic's comments; they never saw l3's alerts.

| | l3 | cubic\* |
|---|---|---|
| Comments per PR | 4.4 | 1.5 |
| Repaired defects per 100 PRs | 63 (47-84) | 45 (31-63) |
| PRs with at least one | 25 of 76 | 20 of 76 |
| Share of comments that were a repaired defect | 14 % | 30 % |
| Blind audit (agent reads the code before and after) | 14 of 16 confirmed | 16 of 16 confirmed |
| Same defect spot as the other system | 8 | 8 |
| Both together, distinct repaired defects | 74 on 76 PRs | (cubic\* alone: 34) |

The intervals overlap, so this is no ranking. The two systems find mostly different defects. Used together, they found 74 distinct repaired defects (48 + 34 - 8). l3 cost $3.89 per PR here.
Two "is this a real defect?" judges that saw only the code (no later change) failed their pre-registered check (8 and 14 of
36 known real catches), so they are reported and not used.

\* cubic as configured at that date; public data only. No cubic comment text and no author names are used.

## Earlier result: step 5, 17 October 2026 (MEASURED, judge-scored)

Test set: 23 merged n8n PRs whose later-fixed bug the attribution system traced to that PR, plus 10 clean PRs.
A frozen model judge decides if a top-3 alert names the later-fixed bug. The set, prompts, judge and scoring were frozen
by hash before the paid run.

| Reviewer | Bug named in top 3 | 95 % interval | Clean PRs with an alert | Cost per PR |
|---|---|---|---|---|
| l2a (improved multi-agent) | **7 of 23 (30 %)** | 16-51 % | 4 of 10 | $8.0 |
| l1 (first multi-agent) | 4 of 23 (17 %) | 7-37 % | 6 of 10 | $8.1 |
| Single-agent baseline | 3 of 23 (13 %) | 5-32 % | 1 of 10 | $0.58 |

Read these numbers with the caveats:

- **Judge-scored.** A human audit of 4 items is pending. The word is "judge-scored", not "confirmed".
- **Small n.** The l2a vs l1 difference is +3 (interval -7.5 to +33 percentage points). The l2a vs single-agent
  difference is +4 (interval -0.8 to +36 points). Both intervals include 0: the difference is not yet statistically clear.
- These bugs had already passed human review and n8n's AI reviewer.
- l2a was designed on 12 other PRs and on mutants. The 23 test PRs were not in the design set (by plan; an independent check is pending).
- Judge null control: the judge said "yes" 0 times in 44 checks against the fix of an unrelated PR.
- Before the refuter step, all candidates held the bug on 9 of 23 PRs (l1), 9 of 23 (l2a) and 4 of 23 (single agent).
  Finding the bug is less the limit than filtering it. The filter is where to invest next.
- Cost: about $550 for step 5 (l1 $266, l2a $265, single agent $19; the judge is about $7 extra). This is the agent runs of
  the three arms on the 23 bug PRs and 10 clean PRs (subscription use, priced at list price). No API key was used.
- 2 step-5 deviations; see [method/F2-DEVIATIONS.md](method/F2-DEVIATIONS.md).

Full numbers: [method/RESULTS.md](method/RESULTS.md). Pre-registration: [method/STEP5-PREREG.md](method/STEP5-PREREG.md).

## Bug attribution result (MEASURED)

- Holdout of 33 past fixes where the developer named the culprit PR: right in **23 of 24 answers**
  (precision 0.96, Wilson 95 % interval 0.80-0.99). It abstained on 9.
- Baselines on the same fixes: standard git-blame method SZZ (Sliwerski-Zimmermann-Zeller) right in 7 of 16;
  an earlier single model judge right in 14 of 19.
- Applied to 45 recent automatic n8n bug labels (67 fixes): 27 agree with the label (automatic), 4 traced to a different PR, 14 abstained. Cost $37.70.

Caveats:

- The 33 holdout fixes are older than the model's training cutoff.
- "Agrees with the label (automatic)" means "the system found that this PR wrote the faulty code". It does not mean "the defect existed at PR time".
- Only 4 of 45 labels pointed to another PR; 14 are abstentions. This does not show that the labels are often wrong.

Method and development round: [method/ATTRIBUTION-ROUND-v3.md](method/ATTRIBUTION-ROUND-v3.md).

## What each part does

### `attribution/` (MEASURED)

- `pool.py`, `pool_p1.py`: candidate PRs from git only (no LLM, large language model). All queries stop at the fix's parent commit.
- `judge_v3.py`: a model judge reads the stripped fix text, the fix diff and the candidates. It picks the PR that wrote the
  faulty code, or abstains.
- `agent_p3.py`: an agent with bounded git tools runs when the judge abstains. A "trigger hunt" mode looks for a recent
  PR that exposed an old fault.
- `cascade_v3.py`, `rules.py`: the fixed rules that turn judge runs and agent answers into one answer.
- `harness.py`: truth sets, text stripping (PR numbers and culprit sentences removed), git helpers.
- `score_holdout.py`, `check_attr.py`, `silver_run.py`: the holdout scoring and the runs over unlabelled fixes.

### `reviewer/` (MEASURED)

Pipeline for one PR (`run.py`):

1. S0: code precomputes facts about the PR (no model).
2. A mapper agent maps the PR.
3. Generator agents and specialist "lenses" (broken contracts, wrong logic) look for defects.
4. Duplicates are merged.
5. Refuter agents try to disprove each alert.
6. The top 3 alerts are ranked.
7. On request, a verifier agent writes a test and runs it in a container on the PR and on its base (`fa_verify.py`).

- `prompts_l1.py`, `prompts_l2a.py`: role prompts of the two versions. l2a adds: check the PR's stated goal against its
  code, treat code-comment claims as hypotheses, compare sibling code paths (`peer_sites.py`).
- `single_agent.py`: the single-agent baseline.
- `run_step5.py`, `judge_step5.py`, `score_step5.py`: the pre-registered step-5 run, the frozen judge and the scorer.
- Guards: `sandbox.py` (agent containers without direct network), `egress_proxy.py` (allow-list proxy),
  `api_proxy.py` (the real token never enters an agent container), `quota.py` and `blocks.py` (weekly and 5-hour quota
  stops, cost caps, disk guard, resume per PR).
- `eval/`: the shared judge harness (`evaluate.py`) and the alert ranking (`reviewers/`).

### `n8n-workflows/` (BUILT, ran on a local n8n)

- **Agent PR check** (`build_agent_pr_check.py`): for one PR, it plans and runs n8n's CI jobs in throwaway containers
  (no LLM for CI), adds a single-agent review and writes a draft report.
- **Agent PR check: multi-agent review** (`build_agent_pr_check_mas.py`, `mas-service/`): the same with the multi-agent
  reviewer and an optional reproduction step.
- **Bug attribution: which PR caused this bug?** (`build_bug_attribution.py`, `attr-service/`): for a fix PR, it names the
  culprit PR in a read-only container.
- `code/`: the Python Code nodes and their unit tests. The builders copy them into the workflow JSON.
- All outputs are local draft files. The workflows send only GET requests to GitHub and have no GitHub credential.
  All model calls use a Claude subscription login; no API key.

Details: [AGENT-PR-CHECK.md](n8n-workflows/AGENT-PR-CHECK.md), [AGENT-PR-CHECK-MAS.md](n8n-workflows/AGENT-PR-CHECK-MAS.md),
[BUG-ATTRIBUTION.md](n8n-workflows/BUG-ATTRIBUTION.md). These are working notes from the build; they keep the run history.

### `process-model/` (BUILT)

A local model of n8n's PR CI. It reads n8n's real workflow YAML files and decides which jobs run (`model.mjs`, `server.mjs`).
`executor/` runs the jobs in containers. `bridge/` gives n8n one HTTP endpoint for the Claude CLI.
Validation: 521 of 526 job decisions match GitHub on 15 PRs; see [process-model/VALIDATION.md](process-model/VALIDATION.md).

## How to run

### Without data, $0

```sh
cd n8n-workflows/code && python3 -m unittest -q test_agent_pr_check test_bug_attribution
```

The builders regenerate the workflow JSON files: `python3 build_agent_pr_check.py` (and the other two `build_*.py`).
The JSON files in this repo have placeholder webhook ids (`<WEBHOOK_ID_n>`); a builder run writes real ones.

### Full stack

The code expects the original project layout below one root folder. Set `PROJECT_ROOT` to that folder.

| Original path below `PROJECT_ROOT` | In this repo |
|---|---|
| `research/2026-10-04-phase2/v3/mas-exec/` | `reviewer/` |
| `research/2026-10-04-phase2/v3/reviewer-eval/` | `reviewer/eval/` |
| `research/2026-10-04-phase2/v3/attr-judge/` | `attribution/` |
| `n8n/` | `n8n-workflows/` |
| `process-model/` | `process-model/` |
| `bench-work/n8n-history` | not included: a full git clone of n8n-io/n8n |
| `upstream/n8n` | not included: a checkout of n8n-io/n8n |
| `ci-work/` | not included: work folder for trees and CI runs |
| `research/2026-10-04-defect-backtest/data/`, `research/2026-10-04-phase2/checks/` | not included: PR metadata and evaluation data |

Steps for the n8n workflows:

1. Copy `n8n-workflows/.env.example` to `n8n-workflows/.env` and fill in the values.
2. `cd n8n-workflows && docker compose up -d`.
3. `./deploy-agent-pr-check.sh`, `./deploy-bug-attribution.sh`, `./deploy-agent-pr-check-mas.sh --restart`.
4. Start a run: `curl -X POST localhost:5678/webhook/agent-pr-check -H 'content-type: application/json' -d '{"pr": 40218}'`.

The reviewer and attribution runs spend subscription quota. Each runner has quota gates and cost caps; read the runner's
docstring before a paid run.

## Limits

- The evaluation data (PR sets, labels, judge records, agent transcripts) is not in this repo. Some of it holds fix text and
  PR author names. So the step-5 run can be read here, but not repeated without that data.
- The files here are sanitized copies: absolute paths are replaced with `PROJECT_ROOT`. So their sha256 values differ
  from the frozen hashes that the runners check before a paid run.
- The variant `v0` of `run.py` needs `prompts_v0.py`, an older prompt file that is not included.
- `reviewer/eval/evaluate.py` imports helper modules from the not-included research folders (`checks/`, `defect-backtest/`, `impact-pilot/`).
- The workflows were tested on one host with n8n 2.41.3. The mas-service is a manual host process.

## Method practice

- Pre-registration: set, prompts, judge and scoring frozen by hash before each paid run. Deviations recorded with reasons.
- Every design decision passed an adversarial review and an independent adjudicator.
- Design data and test data were kept apart; the designers did not see fix text.
- Agents and tests run in containers without direct network access; GitHub access is read-only.

## Next steps (PLANNED)

- Human audit of judge items (step 5 and the new set).
- Attribution: drop the weak fallback path (9 of 19 right on the new labels; the judge path was 36 of 40) and add the checks
  "is this a real bug fix?" and "was the bug older than the PR?"; test them on fixes that nobody has seen yet.
- Reviewer: more idea diversity (UI and copy defects, PR intent checks), then a new fresh set, because the 39 are now used.

## License

MIT, see [LICENSE](LICENSE).
