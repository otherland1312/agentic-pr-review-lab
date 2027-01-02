# The lab's numbers next to published work

This page puts the lab's numbers next to published benchmarks and studies of AI code review. An AI agent opened each
source on 29 December 2026. It read each number on this page there, in the abstract or in a result table. A second AI
agent opened seven of the sources again and found the same numbers. No human has checked the sources yet. Most sources
are preprints. They are not peer reviewed yet. This page marks vendor numbers as vendor claims.

Short version: the closest benchmark, CRBugBench, uses a similar method and reports higher rates. Its best agent
(claude-opus-5) finds 55.4 % of bugs in its first 3 comments. The lab's reviewers find about 29 %. They use a newer model of
the same family (claude-opus-5-5). So the model version is probably not the main reason. The bug selection, the repos,
the harness and the judges differ. These differences can explain part of the gap. The lab has not measured which part. Two
of its findings match the lab's findings. More agents add little for a much higher cost. Agents do worse when a bug
needs project knowledge that is not in the diff.

## The lab's setup

| | This lab, set 4 |
|---|---|
| Code | one large open-source TypeScript monorepo (n8n) |
| Bugs | 34 bugs that got through review, traced from a later fix PR back to the PR that caused them, then checked by a label step |
| Reviewer input | the PR at its merge commit: diff, repo checkout, a sandbox that can run tests |
| Models | every reviewer arm on Claude 5.5 models: the plain agent claude-opus-5-5 at high effort, v4 claude-opus-5-5 for ideas and claude-sonnet-5-5 for most test steps, high effort |
| Judge | one frozen model judge (claude-opus-5-5, low effort), grade 0 to 2, a hit at grade 2. It sees the alert, the fix and the PR. No human agreement check yet |
| Measure | share of the 34 PRs with a hit in the first K alerts, K = 1, 3, 7 |
| Result | v4: 15 %, 29 %, 38 % (5, 10, 13 of 34). One plain agent: 21 %, 29 %, 32 % (7, 10, 11 of 34) |
| Cost | $7.60 per PR for v4, $1.21 for one plain agent, as the list-price value of the tokens that the Claude client reports. The runs used a subscription. Costs in other studies come from other harnesses and are not directly comparable |

The rows are in [method/data/set4-experiments.csv](../method/data/set4-experiments.csv). How each number was measured:
[EXPERIMENTS.md](EXPERIMENTS.md), card 5.

## Published numbers

| Source | What was measured | Their number | How comparable |
|---|---|---|---|
| CRBugBench, "Fix" track (Yang et al., [arXiv:2610.13668](https://arxiv.org/abs/2610.13668), Oct 2026, preprint) | Bugs found after merge, traced back to the PR that caused them. Share of tasks with the bug in the first k comments. 500 tasks from 98 GitHub repos, 5 languages. Three model judges by majority | claude-opus-5: 36.2 / 55.4 / 64.2 % at k = 1 / 3 / 5, $3.38 per task. claude-opus-4.6: 27.0 / 35.0 / 36.4 %, $1.44 | Close. Same task and measure. Differences: 98 repos, a three-judge vote with a human check (kappa 0.89 on 40 items), k = 5 and 10 instead of 7, and a strict selection: it keeps only fix PRs whose closing issue has a description of at least 80 characters, then the 12 pairs per repo with the largest share of blamed lines, then a model filter that removes vague or mismatched pairs (689 pairs before the final 500 tasks). Set 4 has no such filter, so its bugs are likely less well documented |
| CRBugBench, industry repos (same paper) | The same agents on 800 tasks from proprietary monorepos at one company | Up to 25.5 % lower than on GitHub. Only 22.8 % of the industry bugs are visible in the diff, against 46.1 % on GitHub | Partly. A large monorepo with much project context is more like the n8n setting. This direction can explain part of the gap |
| CR-Bench-verified (Pereira et al., [arXiv:2603.11078](https://arxiv.org/abs/2603.11078), 2026) | Bugs from SWE-Bench (Python), traced back with git blame. 174 checked tasks. Recall and precision over all comments | Best agent: recall 32.76 %, precision 5.10 % | Partly. Same idea, but Python, no top-K cut, and the judge has no human check |
| SWR-Bench (Zeng et al., [arXiv:2509.01494](https://arxiv.org/abs/2509.01494), 2025) | 1,000 Python PRs, issues from review threads and later commits, also clean PRs | Best tool: precision 16.65 %, recall 23.18 %, F1 19.38 %. Several reviews merged by a model: F1 up to 43.67 % higher (relative) | Partly. Mixes bugs with style and refactoring. It also measures false alarms, which the lab does not yet |
| c-CRAB (Zhang et al., [arXiv:2603.23448](https://arxiv.org/abs/2603.23448), 2026) | Human review comments turned into tests. A fixer agent uses only the AI review. Score = hidden tests that pass | All four agents together solve about 40 % | Not directly. It measures "what a human reviewer asked for", not escaped bugs. Its test-based oracle needs no model judge, an idea for the lab |
| Macroscope benchmark ([blog post](https://macroscope.com/blog/code-review-benchmark), Sep 2025), vendor claim | 118 bugs from 45 open-source repos, traced back with git blame, replayed as PRs | Best tool 48.31 % at 2.55 comments per PR. Another tool 45.76 % at 10.84 comments per PR | Partly. Close design and it counts comments per PR. Run by a vendor that ranks itself first, default tool settings, no top-K cut |
| Greptile benchmark ([page](https://www.greptile.com/benchmarks), Dec 2026), vendor claim | 168 PRs that caused critical or severe bugs that were later fixed or reverted. Two blinded model judges | Best tool 83.3 % recall on critical and severe bugs. Claude Code with Opus 5.5: 72.5 % | Partly. Close design, but only severe bugs, no top-K cut, and the vendor ranks itself first |

### Why the lab's rates may be lower

This is not certain. These are the visible differences:

1. Project context. n8n is a large monorepo. An earlier sort of the lab's misses found that most misses need facts outside
   the PR ([WHAT-LIMITS-THE-REVIEWER.md](../method/WHAT-LIMITS-THE-REVIEWER.md)). CRBugBench reports the same effect on
   industry monorepos.
2. Bug selection. The lab's bugs passed human review. CRBugBench's Fix track bugs also passed review. But its pipeline
   applies three filters. A bug needs a written issue of at least 80 characters. The pair must be one of the 12 pairs
   per repo where the fix blames the PR most clearly. A model filter must find the pair clear. Most n8n PRs link a
   private ticket instead of a public issue. So the lab's bugs often have no public description at all.
3. Judge. The lab uses one frozen judge. A hit needs grade 2 ("names the bug"). Their three-judge vote may count a
   partly matching comment more often. The lab's judge has no human agreement check yet.
4. Model and harness. The lab's reviewers ran on claude-opus-5-5 (and claude-sonnet-5-5 for test steps in v4). They ran
   through Claude Code, not through the harness of the paper. That model is newer than CRBugBench's best row. A vendor
   benchmark reports 72.5 % for Claude Code with the same model (on severe bugs only, a vendor claim). The harness, the
   effort level and the bug selection can explain part of the gap. CRBugBench reports that more reasoning effort raised
   one model from 36 % to 57 % at 23 times the cost. The lab's runs used high effort.
5. Size. With 34 PRs, 10 hits (29 %) have a 95 % interval of about 15 % to 47 % (Clopper-Pearson).

## What the studies say about the lab's questions

More agents. CRBugBench reports that multi-agent setups add 2.8 % on average at 3.68 times the cost (its Table 3).
It also reports that prompt changes give more per dollar. Its introduction gives a second figure for the same question: 4.7 % at
5.55 times the cost. "When Single Agent Is Enough"
([arXiv:2611.23283](https://arxiv.org/abs/2611.23283), preprint) finds that single agents perform about as well as
multi-agent systems in review comment generation. Sometimes they perform better. Tran and Kiela
([arXiv:2604.02460](https://arxiv.org/abs/2604.02460), preprint) show for reasoning tasks that many multi-agent gains
disappear when the compute is equal. Cards 2, 3 and 8 of the lab found the same.

Several runs. SWR-Bench raised F1 by up to 43.67 % when a model merged several reviews into one. The lab's vote of 3 plain
runs added only 1 bug at K=3 (card 8). That vote keeps the agreed alerts first and does not merge the text. So it is a
different method. A merge step is an idea for a next test.

The judge. Published human agreement for model judges of code review is high but not perfect. CRBugBench reports kappa 0.89 on 40
items. SWR-Bench reports about 90 % agreement. The lab's judge needs the same check before its numbers can stand
fully next to theirs. Model judges can also favour text from their own model. Zheng et al. describe a self-enhancement
bias ([arXiv:2306.05685](https://arxiv.org/abs/2306.05685)). Panickssery et al. show that model evaluators recognise
and favour their own outputs ([arXiv:2404.13076](https://arxiv.org/abs/2404.13076)). The lab's judge and reviewers are of
the same model family. So the lab plans a judge from another vendor.

The bug labels. Tracing a fix back to the change that caused it (the SZZ method) makes errors. Rosa et al. built an
oracle from commits in which developers named the change that caused the bug. They used it to measure several SZZ
implementations ([arXiv:2102.03300](https://arxiv.org/abs/2102.03300)). On the Linux kernel,
Lyu et al. ([arXiv:2308.05060](https://arxiv.org/abs/2308.05060)) found 13.8 % lower recall than an earlier study. They also found that
17.47 % of fixes have no line to blame. An agent-based method raised F1 from 0.64 to 0.81 on that data
([arXiv:2603.29378](https://arxiv.org/abs/2603.29378)). So some of the lab's labels can be wrong. No reviewer can reach
100 %. The lab's attribution is agent-based and has a label check. But the lab has not measured its error rate.

Tests as proof. Meta reports that change-aware tests found 4 times more candidate bugs than general tests. Meta also reports that
8 of 41 candidates sent to engineers were real ([arXiv:2601.22832](https://arxiv.org/abs/2601.22832)). On 145 PRs,
8 % to 17 % of LLM-written regression tests locked in wrong behaviour. Only 2.4 % to 4.8 % revealed a fault
([arXiv:2610.11835](https://arxiv.org/abs/2610.11835)). So a failing test from the lab's reviewer shows a change in
behaviour. It does not prove a bug.

In real use. Studies of deployed review bots measure whether developers act on a comment, not whether the bots find escaped
bugs. At Atlassian, 38.70 % of AI comments led to a code change ([arXiv:2601.01129](https://arxiv.org/abs/2601.01129)).
This is why the lab reports alerts per PR next to hits.

## What a fair comparison needs

1. A human check of the judge on at least 40 alerts, like CRBugBench, and a judge from another vendor.
2. A manual check of a sample of the bug labels.
3. Hit rates at k = 5 and 10 next to K = 3 and 7.
4. A run of one public benchmark task set through the lab's reviewer, so that the setups are the same.
5. A reviewer on a second model family, so that the design and the model can be separated.
