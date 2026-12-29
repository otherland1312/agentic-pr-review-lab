# Review agent lab

**A test bench for AI code reviewers on real bugs that got through code review.**

[![Tests](https://github.com/otherland223/agentic-pr-review-lab/actions/workflows/tests.yml/badge.svg)](https://github.com/otherland223/agentic-pr-review-lab/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/otherland223/agentic-pr-review-lab)](https://github.com/otherland223/agentic-pr-review-lab/releases)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

AI code reviewers are easy to build and hard to judge, because a demo shows the bugs that a reviewer finds, not the ones
that it misses. This lab takes merged PRs of a real project, [n8n-io/n8n](https://github.com/n8n-io/n8n), that caused a
bug that a later PR fixed, and asks each reviewer design whether it names that bug at merge time. The PR set, the plan
and the model judge get a hash before each scored run, and every experiment is published, the failed ones too. AI agents
wrote most of the code and the texts and ran the experiments. The PI chose the questions and made the decisions
([how it was made](#how-it-was-made)). Start page: [otherland223.github.io/agentic-pr-review-lab](https://otherland223.github.io/agentic-pr-review-lab/).

<p align="center">
<img src="docs/img/designs.svg" width="900" alt="Bugs found of 34 at the first 3 and the first 7 alerts, and the cost per PR, for the four designs that one judge graded the same way. One plain agent: 10 and 11, 1.21 dollars per PR. Vote of 3 plain runs: 11 and 11, 3.27 dollars. Reviewer v4: 10 and 13, 7.60 dollars. Vote of 7 runs: 12 and 13, 8.47 dollars. The designs are close together.">
</p>

What we found so far (set 4: 34 PRs, one model judge, no human check yet):

- No design showed a difference that we could detect. With a reader who reads the first 3 alerts, the multi-agent
  reviewer v4 and one plain agent each find 10 of the 34 bugs, and the plain agent costs about one sixth as much. With
  34 PRs the test can show only large gaps: a true gap of 15 points shows in about 1 of 3 tests.
- 15 of the 34 bugs were never found, in any run of any design. We see three explanations and have tested none of them:
  the bug needs facts that are not in the PR (a model sort of the misses points here), the bug label is wrong (our label
  check caught 8 of 10 planted wrong labels), or all designs share one limit, because all of them ran on Claude 5.5
  models and the judge is a Claude 5.5 model too.
- The closest published benchmark reports higher rates, with an older Claude model on other repos and other bugs:
  [docs/RESEARCH.md](docs/RESEARCH.md).
- Eight experiments, each with its rule, result, cost and verdict: [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md).
- The lab is becoming a benchmark for review strategies, with n8n as the first target: the concept is in
  [docs/BENCHMARK.md](docs/BENCHMARK.md), the first board (seen data) in [docs/LEADERBOARD.md](docs/LEADERBOARD.md).

[Recompute the numbers](#recompute-the-numbers) · [Words](#words-used-here) · [Benchmark](docs/BENCHMARK.md) · [Leaderboard](docs/LEADERBOARD.md) · [Experiments](docs/EXPERIMENTS.md) · [Research](docs/RESEARCH.md) · [Results](#results) · [Limits](#limits) · [Folders](#folders)

## Recompute the numbers

You need Python 3.10 or newer, and no packages. Nothing here calls a model or costs money. These commands recompute the
published numbers from the stored rows. They do not run a reviewer: the runs need evaluation data that is not in this
repo, so you can read the runs but not repeat them ([docs/RUN.md](docs/RUN.md)).

```bash
git clone https://github.com/otherland223/agentic-pr-review-lab.git
cd agentic-pr-review-lab
python3 method/recompute_set4.py
python3 method/recompute_experiments.py
python3 docs/freeze/verify.py
python3 run_tests.py
```

What you should see:

- `recompute_set4.py` prints the main result of set 4. Its first line is
  `Reviewer v4, set 4, all its alerts:  14 of 34 (41 %), ...`.
- `recompute_experiments.py` prints the numbers of each card in [EXPERIMENTS.md](docs/EXPERIMENTS.md). Its last lines
  are `No run of any design found 15 of 34 bugs ...` and why the count is 16 without one late hit.
- `verify.py` compares the published records with their frozen hashes. Its last line is `51 match, 0 mismatch`.
- `run_tests.py` gives one line per test module. 4 modules report `SKIPPED`, because they need private code and data.
  This is expected. All other modules report `OK`.

## Words used here

| Word | Meaning |
|---|---|
| Set 4 | 34 merged n8n PRs. Each caused a bug that a later PR fixed. We froze the set before the first scored run on it. Sets 1 to 3 are older sets of the same kind |
| Hit | A frozen model judge says that an alert names the later-fixed bug (grade 2 on a scale of 0 to 2) |
| K | The number of alerts a reader reads from the top. "10 at K=3" means 10 bugs named in the first 3 alerts |
| Reviewer v4 | The current multi-agent reviewer (code name `l3.1`): several agents write bug ideas, and other agents write a test for each idea |
| Plain agent | One agent (Claude Opus 5.5, high effort, at most 100 turns) that gets the same PR files as v4, with no extra steps |
| Arm, design | One reviewer set-up in an experiment |
| Null control | The judge also gets alerts paired with the wrong bug. It must say "no". A "yes" would show a judge that is too lenient |
| Seen data | PRs that we had already looked at. A test on seen data can drop an idea. It cannot prove one |
| p | Exact McNemar test on the same PRs. With 34 PRs, a gap of 2 or 3 bugs is noise |
| cubic | The AI review bot that n8n uses. Our bugs got through it too |

## What is in the lab

<p align="center">
<img src="docs/img/system-overview.svg" width="900" alt="Live path: an n8n workflow takes one PR, runs the CI jobs, and calls reviewer v4, whose agents run in a sandbox. The draft goes to a local file that a person reads. Test bench: later bug fixes are traced to the PR that caused them, labels are checked, the set is frozen, the same reviewer is replayed, and a frozen judge scores each PR.">
</p>

Colours in the diagrams: blue = AI agent, amber = human, green = automatic step or passed check, plain box = code and data.

| Part | What it does | What the test showed |
|---|---|---|
| [Test bench](method/RESULTS.md) | Traces each later bug fix to the PR that caused it. Freezes set, code and judge by hash before a run. | Reviewer v3 found 65 % on the PRs it was designed on and 28 % on unseen PRs. The sets can differ in difficulty, so this is a warning sign of overfit, not a proof |
| [PR reviewer v4](n8n-workflows/AGENT-PR-CHECK-MAS.md) | Agents write bug ideas, then a test for each idea. The test must fail on the PR and pass on the base (the code before the PR). | In the first 3 alerts: 10 of 34, the same as one plain agent. In all its alerts (about 6 per PR): 14 of 34 |
| [Risk check](n8n-workflows/AGENT-PR-RISK.md) | Reads a PR and tells the reviewer which rules apply, what can go wrong and where to look first. | A first version with risk tiers failed its one test. PR size did better (the test setup favours size). So it gives facts and a hint, no tier |
| [Agent sandbox](reviewer/sandbox.py) | Review agents run in containers without direct network. A proxy outside holds the real token. | Not a test result: all runs of v4 and of the plain agent used it |

## How the reviewer works

<p align="center">
<img src="docs/img/reviewer-flow.svg" width="900" alt="Code collects facts about the PR. In a sandbox, agents write bug ideas and one test per idea. A harness keeps an idea only if its test fails on the PR and passes on the base. A person reads the draft. Nothing is posted to GitHub.">
</p>

The draft keeps measured facts (CI and test results) apart from model claims. A test-backed alert shows a behaviour
change. It does not prove that the change is a bug. Nothing is posted to GitHub. Reviewer v4 uses Claude Opus 5.5 for
the idea agents and Claude Sonnet 5.5 for most test-writing agents, all at high effort.

The same flow as an n8n workflow (screenshot of the local n8n editor):

![A successful run of the multi-agent review workflow in n8n: PR in, fetch, CI plan, CI jobs, review, draft comment, result](docs/img/n8n-agent-pr-check-mas.png)

## How the test bench works

The test bench makes the bug labels first, then scores a reviewer run with the judge.

<p align="center">
<img src="docs/img/test-bench.svg" width="900" alt="Attribution traces a later fix to the PR that caused the bug, or abstains. Model reviewers check each label, with planted wrong labels between them. Wrong labels leave the set. The set is frozen by hash. The reviewer runs on each PR, and a frozen judge decides if an alert names the bug. A null control with an unrelated bug must get &quot;no&quot;. A human check of the hits is still open.">
</p>

Most fixes do not lead to a usable label. For set 4, 194 fixes gave 34 bug PRs:

<p align="center">
<img src="docs/img/set4-funnel.svg" width="900" alt="How set 4 was made: 194 fixes, 76 with a cause PR, 51 labels in the label check, 34 bug PRs kept. The label reviewers rejected 8 of 10 planted wrong labels.">
</p>

### Controls and their limits

- Frozen first: set, code, judge and plan get a sha256 hash before each scored run. Each new version gets a new set.
  The hashes show that the files did not change after that. The dates are our own record, and the audit repo with the
  plans is not public yet. Public copies of the records and a check script: [docs/freeze](docs/freeze/README.md).
- Judge control: the judge also gets alerts paired with an unrelated bug, and must say "no". This catches a lenient
  judge. It does not catch a judge that misses a real hit, and no human has checked the judge yet.
- Label check: model reviewers check each bug label, with planted wrong labels between them. They removed 17 of 51
  labels on set 4, and caught 8 of 10 planted wrong labels. So some wrong labels can remain.
- Against overfit: prompt rules must be general bug classes. A test rejects PR numbers and file names in prompts (it
  runs only in the full stack). This catches copied cases, not every overfit.
- Failures stay visible: [NEGATIVE-RESULTS.md](method/NEGATIVE-RESULTS.md) and [ATTEMPTS.md](method/ATTEMPTS.md).

## Results

The PRs of sets 1, 2 and 4 were merged after the model's training cutoff, and no set was used to design the version that
it scored. Reviewer results of different sets are never added together.

The fair comparison on set 4 uses one judge that saw only the first K alerts of each reviewer
([EXPERIMENTS.md, card 5](docs/EXPERIMENTS.md#5-a-fair-judge-for-the-first-k-alerts)):

| K | Reviewer v4 | One plain agent | Both / only v4 / only plain / neither | p |
|---|---|---|---|---|
| 1 | 5 | 7 | 4 / 1 / 3 / 26 | 0.625 |
| 3 | 10 | 10 | 7 / 3 / 3 / 21 | 1.0 |
| 7 | 13 | 11 | 10 / 3 / 1 / 20 | 0.625 |

The main measure that we fixed before the set-4 run was different: v4 in all its alerts against the plain agent in its
first 7. It favours v4, which writes about 4 times more alerts. We keep it as fixed, next to the fair table:

<p align="center">
<img src="docs/img/hit-rates.svg" width="900" alt="Share of bug PRs where the reviewer named the later-fixed bug in all its alerts, with 95 % intervals. Reviewer v3 found 65 % on its design PRs but 28 % on unseen set 1. Reviewer v4: 38 % on set 2 and 41 % on set 4. One plain agent: 32 % on set 4 in its first 7 alerts. All intervals overlap. Sets are never added together.">
</p>

| Result | Number | 95 % interval |
|---|---|---|
| Reviewer v4, set 4, all alerts (the fixed main measure) | 14 of 34 (41 %) | 25-59 % |
| One plain agent, set 4, first 7 alerts (the fixed main measure) | 11 of 34 (32 %) | 17-51 % |
| Set 4, same PRs, fixed main measure: both / only v4 / only plain agent / neither | 10 / 4 / 1 / 19 (p = 0.375) | |
| Reviewer v4, set 2, all alerts | 9 of 24 (38 %) | 19-59 % |
| Reviewer v3, set 1, all alerts | 11 of 39 (28 %) | 15-45 % |
| Judge control on set 4 (alerts with an unrelated bug): "yes" | 0 of 34 (v4), 0 of 28 (plain agent) | |
| Bug attribution on set 4, before the label check | 32 of 49 answers right (65 %). The label check then removed 17 of 51 labels | 50-78 % |
| Bug attribution, older fixes where the developer named the cause (older than the cutoff, and the model recalled about 2 % from memory) | 23 of 24 answers right, no answer on 9 of 33 | 79-100 % |

- Rows: [method/data/set4-rows.csv](method/data/set4-rows.csv) has one row for each PR, and
  `python3 method/recompute_set4.py` recomputes the set-4 rows of this table. One hit, step by step:
  [WORKED-EXAMPLE.md](method/WORKED-EXAMPLE.md).
- Power: if two designs disagree on 6 of 34 PRs, as v4 and the plain agent did at K=3, a true gap of 10 points shows
  in 13 % of tests and a gap of 15 points in 37 % (`recompute_experiments.py` computes this).
- An audit fault worked against the plain agent. It read a `-p` option of the TypeScript compiler as a forbidden
  download option and voided both plain-agent runs on 2 PRs. Without the fault, the fixed main measure could be 14
  against 12 (p = 0.63). The set stays as scored. Details: [NEGATIVE-RESULTS.md, section 6c](method/NEGATIVE-RESULTS.md).
- Cost on set 4, per PR, at API list price: v4 $7.60, plain agent $1.21. Alerts per PR: v4 6.4, plain agent 1.7. All
  runs used a Claude subscription, so these are list-price values of the tokens, not money paid.
- Set 3 has only 8 PRs and a label check that was not valid, so it is only in the [full results](method/RESULTS.md).

## What limits the reviewer

This is a hypothesis from one model agent, not a measured result. It sorted the 37 bugs that v4 missed on sets 2 and 4
by the fact that a reviewer needed to see them.

<p align="center">
<img src="docs/img/missing-facts.svg" width="900" alt="Sets 2 and 4, 58 bug PRs. On 37 PRs, none of the first 7 alerts of reviewer v4 named the bug. One model agent sorted each miss by the fact a reviewer needed. 18 need intent: a design, wording or product decision that is not written down in public. 3 needed a fact that became public only after the merge. 7 need no outside fact, only reasoning about code, load or deployment. 5 need a public outside fact that is hard to find, and 4 a public fact that a term in the PR leads to.">
</p>

About half of the misses (18 of 37) need intent that is not written down in public, such as a design choice or a billing
rule. Public outside facts could help on at most 9. Wrong labels and the shared model are other explanations that this
sort cannot rule out. The method, the sources we checked and the limits:
[WHAT-LIMITS-THE-REVIEWER.md](method/WHAT-LIMITS-THE-REVIEWER.md). All 37 PRs, one line each: [MISSED-BUGS.md](method/MISSED-BUGS.md).

## Risk check

The risk check workflow reads a PR and writes a note for the reviewer. It never approves a PR.

<p align="center">
<img src="docs/img/risk-flow.svg" width="900" alt="The workflow reads the PR with GET requests only. Fixed code rules decide if a person must look. One model question says what can go wrong. The note goes to the reviewer. The workflow never approves a PR.">
</p>

A first version also gave a risk tier: how many people must approve a PR. It failed its test against PR size:

<p align="center">
<img src="docs/img/risk-tier-vs-size.svg" width="900" alt="Risk tier test on 73 bug PRs and 120 random PRs. The model tier put 8 % of bug PRs in low and 1 % in high. PR size put 0 % of bug PRs in low and 14 % in high. Both pass rules failed, so the workflow gives a hint only.">
</p>

Details: [RESULTS.md, section 11](method/RESULTS.md#11-risk-step-does-a-model-tier-find-risky-prs).

## What did not work

Each reviewer version had a pass rule that we wrote down before the check. Most of them failed, and all of them stay
visible. The experiments since December are in [EXPERIMENTS.md](docs/EXPERIMENTS.md).

<p align="center">
<img src="docs/img/version-timeline.svg" width="900" alt="Reviewer versions only, each with a pass rule written before the check. v1 to v2 failed its rule, v3 failed on unseen PRs, v4 was kept but its gain over v3 was within noise. The plain-agent test showed no difference. v5, v6, v7 and v8 failed their rules. Show rule C2 failed its rule. Show rule C1 passed on seen PRs and waits for an unseen set.">
</p>

Where v4 had the right idea and still missed, the loss was in a code step after the idea (a test gate, a test that
cannot show the bug, the show rules), not in a model verdict. Each attempt with its idea, result and cost:
[ATTEMPTS.md](method/ATTEMPTS.md).

## Limits

- Small sets. One run per design on set 4, except where a card says 2. Runs of the same design differ by about 2 bugs.
- Model judges and model labels only: no human checked the hits or the labels yet. The judge is a Claude 5.5 model, like
  the reviewers, so it may favour their wording.
- False alerts of the current reviewer on PRs without a known bug: the run is done, the human rating is open.
- Offline replay of merged PRs. The PR authors never saw an alert. The sets hold only bugs that got through human review
  and cubic, so they do not measure cubic.
- The reviewer workflow has three paid live runs ([table](n8n-workflows/AGENT-PR-CHECK-MAS.md#result-so-far)), $3.91 to
  $5.69 and 10 to 16 minutes each. Nobody checked the alerts.
- The CI containers are not the agent sandbox: they run PR code as root, with network and a shared cache. Do not use
  them for PRs that you do not trust.

## Next

1. A human check of a sample of the bug labels and of the judge (at least 40 items), and the human rating of the alerts
   on PRs without a known bug.
2. A judge from another vendor, and the same judge twice on the same alerts, to measure judge noise.
3. A reviewer on a second model family, to separate the model from the design.
4. Repeat runs of each design, so that run-to-run noise is measured, not guessed.
5. Ticket context. Many misses may need product intent, and the ticket often states it. The live workflow can add the
   linked ticket to the reviewer's input ([how](n8n-workflows/AGENT-PR-CHECK-MAS.md#optional-ticket-context-v4-only)).
   About 87 % of n8n PRs link a private Linear ticket, and we have no access. A ticket that a model writes from the PR
   did not help v4 ([EXPERIMENTS.md, card 7](docs/EXPERIMENTS.md#7-a-written-ticket-for-v4)).
6. For a fair comparison with published benchmarks: hit rates at 5 and 10 alerts, and one public task set through our
   reviewer ([RESEARCH.md](docs/RESEARCH.md#what-we-would-need-for-a-fair-comparison)).

## Folders

| Folder | Content |
|---|---|
| [`n8n-workflows/`](n8n-workflows/) | the workflows: [multi-agent review](n8n-workflows/AGENT-PR-CHECK-MAS.md), [CI and one-call review](n8n-workflows/AGENT-PR-CHECK.md), [risk check](n8n-workflows/AGENT-PR-RISK.md), [bug attribution](n8n-workflows/BUG-ATTRIBUTION.md) |
| [`reviewer/`](reviewer/README.md) | the reviewer, its sandbox, runners and judges |
| [`attribution/`](attribution/README.md) | bug attribution: from a fix back to the PR that caused the bug |
| [`process-model/`](process-model/VALIDATION.md) | a local model of n8n's PR CI: which jobs run, and a container executor |
| [`method/`](method/RESULTS.md) | all results, negative results, design records, and the rows of each experiment |
| [`tools/`](tools/README.md) | the quick checks, the chart and the release notes, used by CI |
| [`candidates/`](candidates/README.md) | one card for each review strategy on the leaderboard |
| [`cloud/`](cloud/README.md) | the stored tests as Kubernetes jobs, local (kind) or on GKE with Terraform and BigQuery |
| [`docs/`](docs/RUN.md) | how to run the tests and the full stack, the experiments, the research comparison, the start page |

Plans, hash files and panel reviews of each run are in a separate audit repo. It is not public yet.

## How it was made

AI agents (Claude, in Claude Code) wrote most of the code, the plans, the run scripts and these texts. They also ran the
experiments and opened the cited sources. Other AI agents reviewed the plans and this repository. These are AI reviews,
not peer review. The PI chose the questions, set the budgets, made the decisions and is accountable for the content.

---

Independent project, December 2026, with public data only. n8n did not make it and does not endorse it.
What is new in each version: [CHANGES.md](CHANGES.md). [MIT licence](LICENSE).
