# Step 5 results (aggregate)

Run: 15 to 17 October 2026. Pre-registration: [STEP5-PREREG.md](STEP5-PREREG.md). Deviations: [F2-DEVIATIONS.md](F2-DEVIATIONS.md).
Scorer output of 17 October 2026 (score_step5.py). This file gives aggregate numbers only. Per-PR rows and judge
reasons are not published, because they hold fix text.

Configuration: l1 = skeleton configuration (mapper, 2 generators, coverage fill, lenses "contracts" and "logic",
refuters on the top 16). l2a = the same skeleton with the l2a prompts. Baseline = one agent, same model, cost cap $7.5 per PR.
One run per arm. All 33 PRs (23 bug PRs, 10 clean PRs) ran in all 3 arms.

## Recall: bug named in the top 3 alerts (judge "yes")

| Arm | Of 23 bug PRs | Wilson 95 % | Of 37 labels (lower bound) | Yes or partial, of 23 |
|---|---|---|---|---|
| l2a | 7 | 0.156-0.509 | 7 | 7 |
| l1 | 4 | 0.070-0.371 | 4 | 5 |
| Single agent | 3 | 0.045-0.321 | 3 | 4 |

The "37 labels" column counts every non-slice bug label, also the 11 unresolved and 3 other-origin labels, as a miss.

## Paired differences (same 23 PRs; Newcombe method 10)

| Comparison | Difference | 95 % interval | Discordant PRs |
|---|---|---|---|
| l2a - l1 | +3 | -0.075 to +0.328 | 4 l2a only, 1 l1 only |
| l1 - single agent (descriptive) | +1 | -0.174 to +0.258 | |
| l2a - single agent (descriptive) | +4 | -0.008 to +0.357 | |

All intervals include 0.

## Before the filter: all candidates (second line; never decides)

l1 9 of 23, l2a 9 of 23, single agent 4 of 23. The refuters removed the bug on 5 PRs (l1) and 2 PRs (l2a).

## Clean PRs (10)

| Arm | PRs with at least 1 top-3 alert |
|---|---|
| l2a | 4 |
| l1 | 6 |
| Single agent | 1 |

No l2a-only clean alert was verified by execution yet (cap reached on one item). So these counts are "flagged", not
"false alarm" and not "real problem".

## Judge null control

The judge saw each flagged bug PR's alerts against the fix of a different PR. "Yes" answers: l1 0 of 15, l2a 0 of 18,
single agent 0 of 11. Total 0 of 44.

## Cost and health

| Arm | Mean $ per PR | Total $ | Agent errors | Parse failures | Max-turn stops |
|---|---|---|---|---|---|
| l2a | 8.02 | 264.50 | 7 | 5 | 7 |
| l1 | 8.07 | 266.35 | 7 | 3 | 7 |
| Single agent | 0.58 | 19.01 | 0 | 0 | 0 |

Cost is subscription use priced at list price.

## Keep rule l2a over l1

No decision yet. The pre-registered rule needs the step-1 categories ("did the defect exist at PR time"). They stay
sealed until the step-1 unseal.

## Earlier, smaller measurements

- Mutant screen: 12 merged PRs, each with one of its own hunks removed. l1 and l2a both had the removed hunk's defect
  among their candidates on 10 of 12. Synthetic; an upper bound.
- Slice check (12 PRs): l1 top 3 named 1 of 8 labelled bugs. A miss analysis found most misses did not exist at PR time.
  This finding led to the attribution system.
- Contamination note: a single-call baseline found 5 of 20 bugs on PRs before the training cutoff and 0 of 8 after it.
  This suggests model memory; it does not prove it.
