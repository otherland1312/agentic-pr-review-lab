# Experiments

Every experiment of the lab, the failed ones too, newest first. Each card gives the question, the rule that we fixed
before the run, the result, the cost and what we learned. The words set 4, hit, K, plain agent, arm, null control and
seen data are explained in the [README](../README.md#words-used-here).

How to read the numbers:

- Set 4 has only bugs that got through review and were found later (survivorship). A hit is a bug that the review
  process missed and the reviewer named.
- Cost is the reviewer run at API list price in USD, without the judge.
- p is the two-sided exact McNemar test on the paired PRs. With 34 PRs, a gap of 2 or 3 bugs is noise. Most cards
  make several comparisons on the same PRs with no correction, so a single p below 0.05 would still be weak.
- All experiments since card 2 ran on set 4, after we had looked at it. They can drop an idea or pick one for the next
  set. They cannot prove one. Set 5 is an unseen set that is ready. It runs when the PI decides on its budget and on
  which designs go into it.
- Models: every reviewer arm used Claude 5.5 models (the plain agent Claude Opus 5.5 at high effort, v4 Opus 5.5 for
  ideas and Sonnet 5.5 for most test steps). The judge is Claude Opus 5.5 at low effort. It sees the alert, the fix and
  the PR. A judge of the same family may favour the reviewers' wording.
- Rows: one row per PR for every experiment, in [method/data/set4-experiments.csv](../method/data/set4-experiments.csv).
  `python3 method/recompute_experiments.py` recomputes the numbers on this page, and `run_tests.py` checks them.
- Rules: we wrote the rule of each experiment before its paid run. The full plans are in the audit repo, which is not
  public yet. This page gives each rule in short. The rules of the voting test are copied here unchanged:
  [method/rules/2026-12-29-vote-RULES.md](../method/rules/2026-12-29-vote-RULES.md) (sha256 starts with `f50b9ef5`).

## Summary

| # | Experiment | Verdict | Cost |
|---|---|---|---|
| 8 | [Voting of several plain runs](#8-voting-of-several-plain-runs) | Failed its rule | $6.61 judge |
| 7 | [A written ticket for v4](#7-a-written-ticket-for-v4) | Failed its rule | $134.27 |
| 6 | [Ticket leak probe](#6-ticket-leak-probe) | Measurement: 3 of 34 tickets leak | $2.62 |
| 5 | [A fair judge for the first K alerts](#5-a-fair-judge-for-the-first-k-alerts) | Measurement: corrects one earlier number | $6.23 |
| 4 | [Sorting v4's alerts](#4-sorting-v4s-alerts) | Ranker failed its rule. Voter met its line, not a finding | $22.72 |
| 3 | [Single-agent pilot](#3-single-agent-pilot) | No difference shown | $1.03 to $1.41 per PR |
| 2 | [Reviewer v4 and one plain agent](#2-reviewer-v4-and-one-plain-agent) | No difference shown | $7.60 and $1.21 per PR |
| 1 | [Reviewer v3 and v4 on fresh sets](#1-reviewer-v3-and-v4-on-fresh-sets) | v3 failed on a fresh set. v4 against v3: no difference shown | $6.17 and $8.27 per PR |

Together, the cards give the result in the [README](../README.md#review-agent-lab): no design showed a difference that
34 PRs can detect, and 15 bugs were never found. Counting all alerts of every run, 19 of the 34 bugs were found at least
once. In the first 7 alerts of every run it is 18, because one bug (PR 42815) was found only at alert 12 of v4's first
run.

---

## 8. Voting of several plain runs

**Question.** One run finds a bug by chance. Do several cheap runs that vote find more, at less cost than v4?

**Rule before the run.** Alerts of different runs match when they name the same file within 10 lines. Alerts that
more runs share go first. Primary arm E3 = 3 plain runs. Pass line: E3 at K=3 at least 2 more than v4 (so 12), E3 at
K=7 at least equal to v4 (13), and cheaper than v4. The rules also asked for votes of 2 runs, E3 against the best
single run, the alerts shown per PR and the number of distinct alerts.

**Result** (frozen judge on the first K alerts of each list):

| Reviewer | K=1 | K=3 | K=7 | $ per PR |
|---|---|---|---|---|
| Reviewer v4 | 5 | 10 | 13 | 7.60 |
| One plain agent | 7 | 10 | 11 | 1.21 |
| E3: vote of 3 plain runs | 7 | 11 | 11 | 3.27 |
| E7: vote of 7 runs of 3 single-agent designs (plain, P5, TD) | 8 | 12 | 13 | 8.47 |

- E3 against v4 at K=3: 4 bugs only E3 finds, 3 only v4 finds, p = 1.0.
- E3 against the best single plain run at K=3: 1 bug only E3 finds, none only the single run finds, p = 1.0.
- Votes of 2 plain runs (the 3 pairs, counted with the alert that each run's own judge marked, no new judge pass):
  at K=3 a mean of 11, range 9 to 12.
- Alerts shown per PR: E3 2.2 at K=3 and 2.8 at K=7 (96 distinct alerts in all), E7 2.6 and 4.2 (150 in all). v4
  shows 3 at K=3.
- v4 finds 3 bugs at K=7 that neither vote list finds in the judge pass (PRs 41716, 42459, 43160). Single runs found
  two of them: 42459 (the first plain run and one TD run) and 43160 (both P5 runs and both TD runs). Only 41716 was
  found by v4 alone.
- For 42459 (E3 and E7) and 43160 (E7), the vote list holds the alert that a single run's judge had marked, in its
  first 3. But the vote shows another alert of the same group first, and the judge did not grade that one a hit.
  E7 also has a hit on PR 40396 that no single run had. So the vote step or the judge is not fully stable on such cases.
- Null control (alerts paired with the wrong fix): 0 hits in 30 pairs.

**Verdict.** Failed its rule (11 at K=3, 11 at K=7). Cost of the judge pass $6.61.

**What we learned.** A vote of 3 runs gives 1 more bug than one run, at 2.7 times the cost. That is noise. Even 7 runs
together only equal v4 at 7 alerts.

## 7. A written ticket for v4

**Question.** Many missed bugs need the intent of the change. Does v4 find more when it gets a short ticket that a
model wrote from the PR text and the diff (not from the fix)?

**Rule before the run.** 10 PRs (7 that v4 missed, 3 that it found), drawn with a fixed seed from the PRs whose ticket
does not leak (card 6). Arm C = v4 as it is, arm T = v4 with the ticket and one sentence that points to it. Both in one
batch. Keep the ticket only if T finds at least 2 more bugs at K=7 than C, and at least one of them was never found
without a ticket.

**Result.**

| | K=3 | K=7 | Alerts per PR | $ per PR |
|---|---|---|---|---|
| C: v4 | 4 | 6 | 5.9 | 6.58 |
| T: v4 with the ticket | 3 | 5 | 5.1 | 6.45 |

T found no new bug and lost one (PR 41989). Null control: 0 hits in both arms.

**Verdict.** Failed its rule, so the ticket is dropped. Cost $134.27.

**What we learned.** v4 is noisy. The fresh run C found 3 of the 7 bugs that v4 missed in its first run on set 4
(PRs 34317, 41989, 43550). So "the bugs that v4 misses" changes from run to run.

## 6. Ticket leak probe

**Question.** A ticket that a model writes from the PR can give away the bug. Then a hit would be a leak, not a finding.

**Rule before the run.** A probe sees only the ticket and the PR title and guesses the bug. The frozen judge grades the
guess. A ticket leaks at grade 1 or 2. A text search looks for the number of the fix PR.

**Result.** 3 of 34 tickets leak (one at grade 2, two at grade 1). All 3 are bugs that v4 had found in all its alerts. No fix PR number
is in any PR text or ticket. Card 7 used only the 31 tickets that do not leak.

**Verdict.** Measurement: 3 of 34 tickets leak, and card 7 excludes them. Cost $2.62.

## 5. A fair judge for the first K alerts

**Question.** Earlier we counted K=3 from the position of the one alert that the judge marked in the full list. Does a
judge that sees only the first K alerts give the same count?

**Rule before the run.** The same frozen judge grades the first 1, 3 and 7 alerts of v4 and of the plain agent.

**Result.**

| K | v4 | Plain agent | Both | Only v4 | Only plain | p |
|---|---|---|---|---|---|---|
| 1 | 5 | 7 | 4 | 1 | 3 | 0.625 |
| 3 | 10 | 10 | 7 | 3 | 3 | 1.0 |
| 7 | 13 | 11 | 10 | 3 | 1 | 0.625 |

Null control: 0 hits in 34 pairs. Cost $6.23.

**Verdict.** Measurement. The earlier count of 7 for v4 at K=3 was too low. The old method could see only one matching alert per PR,
so it missed other correct alerts in the first 3. The fair count is 10.

**What we learned.** With a reader who reads 1 to 3 alerts, v4 does not find more than one plain agent. Its small lead
shows only at 7 alerts.

## 4. Sorting v4's alerts

**Question.** v4 finds bugs but writes about 6 alerts per PR. Can a better order put the bug near the top?

**Rule before the run.** Five orders of v4's stored alerts: the original, a voter (alerts that the plain agent also
names go first), a model ranker in 2 runs, and voter with the ranker as tie-break. The judge grades the new first 3.
An order passes if it beats the original by at least 2 bugs at K=3 and loses none at K=7. The ranker must pass in both
runs.

**Result** (K=3, re-judged): original 10, voter 12, ranker 10 and 9, voter with ranker 12. Null control: 0 hits.

**Verdict.** The ranker failed its rule. The voter met its line with the smallest gap the rule allows (2), after 4
orders were tried on seen data, and inside the noise. So it is not a finding. Its K=7 count comes from the position of
v4's marked alert, not from a new judge pass. The voter needs a plain-agent run on each PR, so v4 with the voter costs
about $8.81 per PR. Cost of the test $22.72.

## 3. Single-agent pilot

**Question.** Can better input make one cheap agent as good as v4?

**Rule before the run.** Three arms, 2 runs each, on the 34 PRs. B = the plain agent again. P5 = the plain agent with
all of v4's prompt texts. TD = the plain agent with a written ticket. A screen drops an arm that loses 2 or more bugs
net against B, writes more than 3 alerts per PR, costs more than $3 per PR, or gets a hit in the null control. An arm
counts as better only with a clear gain over B in both runs.

**Result** (hits at K=7, run 1 / run 2): B 9 / 9, P5 9 / 7, TD 10 / 10. Cost per PR: B $1.03, P5 $1.41, TD $1.19.
Here the judge saw all alerts, and K comes from the position of the alert it marked. Card 5 shows that this method
can count too few hits at small K, so these rows are not on the same scale as cards 5 and 8.

**Verdict.** No difference shown. Both arms pass the screen (P5 net -1, TD net +1, null controls clean), but no arm is
clearly better than B. P5 gains 2 PRs and loses 2. TD gains 1 on both runs, inside the noise.
The two runs of B found the same 9 bugs, but the first plain run from card 2 found 11. So one design moves by about 2
bugs from batch to batch.

## 2. Reviewer v4 and one plain agent

**Question.** Does the multi-agent reviewer find more escaped bugs than one plain agent with the same files?

**Rule before the run.** Set 4 was frozen by hash before the run. Main measure: hits of the plain agent at K=7 against
hits of v4 in all its alerts, paired exact McNemar test. The two arms are not measured the same way: v4 writes about 6
alerts per PR, so all its alerts favour it. Card 5 gives the fair count.

**Result.** v4 14 of 34, the plain agent 11 of 34, p = 0.375. Cost per PR: v4 $7.60, plain $1.21. Alerts per PR: 6.4
and 1.7. Full result, rows and one worked example: [RESULTS.md](../method/RESULTS.md),
[set4-rows.csv](../method/data/set4-rows.csv), [WORKED-EXAMPLE.md](../method/WORKED-EXAMPLE.md).

**Verdict.** No difference shown. Card 5 later judged both reviewers the same way at K=1, 3 and 7.

## 1. Reviewer v3 and v4 on fresh sets

**Question.** Does a reviewer that does well on the PRs it was designed on keep that rate on PRs it has never seen?

**Result.** Reviewer v3 found 15 of its 23 design PRs (65 %), but 11 of 39 on the fresh set 1 (28 %), at $6.17 per PR.
The two sets can differ in difficulty and in how the labels were made, so the drop is a warning sign of overfit, not a
proof.
Reviewer v4 found 9 of 24 on set 2 (38 %) at $8.27 per PR, which is not better than v3 within the noise. Details:
[RESULTS.md](../method/RESULTS.md), four later versions that failed their checks: [ATTEMPTS.md](../method/ATTEMPTS.md).

**What we learned.** Only fresh sets that are frozen before the run give a rate that we can believe. This is why the
lab freezes each set, plan and judge by hash.

---

**Limits of all cards.** A model judged every hit, and no human has checked the judge. One run per arm, except where a
card says 2. All arms use Claude 5.5 models, so the cards cannot separate the design from the model. Set 4 has 34 PRs from
one TypeScript monorepo. Some bug labels can be wrong, because tracing a fix back to its cause is not exact (see
[RESEARCH.md](RESEARCH.md)). All costs are at API list price. The runs used a subscription, so the real spend was
different.
