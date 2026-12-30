# Review agent lab

**A lab that measures AI code reviewers on real bugs that got through code review.**

[![Tests](https://github.com/otherland223/agentic-pr-review-lab/actions/workflows/tests.yml/badge.svg)](https://github.com/otherland223/agentic-pr-review-lab/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/otherland223/agentic-pr-review-lab)](https://github.com/otherland223/agentic-pr-review-lab/releases)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

This lab compares AI code review designs on real bugs. Each case is a merged PR that caused a bug. A later PR fixed
that bug. Each design reads the PR as it was at merge time. A frozen model judge decides if an alert names the bug.

On the first target, [n8n-io/n8n](https://github.com/n8n-io/n8n), no design was measurably better than one plain agent.
The plain agent costs about one sixth of the multi-agent reviewer. The set has only 34 PRs, so it cannot rank designs.

For people who build or evaluate AI code reviewers. You can recompute all published numbers. You cannot run your own
reviewer on the sets yet, because the evaluation data is not public. Start page:
[otherland223.github.io/agentic-pr-review-lab](https://otherland223.github.io/agentic-pr-review-lab/).

| Word | Meaning |
|---|---|
| Alert | One problem that a reviewer reports, with file and line |
| Hit | The judge says that an alert names the bug |
| K | The number of alerts that a reader reads from the top |
| Set | The bug PRs from the fixes of a few weeks. Each set is scored once |
| Seen data | Results that were known when a design was made. They can stop an idea, not prove it |
| PI | The person who leads the lab and makes the decisions |

## How the lab measures

<p align="center">
<img src="docs/img/test-bench.svg" width="900" alt="Attribution traces a later fix to the PR that caused the bug, or abstains. Model reviewers check each label, with planted wrong labels between them. Wrong labels leave the set. The set is frozen by hash. The reviewer runs on each PR, and a frozen judge decides if an alert names the bug. A null control with an unrelated bug must get &quot;no&quot;. A human check of the hits is still open.">
</p>

1. Cases. A model traces each fix back to the PR that caused the bug. Model reviewers check each label. Planted wrong
   labels test the reviewers. Code: [`attribution/`](attribution/README.md).
2. Freeze. The set, the code, the judge and the plan get a sha256 hash before the scored run. Each new reviewer version
   gets a new set. `docs/freeze/verify.py` checks the 51 frozen files in this repo ([docs/freeze](docs/freeze/README.md)).
3. Replay. Each design reads the PR at its merge commit, in a sandbox without direct network. It writes a ranked list
   of alerts. Nothing goes to GitHub. Code: [`reviewer/`](reviewer/README.md).
4. Judge. The judge reads the first K alerts and the fix. As a control, it also gets alerts with an unrelated bug. It
   must say "no" to them.
5. Board. Hits at K = 1, 3 and 7, with 95 % intervals, a paired test and the cost per PR. Designs that the test cannot
   separate are in one group: [LEADERBOARD.md](docs/LEADERBOARD.md), [BENCHMARK.md](docs/BENCHMARK.md).

Prompt rules must name general bug classes. A test refuses PR numbers and file names in prompts. Failed experiments
are published too: [EXPERIMENTS.md](docs/EXPERIMENTS.md).

The parts are not tied to n8n, but they ran only on n8n. The attribution, the runners and the judge need private
data, so their tests are skipped here. The plans and panel reviews are in an audit repo that is not public yet.

## First target: n8n

n8n is an open-source workflow tool in one large TypeScript repository. The lab uses it for its real, public data. It
does not build a product on n8n. n8n merges many PRs each week, and PR titles mark bug fixes (`fix(core): ...`). The
PRs in the sets passed human review and the AI review bot of n8n. So each bug got through real review.

A set is not a random sample. It holds only bugs that somebody found and fixed within a few weeks. Set 4 comes from
194 fixes, merged from 29 October to 12 November 2026:

- For 76 fixes, the model named a PR that caused the bug.
- 25 of these PRs were too old or used before. The label reviewers rejected 17 of the other 51.
- 34 PRs remain. They were merged after the training cutoff of the models (June 2026).
- The set was frozen on 17 November 2026, before the first scored run.

Set 3 had only 8 PRs, and its label check failed, so the lab does not use it.

The two main designs:

- Reviewer v4 (multi-agent): Claude Opus 5.5 agents write bug ideas. Other agents, mostly Claude Sonnet 5.5, write a
  test for each idea. An idea stays only if its test fails on the PR and passes before it.
- Plain agent: one Claude Opus 5.5 agent, high effort, at most 100 turns, with the same PR files.

The votes combine several plain-agent runs. They were made after the set-4 results were known, so they are seen data.

<p align="center">
<img src="docs/img/designs.svg" width="900" alt="Bugs found of 34 at the first 3 and the first 7 alerts, and the cost per PR, for the four designs that one judge graded the same way. One plain agent: 10 and 11, 1.21 dollars per PR. Vote of 3 plain runs: 11 and 11, 3.27 dollars. Reviewer v4: 10 and 13, 7.60 dollars. Vote of 7 runs: 12 and 13, 8.47 dollars. The designs are close together.">
</p>

On set 4, with one model judge and no human check:

- The test shows no difference between the designs. At K = 3, reviewer v4 and the plain agent each find 10 of 34.
  With 34 PRs, the test finds a real gap of 15 points only 1 time in 3.
- No run of any design found 15 of the 34 bugs. Possible causes, not tested: the bug needs facts outside the PR, the
  label is wrong, or all designs share a limit of the Claude 5.5 models.
- Published benchmarks give higher rates on other bugs: 55 % at K = 3 in CRBugBench (older Claude model), and 72.5 % for
  Claude Code with Opus 5.5 on severe bugs in a vendor benchmark ([RESEARCH.md](docs/RESEARCH.md)).

Also for n8n: the reviewer, a risk check and the attribution as [n8n workflows](n8n-workflows/), and a local copy of
the n8n PR checks ([`process-model/`](process-model/VALIDATION.md)).

## Recompute the numbers

You need Python 3.10 or newer. No packages, no model calls, no cost. The commands recompute the numbers from the
stored rows. They do not run a reviewer ([RUN.md](docs/RUN.md)).

```bash
git clone https://github.com/otherland223/agentic-pr-review-lab.git
cd agentic-pr-review-lab
python3 method/recompute_set4.py         # first line: Reviewer v4, set 4, all its alerts:  14 of 34 (41 %), ...
python3 method/recompute_experiments.py  # the numbers of each experiment card
python3 docs/freeze/verify.py            # last line: 51 match, 0 mismatch, 133 not checkable here ...
python3 run_tests.py                     # 4 of 8 modules SKIPPED (they need private data), the others OK
```

## Results

The lab never adds results of different sets together. Before the set-4 run, the main measure was fixed: v4 with all
its alerts against the plain agent with its first 7. This favours v4, which writes about 4 times more alerts. The fair
comparison at the same K is the chart above
([EXPERIMENTS.md, card 5](docs/EXPERIMENTS.md#5-a-fair-judge-for-the-first-k-alerts)).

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
  step: [WORKED-EXAMPLE.md](method/WORKED-EXAMPLE.md). All results: [RESULTS.md](method/RESULTS.md).
- An audit check voided both plain-agent runs on 2 PRs by mistake. Without it, the main measure could be 14 against 12
  (p = 0.63) ([NEGATIVE-RESULTS.md, 6c](method/NEGATIVE-RESULTS.md)).
- Cost per PR at API list price: v4 $7.60, plain agent $1.21. The runs used a subscription, so this is not money paid.
- A model sorted the 37 bugs that v4 missed on sets 2 and 4. 18 need intent that is not written in public. This is
  a hypothesis, not a measurement ([WHAT-LIMITS-THE-REVIEWER.md](method/WHAT-LIMITS-THE-REVIEWER.md)).

## Limits

- Small sets, mostly one run per design. Runs of the same design differ by about 2 bugs.
- A set holds only bugs that were found and fixed within weeks, in one repository.
- Only model judges and model labels. The judge is a Claude 5.5 model, like the reviewers.
- False alarms are not measured yet. The run is done, the human rating is open.
- Offline replay: the PR authors never saw an alert.
- The CI containers are not the agent sandbox. They run PR code as root, with network. Do not use them for PRs that you
  do not trust.

Next: a human check of labels and judge, a judge from another vendor, a second model family, repeat runs, and a
held-back set for an official rank.

## How it was made

AI agents (Claude, in Claude Code) wrote most of the code and these texts, and ran the experiments. Other AI agents
reviewed them. These are not peer reviews ([reviews of this repository](docs/REVIEWS.md)). The PI chose the questions,
set the budgets and made the decisions.

Independent project, December 2026, public data only. n8n did not make it and does not endorse it.
[CHANGES.md](CHANGES.md) · [MIT licence](LICENSE)
