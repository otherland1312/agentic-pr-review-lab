# All attempts and what they gave

<p align="center">
<img src="../docs/img/version-timeline.svg" width="900" alt="Each attempt had a pass rule written before the check. v1 to v2 showed no gain, v3 dropped on unseen PRs, v4 was kept but its gain over v3 was within noise. v4 showed no gain over one plain agent. v5 failed, v6, v7 and v8 were NO-GO. Show rule C2 was NO-GO; show rule C1 passed on seen PRs and waits for an unseen set.">
</p>

Each attempt had a pass rule that we wrote down before the check. Most checks used PRs that we had already seen. Such a check can stop a change, but it cannot prove one. Details and records: [NEGATIVE-RESULTS.md](NEGATIVE-RESULTS.md).

| Date | Attempt | Idea | Result | Cost |
|---|---|---|---|---|
| Oct 2026 | Reviewer v1 → v2 | better prompts for the first multi-agent reviewer | 7 of 23 against 4 of 23, and the interval includes 0. The refuter step dropped right ideas: before it, both had the bug on 9 of 23 | $531 (both arms) |
| Oct 2026 | Reviewer v3 | a test per idea, run on the PR and on the base | design PRs 65 %, unseen set 1 only 28 %. Overfit to the design PRs is the likely cause, and the sets can also differ in difficulty | |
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
| Dec 2026 | Idea round | 16 agents read papers and forums and designed new pipelines: can any change give 3 more hit PRs on sets 2 and 4? | best idea about 0.08 chance by the agents' own estimate: no strong idea ([why](WHAT-LIMITS-THE-REVIEWER.md)) | no reviewer runs |
| Dec 2026 | Model risk tier | how many people must approve a PR | worse than PR size on 73 bug PRs: hint only | |

What we learned: many misses need knowledge that the diff and the code do not show, such as product intent, conventions and outside systems ([details](WHAT-LIMITS-THE-REVIEWER.md)). More effort, more agents and more runs did not find them. Where v4 had the right idea and still missed, the loss was in a code step after the idea (a test gate, a test that cannot show the bug, the show rules), not in a model verdict.
