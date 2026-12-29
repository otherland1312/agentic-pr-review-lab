# Experiments

Every experiment of the lab, the failed ones too, newest first. Each card gives the question, the rule that we fixed
before the run, the result, the cost and what we learned.

<p align="center">
<img src="img/designs.svg" width="900" alt="Bugs found of 34 at the first 3 and the first 7 alerts, and the cost per PR, for eight reviewer designs. All designs land between 8 and 13 bugs. Reviewer v4 finds 10 at 3 alerts and 13 at 7 alerts for 7.60 dollars per PR. One plain agent finds 10 and 11 for 1.21 dollars.">
</p>

**How to read the numbers**

- **Set 4** = 34 merged n8n PRs. Each PR caused a bug that a later PR fixed. The reviewer sees the PR at its merge
  commit. These bugs got through the review of the PR. So the set has only bugs that were found later (survivorship),
  and a hit is a bug that the review process missed.
- **Hit** = a frozen model judge says that an alert names the later-fixed bug (grade 2 of 0 to 2). No human has checked
  the hits yet.
- **K** = the number of alerts that a reader reads, from the top. "10 / 13" means 10 bugs in the first 3 alerts and 13 in
  the first 7.
- **Cost** = the reviewer run at API list price in USD, without the judge.
- **p** = two-sided exact McNemar test on the paired PRs. With 34 PRs, a gap of 2 or 3 bugs is noise.
- **Seen data.** We ran all experiments since the main result on set 4, after we had looked at it. So they can drop an
  idea or pick one for the next set. They cannot prove one. Set 5 is unseen and waits for a decision.
- **Rows.** One row per PR for every experiment: [method/data/set4-experiments.csv](../method/data/set4-experiments.csv).
  `python3 method/recompute_experiments.py` recomputes the numbers on this page. `run_tests.py` checks them.
- **Rules.** We wrote the rule of each experiment before its paid run. The full plans are in the audit repo, which is not
  public yet. This page gives each rule in short. The rules of the voting test are copied here unchanged:
  [method/rules/2026-12-29-vote-RULES.md](../method/rules/2026-12-29-vote-RULES.md) (sha256 starts with `f50b9ef5`).

## Summary

| # | Experiment | Verdict | Cost |
|---|---|---|---|
| 8 | [Voting of several plain runs](#8-voting-of-several-plain-runs) | Fails its pass line | $6.61 judge |
| 7 | [A written ticket for v4](#7-a-written-ticket-for-v4) | Dropped | $134.27 |
| 6 | [Ticket leak probe](#6-ticket-leak-probe) | 3 of 34 tickets leak | $2.62 |
| 5 | [A fair judge for the first K alerts](#5-a-fair-judge-for-the-first-k-alerts) | Corrects one earlier number | $6.23 |
| 4 | [Sorting v4's alerts](#4-sorting-v4s-alerts) | Ranker fails, voter passes inside noise | $22.72 |
| 3 | [Single-agent pilot](#3-single-agent-pilot) | No arm better than the plain agent | $1.03 to $1.41 per PR |
| 2 | [Reviewer v4 and one plain agent](#2-reviewer-v4-and-one-plain-agent) | No difference shown | $7.60 and $1.21 per PR |
| 1 | [Reviewer v3 and v4 on fresh sets](#1-reviewer-v3-and-v4-on-fresh-sets) | Overfit found, v4 not better than v3 | $6.17 and $8.27 per PR |

**What the experiments say together.** Every design lands between 8 and 13 of the 34 bugs. More agents, other prompts, a
ticket, a ranker and votes do not move this much. Over all runs of all designs, 19 of the 34 bugs were found at least
once, and 15 never. An earlier sort of the misses found that most of them need facts that are not in the PR
([WHAT-LIMITS-THE-REVIEWER.md](../method/WHAT-LIMITS-THE-REVIEWER.md), a hypothesis). So the limit looks like missing
information, not the architecture of the reviewer. This is a pattern on seen data. Set 5 can test it.

---

## 8. Voting of several plain runs

**Question.** One run finds a bug by chance. Do several cheap runs that vote find more, at less cost than v4?

**Rule before the run.** Alerts of different runs match when they name the same file within 10 lines. Alerts that
more runs share go first. Primary arm E3 = 3 plain runs. Pass line: E3 at K=3 at least 2 more than v4 (so 12), E3 at
K=7 at least equal to v4 (13), and cheaper than v4.

**Result** (frozen judge on the first K alerts of each list):

| Reviewer | K=1 | K=3 | K=7 | $ per PR |
|---|---|---|---|---|
| Reviewer v4 | 5 | 10 | 13 | 7.60 |
| One plain agent | 7 | 10 | 11 | 1.21 |
| E3: vote of 3 plain runs | 7 | 11 | 11 | 3.27 |
| E7: vote of all 7 single runs | 8 | 12 | 13 | 8.47 |

- E3 against v4 at K=3: 4 bugs only E3 finds, 3 only v4 finds, p = 1.0.
- 3 bugs only v4 finds, in every list (PRs 41716, 42459, 43160).
- Null control (alerts paired with the wrong fix): 0 hits in 30 pairs.

**Verdict.** Fails (11 at K=3, 11 at K=7). Cost of the judge pass $6.61.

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

**Verdict.** Dropped. Cost $134.27.

**What we learned.** v4 is noisy. The fresh run C found 3 of the 7 bugs that v4 missed in its first run on set 4
(PRs 34317, 41989, 43550). So "the bugs that v4 misses" changes from run to run.

## 6. Ticket leak probe

**Question.** A ticket that a model writes from the PR can give away the bug. Then a hit would be a leak, not a finding.

**Rule before the run.** A probe sees only the ticket and the PR title and guesses the bug. The frozen judge grades the
guess. A ticket leaks at grade 1 or 2. A text search looks for the number of the fix PR.

**Result.** 3 of 34 tickets leak (one at grade 2, two at grade 1). All 3 are bugs that v4 had found. No fix PR number
is in any PR text or ticket. Card 7 used only the 31 tickets that do not leak.

**Verdict.** Done. Cost $2.62.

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

**Verdict.** The earlier count of 7 for v4 at K=3 was too low. The old method could see only one matching alert per PR,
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

**Verdict.** The ranker fails. The voter passes with the smallest gap the rule allows (2), which is inside the noise.
The voter needs a plain-agent run on each PR, so v4 with the voter costs about $8.81 per PR. Cost of the test $22.72.

## 3. Single-agent pilot

**Question.** Can better input make one cheap agent as good as v4?

**Rule before the run.** Three arms, 2 runs each, on the 34 PRs. B = the plain agent again. P5 = the plain agent with
all of v4's prompt texts. TD = the plain agent with a written ticket. A screen drops an arm that loses 2 or more bugs
net against B, writes more than 3 alerts per PR, costs more than $3 per PR, or gets a hit in the null control. An arm
counts as better only with a clear gain over B in both runs.

**Result** (hits at K=7, run 1 / run 2): B 9 / 9, P5 9 / 7, TD 10 / 10. Cost per PR: B $1.03, P5 $1.41, TD $1.19.
Here the judge saw all alerts, and K comes from the position of the hit.

**Verdict.** Both arms pass the screen (P5 net -1, TD net +1, null controls clean), but no arm is clearly better than
B. P5 gains 2 PRs and loses 2. TD gains 1 on both runs, inside the noise.
The two runs of B found the same 9 bugs, but the first plain run from card 2 found 11. So one design moves by about 2
bugs from batch to batch.

## 2. Reviewer v4 and one plain agent

**Question.** Does the multi-agent reviewer find more escaped bugs than one plain agent with the same files?

**Rule before the run.** Set 4 was frozen by hash before the run. Main measure: hits of the plain agent at K=7 against
hits of v4 in all its alerts, paired exact McNemar test.

**Result.** v4 14 of 34, the plain agent 11 of 34, p = 0.375. Cost per PR: v4 $7.60, plain $1.21. Alerts per PR: 6.4
and 1.7. Full result, rows and one worked example: [RESULTS.md](../method/RESULTS.md),
[set4-rows.csv](../method/data/set4-rows.csv), [WORKED-EXAMPLE.md](../method/WORKED-EXAMPLE.md).

**Verdict.** No difference shown. Card 5 later judged both reviewers the same way at K=1, 3 and 7.

## 1. Reviewer v3 and v4 on fresh sets

**Question.** Does a reviewer that does well on the PRs it was designed on keep that rate on PRs it has never seen?

**Result.** Reviewer v3 found 15 of its 23 design PRs (65 %), but 11 of 39 on the fresh set 1 (28 %), at $6.17 per PR.
Reviewer v4 found 9 of 24 on set 2 (38 %) at $8.27 per PR, which is not better than v3 within the noise. Details:
[RESULTS.md](../method/RESULTS.md), four later versions that failed their checks: [ATTEMPTS.md](../method/ATTEMPTS.md).

**What we learned.** Only fresh sets that are frozen before the run give a rate that we can believe. This is why the
lab freezes each set, plan and judge by hash.

---

**Limits of all cards.** A model judged every hit. One run per arm, except where a card says 2. Set 4 has 34 PRs from
one TypeScript monorepo. Some bug labels can be wrong, because tracing a fix back to its cause is not exact (see
[RESEARCH.md](RESEARCH.md)). All costs are at API list price. The runs used a subscription, so the real spend was
different.
