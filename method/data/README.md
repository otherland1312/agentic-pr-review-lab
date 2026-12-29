# Set 4 rows

`set4-rows.csv` has one row for each of the 34 bug PRs of set 4. `python3 method/recompute_set4.py` recomputes the
set 4 numbers of the README results table from these rows. `run_tests.py` checks them.

| Column | Meaning |
|---|---|
| `pr` | The PR that caused the bug (n8n-io/n8n) |
| `merge_sha` | Its squash merge commit on master. The reviewers saw the PR at this commit |
| `fix_prs` | The later PR that fixed the bug |
| `label_check` | `kept`: the row passed the label check. Labels that the check removed are not in the set |
| `v4_alerts` | Number of alerts of reviewer v4 (all alerts, not only the 3 that a developer sees) |
| `v4_grade` | Frozen judge: 2 = an alert names the bug, 1 = partly, 0 = no |
| `v4_hit` | 1 if `v4_grade` is 2 |
| `v4_hit_alert` | Position of the matching alert in v4's order (1 = first) |
| `v4_usd` | Reviewer run cost at API list price, without the judge |
| `plain_alerts` | Number of alerts of the plain agent (`reviewer/base1.py`) |
| `plain_grade_first7` | Frozen judge on its first K = 7 alerts (K = ceil of the mean v4 alerts per PR) |
| `plain_hit_first7` | 1 if `plain_grade_first7` is 2. This is the main measure |
| `plain_hit_all` | Hit in all its alerts (it never wrote more than 4, so this is the same) |
| `plain_hit_alert` | Position of the matching alert (1 = first) |
| `plain_usd` | Plain-agent run cost at API list price, without the judge |
| `plain_void_audit_fault` | 1 if the sandbox audit fault voided the run ([NEGATIVE-RESULTS.md, section 6c](../NEGATIVE-RESULTS.md)) |

Limits: one run per arm. A model judged the hits, and no human checked them yet. The rows copy only the judge grade and
the alert position, not the judge text.

# Experiment rows

`set4-experiments.csv` has one row for each set-4 PR and one column for each experiment arm and K. A cell is `1` (the
frozen judge gave grade 2: an alert names the bug), `0` (no hit, or the arm wrote no alert on this PR) or empty (the PR
was not in this experiment). `python3 method/recompute_experiments.py` recomputes the numbers of
[docs/EXPERIMENTS.md](../../docs/EXPERIMENTS.md). `run_tests.py` checks them.

| Columns | Experiment (card in EXPERIMENTS.md) | How K was judged |
|---|---|---|
| `v4_k1`, `v4_k3`, `v4_k7`, `plain_k1`, `plain_k3`, `plain_k7` | Fair judge for the first K alerts (card 5) | the judge saw only the first K alerts |
| `b1_*`, `b2_*`, `p51_*`, `p52_*`, `td1_*`, `td2_*` | Single-agent pilot, 2 runs per arm (card 3) | the judge saw all alerts. K comes from the position of the hit |
| `order_voter_k3`, `order_ranker1_k3`, `order_ranker2_k3`, `order_voter_ranker_k3` | Sorting v4's alerts (card 4) | the judge saw only the first 3 alerts of the new order |
| `ticket_probe_grade`, `ticket_leak` | Ticket leak probe (card 6): grade of the probe's guess, and 1 if the grade is 1 or more | |
| `p1_control_*`, `p1_ticket_*` | A written ticket for v4, 10 PRs (card 7) | K=3 and K=7 judged on the first K alerts |
| `e3_k1`, `e3_k3`, `e3_k7`, `e7_k1`, `e7_k3`, `e7_k7` | Voting of several plain runs (card 8) | the judge saw only the first K alerts of the vote list |
| `e2a_*_known`, `e2b_*_known`, `e2c_*_known` | Votes of 2 plain runs (card 8): base1 with B1, base1 with B2, B1 with B2 | no new judge pass: a hit if the vote list holds the alert that the run's own judge marked, within the first K |
| `e3_clusters`, `e7_clusters` | Card 8: the number of distinct alerts (clusters) in the vote list of this PR | a count, not a hit |

`designs.csv` has one line per reviewer design. The column `judging` says how K was judged. Only the lines with
`first K re-judged` go into the chart [docs/img/designs.svg](../../docs/img/designs.svg) (`python3 tools/chart_designs.py`),
because only they were judged the same way. A test checks each line against its source columns, and CI checks that
the chart and the table on the start page match the file.

Limits: model judge, no human check yet. The rows copy only the judge grade (0, 1 or 2). They hold no alert text, no
judge text and no ticket text.
