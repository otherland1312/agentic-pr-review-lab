# What limits the reviewer

This page is a hypothesis from one model agent, not a measured result.

<p align="center">
<img src="../docs/img/missing-facts.svg" width="900" alt="Sets 2 and 4, 58 bug PRs. On 37 PRs, none of the first 7 alerts of reviewer v4 named the bug. One model agent sorted each miss by the fact a reviewer needed. 18 need intent: a design, wording or product decision that is not written down in public. 3 needed a fact that became public only after the merge. 7 need no outside fact, only reasoning about code, load or deployment. 5 need a public outside fact that is hard to find, and 4 a public fact that a term in the PR leads to.">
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
([how](../n8n-workflows/AGENT-PR-CHECK-MAS.md#optional-ticket-context-v4-only)). With access to the tickets, this is the
first experiment we would run.

Limits:
- One model agent made the sort, after the results were known. No second grader and no human checked it.
- On 8 of the 37 PRs, v4 had the right idea and lost it in a later step, so not every miss is a missing fact.
- An earlier analysis of 11 set-2 misses asked another question (where is the information?) and pointed to code in the
  repo ([RESULTS.md section 5](RESULTS.md#5-ceiling-analysis-of-set-2-misses-internal-triage-not-a-result)).
- All 58 PRs were used for design. The counts are at the first 7 alerts per PR (21 hit PRs). The results table counts
  all alerts (23).

All 37 PRs, one line each: [MISSED-BUGS.md](MISSED-BUGS.md).
