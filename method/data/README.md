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
