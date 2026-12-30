# Review agent lab

**A lab that measures AI code reviewers on real bugs that got through code review.**

[![Tests](https://github.com/otherland223/agentic-pr-review-lab/actions/workflows/tests.yml/badge.svg)](https://github.com/otherland223/agentic-pr-review-lab/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/otherland223/agentic-pr-review-lab)](https://github.com/otherland223/agentic-pr-review-lab/releases)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

A lab for comparing AI code review designs on real bugs. It takes merged PRs that caused a bug that a later PR
fixed, gives each review design the PR as it was at merge time, and counts how often its alerts name that bug. The
repository with the bugs is the target, and each review design is a candidate. The first target is
[n8n-io/n8n](https://github.com/n8n-io/n8n). On its set 4 (34 PRs), no design was measurably better than one plain
agent, which costs about one sixth as much as the multi-agent reviewer. The set is too small to rank designs, and the
data is seen, so this is for exploring.

For people who build or evaluate AI code reviewers. Anybody can recompute every published number. Running an own
reviewer on the sets is not possible yet, because the evaluation data is not public. Start page:
[otherland223.github.io/agentic-pr-review-lab](https://otherland223.github.io/agentic-pr-review-lab/).

| Word | Meaning |
|---|---|
| Alert | One problem that a reviewer reports, with file and line. A reviewer gives a ranked list |
| Hit | A frozen model judge says that an alert names the later-fixed bug |
| K | How many alerts a reader reads from the top. "10 at K=3" means 10 bugs named in the first 3 alerts |
| Set | The bug PRs behind the fixes of one span of weeks of one target. A set is used for one scored run |
| Seen data | PRs whose results were known when a design was made. A test on seen data can drop an idea, but cannot prove one |
| PI | The person who leads the lab, chose the questions and made the decisions |

## How the lab measures

<p align="center">
<img src="docs/img/test-bench.svg" width="900" alt="Attribution traces a later fix to the PR that caused the bug, or abstains. Model reviewers check each label, with planted wrong labels between them. Wrong labels leave the set. The set is frozen by hash. The reviewer runs on each PR, and a frozen judge decides if an alert names the bug. A null control with an unrelated bug must get &quot;no&quot;. A human check of the hits is still open.">
</p>

1. Cases. For each bug fix in a span of weeks, a model traces the fix back to the PR that caused the bug, or abstains.
   Model reviewers check each label, with planted wrong labels between them. The PRs that keep a label form a set.
2. Freeze. Set, candidate code, judge and plan get a sha256 hash before the first scored run on the set. A new
   reviewer version gets a new set. The dates are not signed by a third party. `docs/freeze/verify.py` checks the
   51 frozen files that are published here. The other frozen files are edited copies or private
   ([docs/freeze](docs/freeze/README.md)).
3. Replay. Each candidate reads the PR at its merge commit, in a sandbox without direct network, and writes a ranked
   list of alerts. Nothing is posted to GitHub.
4. Judge. A frozen model judge reads the first K alerts and the later fix, and decides if an alert names the bug. It
   also gets alerts paired with an unrelated bug and must say "no". This catches a lenient judge, not a strict one.
5. Board. Hits at 1, 3 and 7 alerts, with 95 % intervals, an exact paired test and the cost per PR
   ([BENCHMARK.md](docs/BENCHMARK.md)). Candidates that the paired test cannot tell apart from the best one form one group.

Against overfit, prompt rules must name general bug classes, and a test rejects PR numbers and file names in prompts.
Failed experiments are published too.

## What the lab is made of

| Part | What it does | Where |
|---|---|---|
| Bug attribution | traces a fix back to the PR that caused the bug, and measures itself on fixes where the developer named the cause | [`attribution/`](attribution/README.md) |
| Sandbox and runners | run each candidate in a container without direct network. A proxy outside holds the token | [`reviewer/`](reviewer/README.md) |
| Judge | the frozen judge and its null control | [`reviewer/`](reviewer/README.md) |
| Freeze records | public copies of the hashes, and a script that checks the published files | [`docs/freeze/`](docs/freeze/README.md) |
| Candidates and board | one card for each review design, and the board that a script makes from the cards | [`candidates/`](candidates/README.md), [LEADERBOARD.md](docs/LEADERBOARD.md) |
| Test jobs | run the tests that reviewer v4 writes as Kubernetes jobs. Tested on a local kind cluster only, never on GKE | [`cloud/`](cloud/README.md) |
| Records | every experiment with its rule, result and cost, the failed ones too | [`method/`](method/RESULTS.md), [EXPERIMENTS.md](docs/EXPERIMENTS.md) |

The attribution, the runners and the judge need the private evaluation data, so their tests are skipped here. The
parts are not tied to one repository, but so far they ran only on n8n. A new target needs its own sets: its fixes,
attribution and label check. The plans and the panel reviews of each run are in an audit repo that is not public yet.

## First target: n8n

n8n is an open-source workflow tool in one large TypeScript repository. It was chosen for its real, public data, not as a
product to build on: many PRs are merged each week, PR titles mark bug fixes (`fix(core): ...`), and the PRs in
the sets passed human review and the AI review bot of n8n before the merge. So each bug in a set is a real bug that got through real
review. Each set holds the n8n PRs behind the bug
fixes of a few weeks, so a set is not a random sample: it holds only bugs that someone found and fixed within weeks.
Set 4 comes from the 194 fixes merged from 29 October to 12 November 2026. For 76 fixes the model named the PR that
caused the bug. 25 of those PRs were too old or used before, the label reviewers rejected 17 of the other 51, and 34
remain. Its PRs were merged on or after 1 July 2026, after the training cutoff of the models (June 2026). The set was
frozen on 17 November 2026, before the first scored run. Set 3 had only 8 PRs, and its label check failed, so it is
not used ([RESULTS.md](method/RESULTS.md)).

The two main candidates:

- Reviewer v4 (the multi-agent reviewer): some agents (Claude Opus 5.5) write bug ideas, and others (mostly Claude
  Sonnet 5.5) write a test for each idea. An idea stays only if its test fails on the PR and passes on the base. A
  passing test shows a behaviour change, not that the change is a bug.
- Plain agent: one agent (Claude Opus 5.5, high effort, at most 100 turns) with the same PR files as v4.

The votes combine several plain-agent runs. They were made after the set-4 results were known, so they are seen data.

<p align="center">
<img src="docs/img/designs.svg" width="900" alt="Bugs found of 34 at the first 3 and the first 7 alerts, and the cost per PR, for the four designs that one judge graded the same way. One plain agent: 10 and 11, 1.21 dollars per PR. Vote of 3 plain runs: 11 and 11, 3.27 dollars. Reviewer v4: 10 and 13, 7.60 dollars. Vote of 7 runs: 12 and 13, 8.47 dollars. The designs are close together.">
</p>

On set 4, with one model judge and no human check yet:

- No design showed a difference that the test can detect. In the first 3 alerts, reviewer v4 and the plain agent each
  find 10 of 34. With 34 PRs the test detects a real gap of 15 points only about 1 time in 3. All designs:
  [LEADERBOARD.md](docs/LEADERBOARD.md).
- 15 of the 34 bugs were never found, by any run of any design. Three possible causes, none tested: the bug needs
  facts that are not in the PR, the bug label is wrong, or all designs share one limit, because reviewers and judge
  are all Claude 5.5 models.
- Published benchmarks report higher rates on other bugs and repos: 55 % in the first 3 comments for the best agent in
  CRBugBench (an older Claude model), and 72.5 % for Claude Code with Opus 5.5 on severe bugs in a vendor benchmark.
  How far they compare: [RESEARCH.md](docs/RESEARCH.md).

For n8n there are also n8n workflows ([`n8n-workflows/`](n8n-workflows/)): the reviewer, a risk check that tells a
reviewer where to look first, and the attribution. [`process-model/`](process-model/VALIDATION.md) is a local copy of
the CI of n8n PRs, so that the tests of a PR can run without GitHub.

## Recompute the numbers

Python 3.10 or newer, no packages, no model calls, no cost. The commands recompute the published numbers from the
stored rows. The reviewer runs themselves need evaluation data that is not in this repo ([RUN.md](docs/RUN.md)).

```bash
git clone https://github.com/otherland223/agentic-pr-review-lab.git
cd agentic-pr-review-lab
python3 method/recompute_set4.py         # first line: Reviewer v4, set 4, all its alerts:  14 of 34 (41 %), ...
python3 method/recompute_experiments.py  # the numbers of each experiment card
python3 docs/freeze/verify.py            # last line: 51 match, 0 mismatch, 133 not checkable here ...
python3 run_tests.py                     # 4 of 8 modules SKIPPED (they need private data), the others OK
```

## Results

Sets 1, 2 and 4 are n8n sets, merged after the training cutoff of the models. No set was used to design the reviewer
version that it scored first. Later designs on set 4, such as the votes, are seen data. Results of different sets are never added together.

Before the set-4 run, the main measure was fixed as v4 in all its alerts against the plain agent in its first 7. It
favours v4, which writes about 4 times more alerts, but it stays in the table because it was fixed first. The fair comparison, with one judge that sees only the first K
alerts, is the chart above and [EXPERIMENTS.md, card 5](docs/EXPERIMENTS.md#5-a-fair-judge-for-the-first-k-alerts).

| Result | Number | 95 % interval |
|---|---|---|
| Reviewer v4, set 4, all alerts (fixed main measure) | 14 of 34 (41 %) | 25-59 % |
| Plain agent, set 4, first 7 alerts (fixed main measure) | 11 of 34 (32 %) | 17-51 % |
| Same PRs: both / only v4 / only plain agent / neither | 10 / 4 / 1 / 19 (p = 0.375) | |
| Reviewer v4, set 2, all alerts | 9 of 24 (38 %) | 19-59 % |
| Reviewer v3, set 1 (unseen), all alerts | 11 of 39 (28 %) | 15-45 % |
| Reviewer v3, its own design PRs, all alerts | 15 of 23 (65 %) | |
| Judge control on set 4: "yes" to an unrelated bug | 0 of 34 (v4), 0 of 28 (plain agent) | |

- p is the exact McNemar test on the same PRs. Rows: [set4-rows.csv](method/data/set4-rows.csv). One hit, step by
  step: [WORKED-EXAMPLE.md](method/WORKED-EXAMPLE.md). All sets and the bug attribution: [RESULTS.md](method/RESULTS.md).
- An audit check read a `-p` option of the TypeScript compiler as a forbidden download, and voided both plain-agent
  runs on 2 PRs. Without it, the fixed main measure could be 14 against 12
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
- A set holds only bugs that were found and fixed within weeks, in one repository.
- Model judge and model labels only. The judge is a Claude 5.5 model, like the reviewers, so it may favour their wording.
- False alarms on PRs without a known bug are not measured yet: the run is done, the human rating is open.
- Offline replay. The PR authors never saw an alert. The sets hold only bugs that got through human review and the AI
  review bot that n8n uses, so they do not measure that bot.
- The CI containers are not the agent sandbox: they run PR code as root, with network. Do not use them for PRs that you
  do not trust.

Next: a human check of labels and judge, a judge from another vendor, a reviewer on a second model family, repeat runs,
and a held-back set for an official rank ([BENCHMARK.md](docs/BENCHMARK.md)).

## How it was made

AI agents (Claude, in Claude Code) wrote most of the code, the plans and these texts, ran the experiments and reviewed
the plans. These are AI reviews, not peer review ([reviews of this repository](docs/REVIEWS.md)). The PI chose the questions, set the budgets and made the decisions.

Independent project, December 2026, public data only. n8n did not make it and does not endorse it.
[CHANGES.md](CHANGES.md) · [MIT licence](LICENSE)
