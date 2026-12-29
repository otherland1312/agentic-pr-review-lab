# Leaderboard

<!-- Written by tools/leaderboard.py from candidates/*/card.json and method/data/set4-experiments.csv. Do not edit. -->

Target: n8n, set 4, 34 merged PRs that each caused a bug that a later PR fixed. Seen data: the designs were
changed while these results were known, so this board is for exploring, not a final ranking. One frozen model judge
(claude-opus-5-5) decided whether an alert names the bug. No human check yet. What the words mean:
[BENCHMARK.md](BENCHMARK.md).

## Ranked: one judge, graded the same way

The judge saw only the first K alerts of each candidate. Recall at 3 alerts is the main measure.

| Group | Candidate | Design | Found at 1 alert | Found at 3 alerts (95% interval) | Found at 7 alerts | $ per PR | Paired test against the one with most found, at 3 alerts |
|---|---|---|---|---|---|---|---|
| top | [Vote of 7 runs of 3 single-agent designs](../candidates/vote7/card.json) | ensemble | 8 | 12 of 34 (21% to 52%) | 13 | 8.47 | most found |
| top | [Vote of 3 plain runs](../candidates/vote3/card.json) | ensemble | 7 | 11 of 34 (19% to 49%) | 11 | 3.27 | p = 1.00 |
| top | [One plain agent](../candidates/plain/card.json) | single agent | 7 | 10 of 34 (17% to 46%) | 11 | 1.21 | p = 0.50 |
| top | [Reviewer v4 (multi-agent)](../candidates/v4/card.json) | multi-agent | 5 | 10 of 34 (17% to 46%) | 13 | 7.60 | p = 0.73 |

4 of 4 ranked candidates are in the top group: the test finds no difference between them. With 34 PRs, only large gaps can show.

## Not ranked: measured another way

These candidates were graded with other judge settings, so their numbers do not compare directly with the table above.

| Candidate | Design | Found at 3 alerts | Found at 7 alerts | $ per PR | Runs | How it was judged |
|---|---|---|---|---|---|---|
| [Plain agent rerun (2 runs)](../candidates/plain-rerun/card.json) | single agent | 9 | 9 | 1.03 | 2 | all alerts judged and K from the hit position |
| [Plain agent with a written ticket (2 runs)](../candidates/plain-ticket/card.json) | single agent | 10 | 10 | 1.19 | 2 | all alerts judged and K from the hit position |
| [Plain agent with v4 prompts (2 runs)](../candidates/plain-v4-prompts/card.json) | single agent | 8 | 8 | 1.41 | 2 | all alerts judged and K from the hit position |
| [v4 with the plain agent as voter](../candidates/v4-voter/card.json) | multi-agent + voter | 12 | 13 | 8.81 | 1 | K=3 re-judged and K=7 from the hit position |

With 2 runs, the numbers are the mean of the runs. The experiments behind each row: [EXPERIMENTS.md](EXPERIMENTS.md).
