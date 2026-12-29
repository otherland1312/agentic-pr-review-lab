# Review agent lab

**A test bench for AI code reviewers on real bugs that got through code review.**

[![Tests](../../actions/workflows/tests.yml/badge.svg)](../../actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/otherland1312/agentic-pr-review-lab)](../../releases)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

AI code reviewers are easy to build and hard to judge, because a demo shows the bugs that a reviewer finds, not the ones
that it misses. This lab takes merged PRs of a real project, [n8n-io/n8n](https://github.com/n8n-io/n8n), that caused a
bug that a later PR fixed, and asks each reviewer design whether it names that bug at merge time. Sets, plans and the
model judge are frozen by hash before each scored run, and every experiment is published, the failed ones too.

<p align="center">
<img src="docs/img/designs.svg" width="900" alt="Bugs found of 34 at the first 3 and the first 7 alerts, and the cost per PR, for eight reviewer designs. All designs land between 8 and 13 bugs. Reviewer v4 finds 10 at 3 alerts and 13 at 7 alerts for 7.60 dollars per PR. One plain agent finds 10 and 11 for 1.21 dollars.">
</p>

**What we found so far** (34 PRs, model-judged, no human check yet):

- **Every design lands at 8 to 13 of the 34 bugs.** A multi-agent reviewer, one plain agent, other prompts, a written
  ticket, a ranker and votes of several runs do not move this much. With a reader who reads 3 alerts, the multi-agent
  reviewer and one plain agent find the same number (10), and the plain agent costs about one sixth as much.
- **15 of the 34 bugs were never found,** in any run of any design. An earlier sort of the misses says that most need
  facts that are not in the PR, such as product intent. So the limit looks like missing information, not the
  architecture of the reviewer. This is a pattern on data that we had seen. The next unseen set can test it.
- **Our rates are lower than in the closest published benchmark** (about 30 % of the bugs in the first 3 alerts, against 55 % for the best agent there). Possible
  reasons and a fair comparison: [docs/RESEARCH.md](docs/RESEARCH.md).
- **Eight experiments, each with its rule, result, cost and verdict:** [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md).
  One command recomputes their numbers from one row per PR.

[Try it](#try-it) · [Experiments](docs/EXPERIMENTS.md) · [Research](docs/RESEARCH.md) · [Reviewer](#how-the-reviewer-works) · [Test bench](#how-the-test-bench-works) · [Results](#results) · [Limits](#limits) · [Folders](#find-your-way)

## Try it

You need Python 3.10 or newer, and no packages. Nothing here calls a model or costs money.

```bash
git clone https://github.com/otherland1312/agentic-pr-review-lab.git
cd agentic-pr-review-lab
python3 method/recompute_set4.py         # the main result, from one row per PR
python3 method/recompute_experiments.py  # the numbers of all experiments
python3 docs/freeze/verify.py            # the published files still have their frozen hashes
python3 run_tests.py                     # the tests that need only this repo
```

The live workflows need n8n, Docker and a Claude login, and the reviewer needs data that is not in this repo:
[docs/RUN.md](docs/RUN.md).

## What is in the lab

<p align="center">
<img src="docs/img/system-overview.svg" width="900" alt="Live path: an n8n workflow takes one PR, runs the CI jobs, and calls reviewer v4, whose agents run in a sandbox. The draft goes to a local file that a person reads. Test bench: later bug fixes are traced to the PR that caused them, labels are checked, the set is frozen, the same reviewer is replayed, and a frozen judge scores each PR.">
</p>

Colours in the diagrams: blue = AI agent, amber = human, green = automatic step or passed check, plain box = code and data.

| Built | What it does | What the test showed |
|---|---|---|
| **[Test bench](method/RESULTS.md)** | Traces each later bug fix to the PR that caused it. Freezes set, code and judge by hash before a run. | Reviewer v3 fell from 65 % on design PRs to 28 % on unseen PRs. Without fresh sets, we would believe the 65 % |
| **[PR reviewer](n8n-workflows/AGENT-PR-CHECK-MAS.md)** | Agents write bug ideas, then a test for each idea. The test must fail on the PR and pass on the base (the code before the PR). | Named the bug in **14 of 34** unseen PRs. One plain agent: 11 of 34. No difference shown |
| **[Risk check](n8n-workflows/AGENT-PR-RISK.md)** | Reads a PR and tells the reviewer which rules apply, what can go wrong and where to look first. | A first version with risk tiers failed its one test. PR size did better (the test setup favours size). So it gives facts and a hint, no tier |
| **[Agent sandbox](reviewer/sandbox.py)** | Review agents run in containers without direct network. A proxy outside holds the real token. | Used for all runs of the current reviewer |

## How the reviewer works

<p align="center">
<img src="docs/img/reviewer-flow.svg" width="900" alt="Code collects facts about the PR. In a sandbox, agents write bug ideas and one test per idea. A harness keeps an idea only if its test fails on the PR and passes on the base. A person reads the draft. Nothing is posted to GitHub.">
</p>

The draft keeps measured facts (CI and test results) apart from model claims. A test-backed alert shows a behaviour change. It
does not prove that the change is a bug. Nothing is posted to GitHub.

The same flow as an n8n workflow (screenshot of the local n8n editor):

![A successful run of the multi-agent review workflow in n8n: PR in, fetch, CI plan, CI jobs, review, draft comment, result](docs/img/n8n-agent-pr-check-mas.png)

## How the test bench works

A **hit** = a frozen model judge says that an alert names the bug that a later fix repaired. The test bench makes the bug
labels first, then scores a reviewer run with the judge.

<p align="center">
<img src="docs/img/test-bench.svg" width="900" alt="Attribution traces a later fix to the PR that caused the bug, or abstains. Model reviewers check each label, with planted wrong labels between them. Wrong labels leave the set. The set is frozen by hash. The reviewer runs on each PR, and a frozen judge decides if an alert names the bug. A null control with an unrelated bug must get &quot;no&quot;. A human check of the hits is still open.">
</p>

Most fixes do not lead to a usable label. For set 4, 194 fixes gave 34 bug PRs:

<p align="center">
<img src="docs/img/set4-funnel.svg" width="900" alt="How set 4 was made: 194 fixes, 76 with a cause PR, 51 labels in the label check, 34 bug PRs kept. The label reviewers rejected 8 of 10 planted wrong labels.">
</p>

### How the test stays honest

- **Frozen first:** set, code, judge and plan get a sha256 hash before each scored run. Each new version gets a new
  set. The hashes prove that files did not change. The freeze dates are our own record. Public copies of the records and a check script: [docs/freeze](docs/freeze/README.md).
- **Judge control:** the judge also gets alerts paired with an unrelated bug. It must say "no".
- **Label check:** model reviewers check each bug label, with planted wrong labels between them. They removed 17 of 51 on set 4.
- **Against overfit:** prompt rules must be general bug classes. A test rejects PR numbers and file names in prompts (it runs only
  in the full stack). This catches copied cases, not every overfit.
- **Failures stay visible:** reviewer v3 found 65 % on PRs that we used for design, and 28 % on unseen PRs. This and other failures are in
  [NEGATIVE-RESULTS.md](method/NEGATIVE-RESULTS.md).

## Results

The PRs of sets 1, 2 and 4 were merged after the model's training cutoff, and no set was used to design the version that
it scored. Reviewer results of different sets are never added together.

<p align="center">
<img src="docs/img/hit-rates.svg" width="900" alt="Share of bug PRs where the reviewer named the later-fixed bug, with 95 % intervals. Reviewer v3 found 65 % on its design PRs but 28 % on unseen set 1. Reviewer v4: 38 % on set 2 and 41 % on set 4. One plain agent: 32 % on set 4. All intervals overlap. Sets are never added together.">
</p>

On set 4, both arms ran on the same 34 PRs. Most PRs were found by both or by neither:

<p align="center">
<img src="docs/img/set4-paired.svg" width="900" alt="Set 4, the same 34 bug PRs for both arms. Both named the bug on 10 PRs, only reviewer v4 on 4, only the plain agent on 1, neither on 19. Paired exact test p = 0.375: no difference shown, which does not mean equal.">
</p>

Where the gap comes from: the extra agents of v4 find more right ideas, but v4's own later steps lose about half of that gain. The next version must keep these ideas without winning only by more alerts.

<p align="center">
<img src="docs/img/ideas-vs-hits.svg" width="900" alt="Set 4, 34 bug PRs. Reviewer v4 had the right idea on 18 PRs and a hit on 14: its later steps lost 4. The plain agent had the right idea on 12 PRs and a hit on 11. v4 had 6 more right ideas but ended with only 3 more hits.">
</p>

The multi-agent reviewer costs more and writes more alerts:

<p align="center">
<img src="docs/img/cost-and-alerts.svg" width="900" alt="Set 4, per PR: reviewer v4 cost $7.60 and the plain agent $1.21 at API list price, about 6 times more. Reviewer v4 wrote 6.4 alerts per PR on average and the plain agent 1.7, about 4 times more.">
</p>

All numbers in one table:

| Result | Number | 95 % interval |
|---|---|---|
| **Reviewer v4 (current), set 4** | **14 of 34 (41 %)** | 25-59 % |
| **One plain agent, set 4** | **11 of 34 (32 %)** | 17-51 % |
| Set 4, same PRs: both / only v4 / only plain agent / neither | 10 / 4 / 1 / 19 (p = 0.375) | |
| Reviewer v4, set 2 | 9 of 24 (38 %) | 19-59 % |
| Reviewer v3, set 1 | 11 of 39 (28 %) | 15-45 % |
| Judge control on set 4 (alerts with an unrelated bug): "yes" | 0 of 34 (v4), 0 of 28 (plain agent) | |
| Bug attribution on set 4, before the label check (the labels of the main result) | 32 of 49 answers right (65 %). The label check then removed 17 of 51 labels | 50-78 % |
| Bug attribution, older fixes where the developer named the cause (older than the cutoff, and the model recalled about 2 % from memory) | 23 of 24 answers right, no answer on 9 of 33 | 79-100 % |

- **Set 4 per PR:** [method/data/set4-rows.csv](method/data/set4-rows.csv) has one row for each PR.
  `python3 method/recompute_set4.py` recomputes the set 4 rows of this table from it ($0). One hit, step by step:
  [WORKED-EXAMPLE.md](method/WORKED-EXAMPLE.md).
- **Hits count all alerts** (about 6 per PR on set 4). A developer sees at most 3. On set 2, some hits were not among these 3.
- **At the first 3 alerts the two arms are equal.** A judge that saw only the first 1, 3 or 7 alerts gave v4 5, 10 and 13
  hits and the plain agent 7, 10 and 11 ([EXPERIMENTS.md, card 5](docs/EXPERIMENTS.md#5-a-fair-judge-for-the-first-k-alerts)).
- **No difference shown is not "equal".** A true gap of 20 points would show only about half of the time.
- **v4 wrote about 4 times more alerts** than the plain agent. This can favour v4.
- **A fault of our sandbox audit worked against the plain agent.** The audit read a `-p` option of the TypeScript
  compiler as a forbidden download option. It voided both plain-agent runs on 2 PRs. On one of them (41648), the plain
  agent had the right idea at alert 2, and v4 had a hit. Without the fault, the result could be 14 against 12 (p = 0.63).
  The set stays as scored. Details: [NEGATIVE-RESULTS.md, section 6c](method/NEGATIVE-RESULTS.md).
- **The label check is not perfect.** It removed 8 of 10 planted wrong labels, so some wrong labels can remain in set 4.
- **Set 3** has only 8 PRs and a label check that was not valid, so it is only in the [full results](method/RESULTS.md).
- **Cost on set 4, per PR, at API list price:** v4 $7.60, plain agent $1.21. All runs used a Claude subscription, so
  these are list-price values of the tokens, not money paid.

## What limits the reviewer

This is a hypothesis from one model agent, not a measured result. It sorted the 37 bugs that v4 missed on sets 2 and 4
by the fact that a reviewer needed to see them.

<p align="center">
<img src="docs/img/missing-facts.svg" width="900" alt="Sets 2 and 4, 58 bug PRs. On 37 PRs, none of the first 7 alerts of reviewer v4 named the bug. One model agent sorted each miss by the fact a reviewer needed. 18 need intent: a design, wording or product decision that is not written down in public. 3 needed a fact that became public only after the merge. 7 need no outside fact, only reasoning about code, load or deployment. 5 need a public outside fact that is hard to find, and 4 a public fact that a term in the PR leads to.">
</p>

About half of the misses (18 of 37) need intent that is not written down in public, such as a design choice or a billing
rule. Public outside facts could help on at most 9. If this holds, the next gain needs the tickets and design decisions
that a team writes before the code. For n8n they are private.

The method, the sources we checked and the limits: [WHAT-LIMITS-THE-REVIEWER.md](method/WHAT-LIMITS-THE-REVIEWER.md).
All 37 PRs, one line each: [MISSED-BUGS.md](method/MISSED-BUGS.md).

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

Each attempt had a pass rule that we wrote down before the check. Most of them failed, and all of them stay visible.

<p align="center">
<img src="docs/img/version-timeline.svg" width="900" alt="Each attempt had a pass rule written before the check. v1 to v2 showed no gain, v3 dropped on unseen PRs, v4 was kept but its gain over v3 was within noise. v4 showed no gain over one plain agent. v5 failed, v6, v7 and v8 were NO-GO. Show rule C2 was NO-GO. Show rule C1 passed on seen PRs and waits for an unseen set.">
</p>

**What we learned:** many misses need knowledge that the diff and the code do not show, such as product intent, conventions and outside systems ([details](#what-limits-the-reviewer)). More effort, more agents and more runs did not find them. Where v4 had the right idea and still missed, the loss was in a code step after the idea (a test gate, a test that cannot show the bug, the show rules), not in a model verdict.

Each attempt with its idea, result and cost: [ATTEMPTS.md](method/ATTEMPTS.md). Details and records:
[NEGATIVE-RESULTS.md](method/NEGATIVE-RESULTS.md).

## Limits

- Small sets and one run per PR. Model judges and model labels only: **no human checked the hits yet**.
- False alerts of the current reviewer on PRs without a known bug: the run is done, the human rating is open.
- Offline replay of merged PRs. The PR authors never saw an alert. The sets hold only bugs that got through human review and cubic
  (the AI reviewer that n8n uses), so they do not measure cubic.
- The reviewer workflow has three paid live runs ([table](n8n-workflows/AGENT-PR-CHECK-MAS.md#result-so-far)), $3.91 to $5.69 and 10 to 16
  minutes each. Nobody checked the alerts.
- The CI containers are not the agent sandbox: they run PR code as root, with network and a shared cache. Do not use them for PRs
  that you do not trust.
- The evaluation data is not in this repo, so you can read the runs but not repeat them.

## Next

1. Human rating of the hits and of the alerts on PRs without a known bug.
2. With a team: a pilot on open PRs. First measure: the share of comments that developers act on.
3. Ticket context. Many misses may need product intent ([why](#what-limits-the-reviewer)), and the ticket often states it. The live workflow can now add the
   linked ticket to the reviewer's input ([how](n8n-workflows/AGENT-PR-CHECK-MAS.md#optional-ticket-context-v4-only)).
   We could not measure it: about 87 % of n8n PRs link a private Linear ticket, and we have no access. Only about 4 % close a
   public GitHub issue. One live run (PR #46667) checked that the input works. A ticket that a model writes from the PR
   is no substitute: it did not help v4 ([EXPERIMENTS.md, card 7](docs/EXPERIMENTS.md#7-a-written-ticket-for-v4)). With
   access to the real tickets, this is the first experiment we would run.
4. For a fair comparison with published benchmarks: a human check of the judge, a check of a sample of the bug labels,
   and hit rates at 5 and 10 alerts ([RESEARCH.md](docs/RESEARCH.md#what-we-would-need-for-a-fair-comparison)).

## Find your way

| Folder | Content |
|---|---|
| [`n8n-workflows/`](n8n-workflows/) | the workflows: [multi-agent review](n8n-workflows/AGENT-PR-CHECK-MAS.md), [CI and one-call review](n8n-workflows/AGENT-PR-CHECK.md), [risk check](n8n-workflows/AGENT-PR-RISK.md), [bug attribution](n8n-workflows/BUG-ATTRIBUTION.md) |
| [`reviewer/`](reviewer/README.md) | the reviewer, its sandbox, runners and judges |
| `attribution/` | bug attribution: from a fix back to the PR that caused the bug |
| `process-model/` | a local model of n8n's PR CI: which jobs run, and a container executor |
| [`method/`](method/RESULTS.md) | all results, negative results, design records |
| [`tools/`](tools/) | the quick checks and the release notes, used by CI |
| [`docs/RUN.md`](docs/RUN.md) | how to run the tests ($0) and the full stack |

Plans, hash files and panel reviews of each run are in a separate audit repo. It is not public yet.

## Related research

The closest benchmark, other studies and what each one means for this lab: [docs/RESEARCH.md](docs/RESEARCH.md).

## How it was made

AI agents (Claude, in Claude Code) wrote most of the code, the plans, the run scripts and these texts. They also ran the
experiments. Other AI agents reviewed the plans of the experiments. These are AI reviews, not peer review. One person chose
the questions, set the budgets, made the decisions and is accountable for the content.

---

Independent project, December 2026, with public data only. n8n did not make it and does not endorse it.
What is new in each version: [CHANGES.md](CHANGES.md). [MIT licence](LICENSE).
