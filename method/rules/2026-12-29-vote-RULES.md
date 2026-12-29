# Voting test: rules fixed before any computation (2026-12-29)

Set 4, 34 PRs, seen data. This test can pick an idea for set 5. It cannot prove it.

## Data
- Plain single-agent runs with stored alerts: base1 (the set-4 plain run, v4n4-run/out-l3-base1all), B1 and B2 (preset5-run/out-l3-psb1, psb2).
- Secondary pool: P51, P52, TD1, TD2 (preset5-run, other prompts).
- Comparison rows: each single plain run, v4 stored (re-judged: K=1 5, K=3 10, K=7 13), the fresh v4 control runs of Part 1 where they exist.

## Vote rule
- Two alerts match when they name the same file and their lines are within 10 of each other. Alerts with no line match only an alert in the same file with no line.
- Clusters are single-link and greedy, in run order (base1, B1, B2, P51, P52, TD1, TD2), and in rank order inside a run.
- Support of a cluster = the number of distinct runs in it.
- Order: support (high first), then the best within-run rank of any member (low first), then run order.
- The representative of a cluster = the member with the best within-run rank. A tie goes to the earliest run.
- The alert list of the ensemble = the representatives in that order. Hits are counted at K = 1, 3 and 7.

## Arms
- E3 = base1 + B1 + B2 (primary).
- E2 = each of the 3 pairs (report the mean and the range).
- E7 = all 7 single-agent runs (secondary, mixed prompts).

## Scoring
- Pass 1 ($0): a cluster is a hit if it contains the alert that its run's own judge marked as the hit (grade 2, finding_index).
- Pass 2 (fair): the frozen judge grades the first 1, 3 and 7 representatives of E3 and E7. One null pass (mismatched pairs) on E3 K=7. Stop at $12.

## Primary measure and pass line
- Primary: E3 re-judged hits at K=3 against v4 re-judged at K=3 (10) and against the best single plain run. Exact McNemar test, paired per PR.
- E3 is "worth taking to set 5" only if all three hold:
  1. E3 at K=3 >= v4 at K=3 + 2 (so 12 or more),
  2. E3 at K=7 >= v4 at K=7 (13),
  3. E3 cost per PR (the sum of its runs' $) < v4's $7.60.
- Also reported: alerts shown per PR (capped at K) and total distinct alerts (clusters).
