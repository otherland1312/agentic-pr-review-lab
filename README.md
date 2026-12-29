# Review agent lab

**A test bench for AI code reviewers on real bugs that got through code review.**

[![Tests](https://github.com/otherland223/agentic-pr-review-lab/actions/workflows/tests.yml/badge.svg)](https://github.com/otherland223/agentic-pr-review-lab/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/otherland223/agentic-pr-review-lab)](https://github.com/otherland223/agentic-pr-review-lab/releases)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

For teams that build or choose an AI code reviewer and want to know what it misses. The lab takes merged PRs of
[n8n-io/n8n](https://github.com/n8n-io/n8n) that caused a bug that a later PR fixed, and asks each review design if it
names that bug at merge time. n8n is the first target. Set, plan and judge get a hash before each scored run, and
failed experiments are published too. Start page:
[otherland223.github.io/agentic-pr-review-lab](https://otherland223.github.io/agentic-pr-review-lab/).

<p align="center">
<img src="docs/img/designs.svg" width="900" alt="Bugs found of 34 at the first 3 and the first 7 alerts, and the cost per PR, for the four designs that one judge graded the same way. One plain agent: 10 and 11, 1.21 dollars per PR. Vote of 3 plain runs: 11 and 11, 3.27 dollars. Reviewer v4: 10 and 13, 7.60 dollars. Vote of 7 runs: 12 and 13, 8.47 dollars. The designs are close together.">
</p>

Set 4 has 34 PRs, one model judge and no human check yet. On it:

- No design showed a difference that the test can detect. In the first 3 alerts, the multi-agent reviewer v4 and one
  plain agent each find 10 of 34, and the plain agent costs about one sixth as much. With 34 PRs a true gap of 15
  points shows in about 1 of 3 tests. All designs: [LEADERBOARD.md](docs/LEADERBOARD.md).
- 15 of the 34 bugs were never found, by any run of any design. Three possible causes, none tested: the bug needs
  facts that are not in the PR, the bug label is wrong, or all designs share one limit, because reviewers and judge
  are all Claude 5.5 models.
- The closest published benchmark reports higher rates, with another model, other repos and other bugs:
  [RESEARCH.md](docs/RESEARCH.md).

| Word | Meaning |
|---|---|
| Hit | A frozen model judge says that an alert names the later-fixed bug |
| K | How many alerts a reader reads from the top. "10 at K=3" means 10 bugs named in the first 3 alerts |
| Reviewer v4 | The multi-agent reviewer: some agents write bug ideas, others write a test for each idea |
| Plain agent | One agent (Claude Opus 5.5, high effort, at most 100 turns) with the same PR files as v4 |
| Seen data | PRs that were looked at before. A test on seen data can drop an idea, but cannot prove one |

## Recompute the numbers

Python 3.10 or newer, no packages, no model calls, no cost. The commands recompute the published numbers from the
stored rows. The reviewer runs themselves need evaluation data that is not in this repo ([RUN.md](docs/RUN.md)).

```bash
git clone https://github.com/otherland223/agentic-pr-review-lab.git
cd agentic-pr-review-lab
python3 method/recompute_set4.py         # first line: Reviewer v4, set 4, all its alerts:  14 of 34 (41 %), ...
python3 method/recompute_experiments.py  # the numbers of each experiment card
python3 docs/freeze/verify.py            # last line: 51 match, 0 mismatch
python3 run_tests.py                     # 4 modules SKIPPED (they need private code and data), all others OK
```

## How it works

<p align="center">
<img src="docs/img/test-bench.svg" width="900" alt="Attribution traces a later fix to the PR that caused the bug, or abstains. Model reviewers check each label, with planted wrong labels between them. Wrong labels leave the set. The set is frozen by hash. The reviewer runs on each PR, and a frozen judge decides if an alert names the bug. A null control with an unrelated bug must get &quot;no&quot;. A human check of the hits is still open.">
</p>

- Bug labels: A model traces each later fix to the PR that caused the bug. For set 4, 194 fixes gave 34 bug PRs.
  Model reviewers then check each label. They caught 8 of 10 planted wrong labels, so some wrong labels can remain.
- Freeze: Set, code, judge and plan get a sha256 hash before each scored run, and each new reviewer version gets
  a new set. The dates are not signed by a third party. Public copies and a check script: [docs/freeze](docs/freeze/README.md).
- Judge control: The judge also gets alerts paired with an unrelated bug and must say "no". This catches a lenient
  judge, not one that misses a real hit.
- Against overfit: Prompt rules must name general bug classes. A test rejects PR numbers and file names in prompts.

Reviewer v4 writes bug ideas with Claude Opus 5.5 agents and one test per idea, mostly with Claude Sonnet 5.5. It keeps
an idea only if the test fails on the PR and passes on the base. A passing test shows a behaviour change, not that the
change is a bug. The agents run in a sandbox without direct network, and nothing is posted to GitHub. The same flow
also runs as an [n8n workflow](n8n-workflows/AGENT-PR-CHECK-MAS.md).

## Results

The PRs of sets 1, 2 and 4 were merged after the training cutoff of the model, and no set was used to design the
version that it scored. Results of different sets are never added together.

Before the set-4 run, the main measure was fixed as v4 in all its alerts against the plain agent in its first 7. It
favours v4, which writes about 4 times more alerts. The fair comparison, with one judge that sees only the first K
alerts, is the chart above and [EXPERIMENTS.md, card 5](docs/EXPERIMENTS.md#5-a-fair-judge-for-the-first-k-alerts).

| Result | Number | 95 % interval |
|---|---|---|
| Reviewer v4, set 4, all alerts (fixed main measure) | 14 of 34 (41 %) | 25-59 % |
| Plain agent, set 4, first 7 alerts (fixed main measure) | 11 of 34 (32 %) | 17-51 % |
| Same PRs: both / only v4 / only plain agent / neither | 10 / 4 / 1 / 19 (p = 0.375) | |
| Reviewer v4, set 2, all alerts | 9 of 24 (38 %) | 19-59 % |
| Reviewer v3, set 1 (unseen), all alerts. On its own design PRs: 65 % | 11 of 39 (28 %) | 15-45 % |
| Judge control on set 4: "yes" to an unrelated bug | 0 of 34 (v4), 0 of 28 (plain agent) | |

- p is the exact McNemar test on the same PRs. Rows: [set4-rows.csv](method/data/set4-rows.csv). One hit, step by
  step: [WORKED-EXAMPLE.md](method/WORKED-EXAMPLE.md). All sets and the bug attribution: [RESULTS.md](method/RESULTS.md).
- An audit fault voided both plain-agent runs on 2 PRs. Without it, the fixed main measure could be 14 against 12
  (p = 0.63). The set stays as scored ([NEGATIVE-RESULTS.md, 6c](method/NEGATIVE-RESULTS.md)).
- Cost per PR at API list price: v4 $7.60, plain agent $1.21. The runs used a Claude subscription, so this is the list
  value of the tokens, not money paid.

One model agent sorted the 37 bugs that v4 missed on sets 2 and 4 by the fact that a reviewer needed. 18 need intent
that is not written down in public, and public outside facts could help on at most 9. This is a hypothesis, not a
measurement: [WHAT-LIMITS-THE-REVIEWER.md](method/WHAT-LIMITS-THE-REVIEWER.md).

Each reviewer version had a pass rule written before the check, and most failed: [EXPERIMENTS.md](docs/EXPERIMENTS.md),
[ATTEMPTS.md](method/ATTEMPTS.md), [NEGATIVE-RESULTS.md](method/NEGATIVE-RESULTS.md).

## Limits

- Small sets, mostly one run per design. Runs of the same design differ by about 2 bugs.
- Model judge and model labels only. The judge is a Claude 5.5 model, like the reviewers, so it may favour their wording.
- False alarms on PRs without a known bug are not measured yet: the run is done, the human rating is open.
- Offline replay. The PR authors never saw an alert. The sets hold only bugs that got through human review and the AI
  review bot that n8n uses, so they do not measure that bot.
- The CI containers are not the agent sandbox: they run PR code as root, with network. Do not use them for PRs that you
  do not trust.

Next: a human check of labels and judge, a judge from another vendor, a reviewer on a second model family, repeat runs,
and a held-back set for an official rank ([BENCHMARK.md](docs/BENCHMARK.md)).

## Folders

| Folder | Content |
|---|---|
| [`reviewer/`](reviewer/README.md) | the reviewer, its sandbox, runners and judges |
| [`attribution/`](attribution/README.md) | from a fix back to the PR that caused the bug |
| [`candidates/`](candidates/README.md) | one card for each review design on the leaderboard |
| [`method/`](method/RESULTS.md) | results, negative results, design records, the rows of each experiment |
| [`n8n-workflows/`](n8n-workflows/) | the reviewer, a [risk check](n8n-workflows/AGENT-PR-RISK.md) and the attribution as n8n workflows |
| [`process-model/`](process-model/VALIDATION.md) | a local model of the CI of n8n PRs |
| [`cloud/`](cloud/README.md) | the stored tests as Kubernetes jobs, local or on GKE |
| [`tools/`](tools/README.md), [`docs/`](docs/RUN.md) | quick checks and charts, how to run, the start page |

Plans, hash files and panel reviews of each run are in a separate audit repo that is not public yet.

## How it was made

AI agents (Claude, in Claude Code) wrote most of the code, the plans and these texts, ran the experiments and reviewed
the plans. These are AI reviews, not peer review. The PI chose the questions, set the budgets and made the decisions.

Independent project, December 2026, public data only. n8n did not make it and does not endorse it.
[CHANGES.md](CHANGES.md) · [MIT licence](LICENSE)
