# Agentic PR review lab

**Agents that check n8n pull requests, and a test bench that shows if they really help.**

**Result so far:** 34 unseen PRs, each with a bug that got through code review and was fixed later. Our multi-agent
reviewer named the bug at the merge commit on 14 (41 %), one plain agent on 11 (32 %). The test is too small to show a
difference in either direction (p = 0.375). The plain agent costs about one sixth as much. A model judged the hits; no
human has checked them yet.

[n8n-io/n8n](https://github.com/n8n-io/n8n) is the test subject: a real monorepo with many merged PRs each day. This lab
has n8n workflows around its PRs, a sandbox for the agents, and a benchmark made from bugs that got through review.

## The lab at a glance

<p align="center">
<img src="docs/img/system-overview.svg" width="900" alt="Live path: an n8n workflow takes one PR, runs the CI jobs, and calls reviewer v4, whose agents run in a sandbox. The draft goes to a local file that a person reads. Test bench: later bug fixes are traced to the PR that caused them, labels are checked, the set is frozen, the same reviewer is replayed, and a frozen judge scores each PR.">
</p>

Colours in the diagrams: blue = AI agent, amber = human, green = automatic step or passed check, plain box = code and data.

| Built | What it does | What the test showed |
|---|---|---|
| **[Test bench](method/RESULTS.md)** | Traces each later bug fix to the PR that caused it. Freezes set, code and judge by hash before a run. | Reviewer v3 fell from 65 % on design PRs to 28 % on unseen PRs. Without fresh sets, we would believe the 65 % |
| **[PR reviewer](n8n-workflows/AGENT-PR-CHECK-MAS.md)** | Agents write bug ideas, then a test for each idea. The test must fail on the PR and pass on the base (the code before the PR). | Named the bug in **14 of 34** unseen PRs. One plain agent: 11 of 34. No difference shown |
| **[Risk check](n8n-workflows/AGENT-PR-RISK.md)** | Reads a PR and tells the reviewer which rules apply, what can go wrong and where to look first. | A first version with risk tiers failed its one test; PR size did better (the test setup favours size). So it gives facts and a hint, no tier |
| **[Agent sandbox](reviewer/sandbox.py)** | Review agents run in containers without direct network. A proxy outside holds the real token. | Used for all runs of the current reviewer |

**Main lesson:** a clean test is worth more than more agents. The multi-agent reviewer costs about 6 times more than one
plain agent, and we could not show that it finds more bugs.

## How the reviewer works

<p align="center">
<img src="docs/img/reviewer-flow.svg" width="900" alt="Code collects facts about the PR. In a sandbox, agents write bug ideas and one test per idea. A harness keeps an idea only if its test fails on the PR and passes on the base. A person reads the draft; nothing is posted to GitHub.">
</p>

The draft keeps measured facts (CI and test results) apart from model claims. A test-backed alert shows a behaviour change. It
does not prove that the change is a bug. Nothing is posted to GitHub.

The same flow as an n8n workflow (screenshot of the local n8n editor):

![A successful run of the multi-agent review workflow in n8n: PR in, fetch, CI plan, CI jobs, review, draft comment, result](docs/img/n8n-agent-pr-check-mas.png)

## How the test bench works

A **hit** = a frozen model judge says that an alert names the bug that a later fix repaired. The test bench makes the bug
labels first, then scores a reviewer run with the judge.

<p align="center">
<img src="docs/img/test-bench.svg" width="900" alt="Attribution traces a later fix to the PR that caused the bug, or abstains. Model reviewers check each label, with planted wrong labels between them; wrong labels leave the set. The set is frozen by hash. The reviewer runs on each PR, and a frozen judge decides if an alert names the bug. A null control with an unrelated bug must get &quot;no&quot;. A human check of the hits is still open.">
</p>

Most fixes do not lead to a usable label. For set 4, 194 fixes gave 34 bug PRs:

<p align="center">
<img src="docs/img/set4-funnel.svg" width="900" alt="How set 4 was made: 194 fixes, 76 with a cause PR, 51 labels in the label check, 34 bug PRs kept. The label reviewers rejected 8 of 10 planted wrong labels.">
</p>

### How the test stays honest

- **Frozen first:** set, code, judge and plan get a sha256 hash before each scored run. Each new version gets a new
  set. The hashes prove that files did not change; the freeze dates are our own record. Public copies of the records and a check script: [docs/freeze](docs/freeze/README.md).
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
| Bug attribution on set 4, before the label check (the labels of the main result) | 32 of 49 answers right (65 %); the label check then removed 17 of 51 labels | 50-78 % |
| Bug attribution, older fixes where the developer named the cause (older than the cutoff; the model recalled about 2 % from memory) | 23 of 24 answers right; no answer on 9 of 33 | 79-100 % |

- **Set 4 per PR:** [method/data/set4-rows.csv](method/data/set4-rows.csv) has one row for each PR.
  `python3 method/recompute_set4.py` recomputes the set 4 rows of this table from it ($0). One hit, step by step:
  [WORKED-EXAMPLE.md](method/WORKED-EXAMPLE.md).
- **Hits count all alerts** (about 6 per PR on set 4). A developer sees at most 3. On set 2, some hits were not among these 3.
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

This section is a hypothesis from one model agent, not a measured result.

<p align="center">
<img src="docs/img/missing-facts.svg" width="900" alt="Sets 2 and 4, 58 bug PRs. On 37 PRs, none of the first 7 alerts of reviewer v4 named the bug. One model agent sorted each miss by the fact a reviewer needed. 18 need intent: a design, wording or product decision that is not written down in public. 3 needed a fact that became public only after the merge. 7 need no outside fact, only reasoning about code, load or deployment. 5 need a public outside fact that is hard to find, and 4 a public fact that a term in the PR leads to.">
</p>

For each missed PR, the agent read the later fix and asked: which fact did a reviewer need to see the bug, and was that
fact public before the PR merged? Examples of intent that is not written down in public:

- The project dropdown must follow the agent that the user picked (a design choice).
- The usage limit must follow the billing rule (a product decision).

Public outside facts (docs of APIs, libraries and services) could help on at most 9 of the 37. We checked other public
sources, and none of them holds the missing intent:

| Source | What we found |
|---|---|
| Human review comments made before the merge | On 40 of 58 PRs. They give a useful hint on 1 of the 37 misses, and it is weak |
| Public GitHub issues that the PR closes | Only about 4 % of n8n PRs close one |
| Docs and rules that the repo writes down | Reviewer v8 used them: 0 of 8 |
| An idea round: 16 agents, papers, forums, 5 new pipelines, other models and effort | No idea reached our bar for a strong idea (3 more hit PRs). Even a perfect choice from v4's own ideas reaches about 30 of 58, against 21 today |

If the hypothesis holds, the next gain needs the intent that the team writes down before the code: Linear tickets,
internal discussion and design decisions. About 87 % of n8n PRs link a Linear ticket, and these are private. The live
workflow can already add a linked ticket to the reviewer's input
([how](n8n-workflows/AGENT-PR-CHECK-MAS.md#optional-ticket-context-v4-only)). With access to the tickets, this is the
first experiment we would run.

Limits:
- One model agent made the sort, after the results were known. No second grader and no human checked it.
- On 8 of the 37 PRs, v4 had the right idea and lost it in a later step, so not every miss is a missing fact.
- An earlier analysis of 11 set-2 misses asked another question (where is the information?) and pointed to code in the
  repo ([RESULTS.md section 5](method/RESULTS.md#5-ceiling-analysis-of-set-2-misses-internal-triage-not-a-result)).
- All 58 PRs were used for design. The counts are at the first 7 alerts per PR (21 hit PRs). The results table counts
  all alerts (23).

All 37 PRs, one line each: [MISSED-BUGS.md](method/MISSED-BUGS.md).

## Risk check

The risk check workflow reads a PR and writes a note for the reviewer. It never approves a PR.

<p align="center">
<img src="docs/img/risk-flow.svg" width="900" alt="The workflow reads the PR with GET requests only. Fixed code rules decide if a person must look. One model question says what can go wrong. The note goes to the reviewer; the workflow never approves a PR.">
</p>

A first version also gave a risk tier: how many people must approve a PR. It failed its test against PR size:

<p align="center">
<img src="docs/img/risk-tier-vs-size.svg" width="900" alt="Risk tier test on 73 bug PRs and 120 random PRs. The model tier put 8 % of bug PRs in low and 1 % in high. PR size put 0 % of bug PRs in low and 14 % in high. Both pass rules failed, so the workflow gives a hint only.">
</p>

Details: [RESULTS.md, section 11](method/RESULTS.md#11-risk-step-does-a-model-tier-find-risky-prs).

## What did not work

<p align="center">
<img src="docs/img/version-timeline.svg" width="900" alt="Each attempt had a pass rule written before the check. v1 to v2 showed no gain, v3 dropped on unseen PRs, v4 was kept but its gain over v3 was within noise. v4 showed no gain over one plain agent. v5 failed, v6, v7 and v8 were NO-GO. Show rule C2 was NO-GO; show rule C1 passed on seen PRs and waits for an unseen set.">
</p>

Each attempt had a pass rule that we wrote down before the check. Most checks used PRs that we had already seen. Such a check can stop a change, but it cannot prove one. Details and records: [NEGATIVE-RESULTS.md](method/NEGATIVE-RESULTS.md).

| Date | Attempt | Idea | Result | Cost |
|---|---|---|---|---|
| Oct 2026 | Reviewer v1 → v2 | better prompts for the first multi-agent reviewer | 7 of 23 against 4 of 23; the interval includes 0. The refuter step dropped right ideas: before it, both had the bug on 9 of 23 | $531 (both arms) |
| Oct 2026 | Reviewer v3 | a test per idea, run on the PR and on the base | design PRs 65 %, unseen set 1 only 28 %. Overfit to the design PRs is the likely cause; the sets can also differ in difficulty | |
| Oct 2026 | Reviewer v4 | v3 plus bug-class spread and two new lenses | 38 % on set 2 against 28 % for v3: within noise | |
| Nov 2026 | Reviewer v4 against one plain agent | is the multi-agent pipeline worth it? | 14 against 11 of 34, p = 0.375: no difference shown, at 6 times the cost per PR | $311 (both arms, with judge) |
| Nov 2026 | Reviewer v5 | maximum effort plus caller and callee code | 0 of 4 against 0 of 4: FAIL | $75 |
| Nov 2026 | Reviewer v6 | an explorer agent writes facts from the code around the change | needed fact in 0 of 6 briefs: NO-GO | $6 |
| Nov 2026 | Reviewer v7 | three independent idea runs | 0 of 8 new right ideas: NO-GO | $83 |
| Nov 2026 | Reviewer v8 | a knowledge base of rules that the repo writes down | 0 of 8: NO-GO | $2 |
| Nov 2026 | Keep ideas that a test gate stopped (first try) | an untested alert instead of a drop | gain only in the all-alerts count, rule written after the data: not reported | $0 |
| Dec 2026 | Show rule C2 | a second distinct alert at one code line is not hidden | +2 hits, but the top 3 changed on 3 PRs with a hit: NO-GO by its rule | $4 (with C1) |
| Dec 2026 | Show rule C1 | a test that fails on the PR and passes on the base is kept at a lower rank when a strictness gate fails | 3 new hits on seen PRs, 0 of 20 on the null control: passed, but only on the cases that led to the rule. It waits for an unseen set | (with C2) |
| Nov 2026 | Attribution v4 | a defect gate and a verifier | too few new answers in the pre-check: stopped | |
| Nov 2026 | Two "is it a real defect?" judges | count defects from the code alone | 8 and 14 of 36 known defects, gate 24: both failed | |
| Dec 2026 | Idea round | 16 agents read papers and forums and designed new pipelines: can any change give 3 more hit PRs on sets 2 and 4? | best idea about 0.08 chance by the agents' own estimate: no strong idea ([why](#what-limits-the-reviewer)) | no reviewer runs |
| Dec 2026 | Model risk tier | how many people must approve a PR | worse than PR size on 73 bug PRs: hint only | |

What we learned: many misses need knowledge that the diff and the code do not show, such as product intent, conventions and outside systems ([details](#what-limits-the-reviewer)). More effort, more agents and more runs did not find them. Where v4 had the right idea and still missed, the loss was in a code step after the idea (a test gate, a test that cannot show the bug, the show rules), not in a model verdict.

## Limits

- Small sets and one run per PR. Model judges and model labels only; **no human checked the hits yet**.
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
   public GitHub issue. One live run (PR #46667) checked that the input works. With access to the tickets, this is the
   first experiment we would run.

## Find your way

| Folder | Content |
|---|---|
| [`n8n-workflows/`](n8n-workflows/) | the workflows: [multi-agent review](n8n-workflows/AGENT-PR-CHECK-MAS.md), [CI and one-call review](n8n-workflows/AGENT-PR-CHECK.md), [risk check](n8n-workflows/AGENT-PR-RISK.md), [bug attribution](n8n-workflows/BUG-ATTRIBUTION.md) |
| [`reviewer/`](reviewer/README.md) | the reviewer, its sandbox, runners and judges |
| `attribution/` | bug attribution: from a fix back to the PR that caused the bug |
| `process-model/` | a local model of n8n's PR CI: which jobs run, and a container executor |
| [`method/`](method/RESULTS.md) | all results, negative results, design records |
| [`docs/RUN.md`](docs/RUN.md) | how to run the tests ($0) and the full stack |

Plans, hash files and panel reviews of each run are in a separate audit repo. It is not public yet.

## Related research

A short look at recent papers (December 2026). Most are preprints, so they are not peer reviewed yet. We read the
abstracts and, for the first paper, its result table.

| Paper | What it found | What it means for this lab |
|---|---|---|
| [Benchmarking code review agents on bug detection](https://arxiv.org/abs/2610.13668) (Microsoft, Oct 2026, preprint) | 1,800 review tasks, made with a method close to ours (bug fix, then the PR that caused it). Multi-agent setups added about 2.8 points of recall at 3.68 times the cost. Agents do worse when the bug is not visible in the diff | The same pattern as our set-4 result. Next: tag each bug "visible in the diff: yes or no" |
| [When single agent is enough](https://arxiv.org/abs/2611.23283) (Oct 2026, preprint) | One agent is about as good as multi-agent systems in code review, and sometimes better | Supports a single-agent arm in the next test |
| [Just-in-time catching tests at Meta](https://arxiv.org/abs/2601.22832) (2026) | Tests aimed at the change find 4 times more bug candidates than general tests. Of 41 candidates sent to engineers, 8 were real bugs | Supports our test step. A failing test is a candidate, not proof |
| [Risks of LLM-generated regression tests](https://arxiv.org/abs/2610.11835) (Oct 2026, preprint) | On 145 PRs, 8-17 % of generated tests locked in wrong behaviour; 2.4-4.8 % revealed a fault | Our test shows only that the PR changed behaviour. Next: check if a test asserts correct behaviour |
| [LLM agents find bug-introducing commits](https://arxiv.org/abs/2603.29378) (2026) | On a Linux kernel set, an agent reached F1 0.81 against 0.64 for the best earlier method (F1: 0 to 1, higher is better) | Our attribution is of the same type. About 1 label in 5 can still be wrong, so the label check stays |
| [Diff risk scores at Meta](https://arxiv.org/abs/2410.06351) (2024) | A simple regression model caught 18.7 % of severe incidents when it held back the riskiest 5 % of changes. LLMs did 1.05-1.52 times better | Simple baselines are strong. Our model tier lost against PR size |

---

Independent project, December 2026, with public data only; n8n did not make it and does not endorse it.
[MIT licence](LICENSE).
