# The benchmark: which review strategies find real bugs

**Question:** which way of reviewing code with AI agents finds the bugs that got through human review, at what cost and
with how many false alarms?

A demo shows the bugs that a reviewer finds. It does not show the ones that it misses, or how much noise it makes. This
lab measures both on real history: merged pull requests (PRs) that caused a bug that a later PR fixed. The lab does not
build one reviewer. It compares review strategies under the same rules.

Status: a concept with a first board. The board is from data that we already used to change the designs, so it is for
exploring: [LEADERBOARD.md](LEADERBOARD.md).

## Three parts that can be swapped

| Part | What it is | Now |
|---|---|---|
| Target | a repository with bug cases: the PR that brought the bug in, and the PR that fixed it | n8n: set 4 (34 PRs, seen), set 5 (held back, not used yet) |
| Candidate | one review strategy: model, design, tools, what it may read, budget | 8 cards in [`candidates/`](../candidates/README.md) |
| Measure | the same scoring for every candidate | bugs found in the first 1, 3 and 7 alerts, cost per PR |

n8n is the first target, not the subject. A second target repository can use the same bug search ([`attribution/`](../attribution/README.md)).

## Rules

1. **Frozen before the run.** The card of the candidate, the case list and the judge get a hash before a scored run.
   A run with a changed card is a new candidate.
2. **Same input for everybody.** Each candidate gets the PR as it was at merge time: the diff, the repository at the
   merge commit, and the PR text. Nothing from after the merge. Extra context, for example a ticket, is part of the
   card and makes it a different candidate.
3. **Same output.** A ranked list of alerts: file, line, problem. The board reads only the first K.
4. **Same judge.** One frozen judge decides for each alert whether it names the bug. It sees only the first K alerts,
   so a long list gets no extra chances.
5. **Seen and held back.** Seen data is for building and exploring. An official rank needs a held-back set that no
   design decision used.
6. **Every run is published,** the failed ones too, with its cost.

## Measures

| Measure | Why | Now |
|---|---|---|
| Found at 3 alerts (recall at K=3), with a 95% interval | main number: a reader looks at the first few alerts | yes |
| Found at 1 and at 7 alerts | how good the order is, and how much more a patient reader gets | yes |
| False alarms on clean PRs | a candidate that alerts on everything would score well on recall alone | **not yet: needs a set of clean PRs** |
| Cost and time per PR | at API list price | yes |
| Spread between repeat runs | one run of a candidate can be lucky | partly (2 runs for 3 candidates) |
| Confirmed by a test | the alert comes with a test that fails before the fix and passes after it | the jobs exist ([`cloud/`](../cloud/README.md)), not scored yet |

**Groups, not places.** A candidate is in the top group when an exact paired test against the candidate with the most
hits does not show a difference (p ≥ 0.05). With 34 PRs all candidates are in one group.

## What is worth testing

| Question | Candidates |
|---|---|
| Does a team of agents beat one agent with the same budget? | single agent, multi-agent, votes of several runs, at equal cost |
| Does more context help? | diff only, full repository, ticket, history of the changed files |
| Does a check help? | alerts with a test that must fail on the merge, against alerts without a check |
| Is it the model or the design? | the same design on a second model family, and on an open-weights model on a PC |
| What does a tool without AI find? | a static analysis baseline, for example Semgrep or CodeQL |
| Where does more budget stop helping? | the same candidate at several budgets: a curve, not one point |

## What limits the results now

- **Too few cases.** With 34 PRs, a true gap of 15 points shows in about 1 of 3 tests. A gap of 10 points needs about
  200 PRs for a test that finds it 4 times in 5 (our rough estimate for a paired test, not a fixed number). More n8n history and a second and third repository are the way to get there.
- **One model family.** All candidates and the judge are Claude 5.5 models. A judge from another vendor and a human check
  of a sample are open.
- **Labels.** The bug search can be wrong. Our label check caught 8 of 10 planted wrong labels.
- **Training data.** A model may have seen a fix. Cases after the model's training cutoff get their own number.

## Next steps

| Step | Spend |
|---|---|
| A set of clean PRs (no later fix) for false alarms | small |
| New candidates: a second model family, a static analysis baseline, an open-weights model | medium |
| One candidate on part of a published benchmark, to see whether our setup gives their numbers ([RESEARCH.md](RESEARCH.md)) | small |
| A second target repository | medium |
| The official run on the held-back set 5 | the PI decides |
