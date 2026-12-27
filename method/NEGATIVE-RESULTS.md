# Negative results

Status: 21 December 2026. This file lists the things that did not work. All judges and graders are Opus models.
Names: see [RESULTS.md](RESULTS.md#version-names). v3 = reviewer v3 (test-backed). v4 = reviewer v4, the current
reviewer. v5, v6, v7 and v8 = four proposed next reviewer versions that failed their checks (sections 2, 3, 3b
and 3c).

## 0. Reviewer v4 shows no measurable gain over one plain agent

- On the same 34 fresh bug PRs (set 4), v4 named the bug in 14 and one plain Opus agent named it in 11. Paired exact test:
  p = 0.375, "no difference shown". The test has about 80 % power for a
  30-point gap and about 50 % for a 20-point gap, so this is not "equal".
- v4 cost about 6 times more per PR and wrote about 4 times more alerts.
- Both missed the same 19 bugs. Details: [RESULTS.md](RESULTS.md), main result.

## 1. Reviewer v3 dropped from 65 % to 28 % on unseen PRs

- On its design PRs, v3 found the later-fixed bug in 15 of 23 PRs (65 %).
- On set 1 (39 fresh bug PRs, never used for design), it found 11 of 39 (28 %, CP 95 % 15-45 %).
- So the design-set number was too high. We report 28 % as the estimate. Overfit to the design PRs is the likely
  cause; the two sets can also differ in difficulty and label source. Each new version now gets a new, unseen set.
- v4 then found 9 of 24 (38 %, 19-59 %) on set 2. The difference to v3 is within noise. So v4 does not show
  that the overfit was repaired.

## 2. Reviewer v5 experiment, idea check: FAIL (0 of 4 against 0 of 4)

v5 tried to get more bug ideas. The check arm X used one idea run with effort "max" and a code-computed caller and
callee context (small windows of code around changed exported symbols). The control arm C was a fresh v4 idea run
(effort "high"). Design: [records/DESIGN-L3V2.md](records/DESIGN-L3V2.md), [records/DESIGN-L3V2-AMEND1.md](records/DESIGN-L3V2-AMEND1.md).

- Items: set-2 PRs where the stored v4 run had no matching idea. Pool: 15 all-alert misses; 4 of them had a matching
  stored idea; 11 had none. A seeded sample of 6 was drawn from the 11. 4 PRs completed before the cost cap.
- The later ceiling analysis (section 5 of RESULTS.md) graded 1 of these 4 PRs as LABEL_WRONG.
- Rule, frozen before the run: PASS needs X >= 2 matched PRs AND X > C AND no null "yes" on X. FAIL if X <= C.

| Arm | Matched PRs | Null "yes" | $ per PR | Agents stopped at their budget | Ideas per PR |
|---|---|---|---|---|---|
| X (effort max + caller and callee context) | 0 of 4 | 0 | 10.61 | 7 of 38 | 18.0 |
| C (fresh v4 run) | 0 of 4 | 0 | 6.81 | 3 of 38 | 20.0 |

- Decision by the frozen rule: FAIL. No fresh-set run of v5. Total spend $75.24.
- Effort max cost 1.48 times effort high and gave no more ideas.
- Reading: on these PRs, 8 fresh idea runs gave 0 matches. More effort and re-sampling did not reach these bugs.
- These are seen PRs, and the sample is small. The check can stop a design. It cannot prove one.

Follow-up (internal triage, not a result): two Opus graders sorted the 11 set-2 misses without a matching idea.
None was visible from the diff alone. 6 needed code outside the diff. 3 needed knowledge that did not exist at PR
time. 2 had a wrong label. Details: [RESULTS.md](RESULTS.md), section 5.

## 3. Reviewer v6 experiment (repo explorer): NO-GO (0 of 6)

v6 tried to give the idea agents facts from outside the diff. The ceiling analysis had sorted 6 set-2 misses as "needs
code outside the diff". v6 = v4 plus one Opus "repo explorer" agent with read-only tools. It writes a short brief per
changed symbol: callers, callees, types, tests, same-name uses, frontend/backend pair. Code checks each quote.
Design: [records/DESIGN-L3V3.md](records/DESIGN-L3V3.md).

- Smoke on 2 seen set-1 PRs: the format worked. All quotes passed the code check. Cost about $1 per PR.
- Go/no-go on the 6 set-2 REPO misses, frozen before the check: a blind Opus judge saw the fix diff and the brief.
  Rule: "yes" on fewer than 2 of 6 -> no A/B run.
- Result: 0 "yes", 2 "partial", 4 "no" of 6. Decision: NO-GO. No A/B run. Cost $5.69.
- Limits: 6 PRs, in-sample, one explorer run, one model judge. Record: [records/GONOGO-L3V3.json](records/GONOGO-L3V3.json).
- Reading and details: [RESULTS.md](RESULTS.md), section 6.

## 3b. Reviewer v7 experiment (three independent idea runs): NO-GO (0 of 8)

v7 = v4 plus two more independent runs of all idea agents, then a rank by how many runs found the idea. Run 1 is the
stored v4 run. Design: [records/DESIGN-L3V4.md](records/DESIGN-L3V4.md).

- Smoke on 1 seen set-1 PR: the parts worked. Run 1 got the same inputs and gave the same 25 ideas as v4.
  The three runs shared only 17-21 % of their ideas. Cost per PR about 2.4 times v4.
- Go/no-go on 8 set-2 PRs that v4 missed, frozen before the check: a blind Opus judge compared each run's idea list
  with the fix, plus a null item with an unrelated fix. Rule: GO only if runs 2 or 3 name the bug in at least 2 PRs
  where run 1 does not, and in at least 2 more PRs than on the null items. Spec:
  [records/L3V4-ADJ.md](records/L3V4-ADJ.md), section 2.
- Result: 0 such PRs. Null items: all 0. Decision: NO-GO. No A/B run. Cost $83.26.
- Finding: in 3 of the 8 PRs, run 1 (= v4) already had the right idea, but v4 had no hit on these PRs. Section 2
  found the same for 4 of the 15 set-2 misses, so this is not new. The record has idea grades only. Where these ideas
  were lost (steps P2-P5, or a difference between the idea judge and the alert judge) is not yet traced. In the other
  5 PRs, no run had the right idea.
- Limits: 8 PRs, in-sample, idea level, one model judge; 3 agents stopped at their budget. Record: [records/GONOGO-L3V4.json](records/GONOGO-L3V4.json).

## 3c. Reviewer v8 experiment (knowledge base): NO-GO (0 of 8)

v8 = v4 plus a knowledge base: facts from the docs, comments and config of the base tree, each with a code-checked
quote. Design: [records/DESIGN-L3V5.md](records/DESIGN-L3V5.md).

- Go/no-go on 8 seen PRs with missed bugs, frozen before the check: a blind Opus judge saw the fix diff and the facts.
  The null items had lower-ranked facts of the same PR. Rule: GO only with at least 2 "yes", and at least 2 more than
  on the null items. Spec: [records/L3V5-ADJ.md](records/L3V5-ADJ.md), section 5.
- Result: 0 "yes" of 8; null items 0. Decision: NO-GO. No A/B run. Cost $2.35.
- Limits: 8 PRs, in-sample, one model judge. Record: [records/GONOGO-L3V5.json](records/GONOGO-L3V5.json).

## 4. Attribution v4 experiment (defect gate and verifier): stopped after its pre-check

Goal: attribution v4 should answer more fixes than attribution v3 at about the same precision. Attribution v4
added a defect gate ("is this a real bug fix?") and a verifier that checks if the faulty code already existed
before the picked PR.

- A pre-check on the development and holdout fixes came first. The targets for it were registered before it ran.
- The verifier was safe, but it accepted too few right picks. A fresh-set run would give far fewer new answers than
  the registered minimum. So we stopped. No fresh-set run of attribution v4.
- The analysis showed that most abstentions of attribution v3 are correct: the culprit is older than the search
  window, there is no culprit, or the fix is not a bug fix.
- Attribution v3 stays the attributor. Numbers and design: [records/ATTRIBUTION-V4.md](records/ATTRIBUTION-V4.md) (sections 2 and 9).

## 5. Two "is this a real defect?" judges failed their check

In the head-to-head (76 merged PRs), we first wanted a judge that decides from the code alone if a comment names a
real defect. Such a judge could also count defects that the author did not repair.

- Calibration: 20 PRs with 36 known real catches (the author repaired them before merge). The pre-registered gate
  needed at least 24 "yes" of 36.
- One judge said "yes" on 8 of 36. The other judge said "yes" on 14 of 36. Both failed.
- So we report neither judge. We used the repair rule instead: the author later changed the lines, and a judge says
  that the change repaired the named defect.

## 6. Gate demotion: a gain in the metric only

Proposal (v5 amendment, change C4): an idea that a test gate stopped, or that no prover finished, becomes an untested
alert in the all-alerts list. It is no longer dropped.

- Facts on set 2 (seen data): 4 of the 15 all-alert misses had a matching stored v4 idea. The pipeline lost these
  ideas after the idea stage.
- An estimate on stored data showed more hits in the all-alerts list. But none of the gained hits would be in a
  shown top-3 slot, and each PR would get more untested alerts.
- So the gain is in the primary metric (all alerts), not in what a developer sees. The rule was written after the
  data was seen. We do not report this estimate as a result.

## 6b. Show rules C1 and C2 (21 December 2026)

A loss trace of v4 on sets 2 and 4 found 7 PRs where v4 had the right idea and lost it after the idea step: at a test
gate, in a test that could not show the bug, or in the show rules. Two show-rule changes came from it. Both are general
rules, checked at $0 by a replay of the stored v4 runs (58 PRs). A replay with no change gave exactly the stored output.
Only the new alerts went to the frozen judge ($3.89).

- **C1:** a test that fails on the PR and passes on the base, but fails a strictness gate (it mocks changed code, or a
  cited quote is not found), or that cannot run on the base, becomes a lower-rank alert instead of a drop. At most 2
  per PR. Result: 24 new alerts on 20 PRs, 3 new hit PRs, null control 0 of 20, top 3 changed on 4 of 58 PRs (one shown
  hit moved out of the top 3). **Passed by its rule.** The 3 new hits are the cases that led to the rule, so this shows
  only that the rule works as written. It is the same idea as section 6, now with a cap and a written rule. It runs
  only on an unseen set, as a secondary line beside v4.
- **C2:** when two alerts at one code line name different defects and both have a failing test, the second is not
  hidden. Result: 2 new hit PRs and no lost hit, but the top 3 changed on 3 PRs that had a top-3 hit. The rule written
  before the check forbids that. **NO-GO.** We do not change the rule after the result.
- Not tested: a second test attempt when the first test cannot show the bug (about $4 to check).
- Limit: together, these changes reach at most 3 of the 19 set-4 bugs that both v4 and the plain agent missed. 16 of
  the 19 had no right idea in either arm (section 6c).

## 6c. The plain agent: where it lost bugs, and what the extra agents add (22 December 2026)

A loss trace of the plain agent on set 4, the counterpart of the v4 trace in section 6b. $0: stored outputs only.

- Right idea at the idea level: v4 on 18 of 34 PRs, the plain agent on 12. Every right idea of the plain agent was also a
  right idea of v4. The extra v4 agents add 6 PRs.
- Lost after the idea: v4 lost 4 of 18 (test gates, a test that could not show the bug, show rules). The plain agent lost
  1 of 12. So v4 ends with 3 more hits, not 6.
- The one plain-agent loss is a fault of our sandbox audit: it read the `-p` option of a TypeScript compiler command as a
  forbidden npx option and voided both runs. A void removes a whole plain-agent run but only one v4 agent, so this
  fault works against the plain agent. The set-4 result stays as scored; a general fix is in review before the next run.
- The plain agent never hit its turn, budget or time limit. It used about 30 turns per PR and read code outside the diff
  in 33 of 34 PRs. On 4 PRs it answered "no bug" after 7 to 10 turns.
- 16 PRs had no right idea in either arm.
- Limits: idea level read from stored output against the fix, without a model call; seen data; no human check.

## 7. Smaller points

- The top-3 cap of v4 loses 4 of the 9 all-alert hits on set 2. The ranking features are weak.
- A "share of reachable bugs" number in the internal notes uses seen data and model graders. It is not a result.

## 8. Our model risk tier did worse than PR size in one test

We wanted a step that says how many people must approve a PR. On 73 bug PRs and 120 random PRs, the model tier failed both
pass rules, and simple PR size did better. Our label method and the choice of the size limits favour the size baseline.

The idea came from the [process that Anthropic describes](https://claude.dev/blog/solving-code-review-at-anthropic/) for its own
repos. They say that they ["tuned and tested our classifiers on historic data, with a set held
out"](https://claude.dev/blog/our-prs-doubled-every-45-days/). We had 64 tuning PRs from another repo. So our result says nothing
about theirs. Details: [RESULTS.md](RESULTS.md#11-risk-step-does-a-model-tier-find-risky-prs), section 11.
