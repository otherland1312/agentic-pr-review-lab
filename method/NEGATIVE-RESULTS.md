# Negative results

Status: 22 December 2026. This page gives the things that did not work, in more detail than [ATTEMPTS.md](ATTEMPTS.md). Version
names: [RESULTS.md](RESULTS.md#version-names). The main result (v4 against one plain agent) and the drop of v3 on
unseen PRs are in [RESULTS.md](RESULTS.md).

## 2. Reviewer v5 experiment, idea check: FAIL (0 of 4 against 0 of 4)

v5 tried to get more bug ideas. The check arm X used one idea run with effort "max". It also used a code-computed caller and
callee context (small windows of code around changed exported symbols). The control arm C was a fresh v4 idea run
(effort "high"). Design: [records/DESIGN-L3V2.md](records/DESIGN-L3V2.md), [records/DESIGN-L3V2-AMEND1.md](records/DESIGN-L3V2-AMEND1.md).

- Items: set-2 PRs where the stored v4 run had no matching idea. Pool: 15 all-alert misses. 4 of them had a matching
  stored idea. 11 had none. A seeded draw took a sample of 6 from the 11. 4 PRs completed before the cost cap.
- The later ceiling analysis (section 5 of RESULTS.md) graded 1 of these 4 PRs as LABEL_WRONG.
- Rule, frozen before the run: PASS needs X >= 2 matched PRs AND X > C AND no null "yes" on X. FAIL if X <= C.

| Arm | Matched PRs | Null "yes" | $ per PR | Agents stopped at their budget | Ideas per PR |
|---|---|---|---|---|---|
| X (effort max + caller and callee context) | 0 of 4 | 0 | 10.61 | 7 of 38 | 18.0 |
| C (fresh v4 run) | 0 of 4 | 0 | 6.81 | 3 of 38 | 20.0 |

- Decision by the frozen rule: FAIL. No fresh-set run of v5. Total spend $75.24.
- Effort max cost 1.48 times effort high. It gave no more ideas.
- Reading: on these PRs, 8 fresh idea runs gave 0 matches. More effort and re-sampling did not reach these bugs.
- These are seen PRs. The sample is small. The check can stop a design. It cannot prove one.

Follow-up (internal triage, not a result): two Opus graders sorted the 11 set-2 misses without a matching idea.
None was visible from the diff alone. 6 needed code outside the diff. 3 needed knowledge that did not exist at PR
time. 2 had a wrong label. Details: [RESULTS.md](RESULTS.md), section 5.

## 3. Reviewer v6 experiment (repo explorer): NO-GO (0 of 6)

v6 = v4 plus one "repo explorer" agent that writes a code-checked brief of facts from outside the diff. On the 6 set-2
misses that need such facts, a blind Opus judge found the needed fact in 0 briefs (2 partial, 4 no). The rule asked
for at least 2. So there was no A/B run. Cost $5.69. Limits: 6 PRs, in-sample, one explorer run, one model judge.
Details: [RESULTS.md](RESULTS.md), section 6. Design: [records/DESIGN-L3V3.md](records/DESIGN-L3V3.md).

## 3b. Reviewer v7 experiment (three independent idea runs): NO-GO (0 of 8)

v7 = v4 plus two more independent runs of all idea agents, then a rank by how many runs found the idea. Run 1 is the
stored v4 run. Design: [records/DESIGN-L3V4.md](records/DESIGN-L3V4.md).

- Smoke on 1 seen set-1 PR: the parts worked. Run 1 got the same inputs and gave the same 25 ideas as v4.
  The three runs shared only 17-21 % of their ideas. Cost per PR about 2.4 times v4.
- Go/no-go on 8 set-2 PRs that v4 missed, frozen before the check. A blind Opus judge compared each run's idea list
  with the fix. It also compared each list with a null item that has an unrelated fix. Rule: GO only if runs 2 or 3
  name the bug in at least 2 PRs where run 1 does not. They must also name it in at least 2 more PRs than on the null items. Spec:
  [records/L3V4-ADJ.md](records/L3V4-ADJ.md), section 2.
- Result: 0 such PRs. Null items: all 0. Decision: NO-GO. No A/B run. Cost $83.26.
- Finding: in 3 of the 8 PRs, run 1 (= v4) already had the right idea. But v4 had no hit on these PRs. Section 2
  found the same for 4 of the 15 set-2 misses. So this is not new. The record has idea grades only. The lab has not yet
  traced where the pipeline lost these ideas (steps P2-P5, or a difference between the idea judge and the alert judge). In the other
  5 PRs, no run had the right idea.
- Limits: 8 PRs, in-sample, idea level, one model judge. 3 agents stopped at their budget. Record: [records/GONOGO-L3V4.json](records/GONOGO-L3V4.json).

## 3c. Reviewer v8 experiment (knowledge base): NO-GO (0 of 8)

v8 = v4 plus a knowledge base: facts from the docs, comments and config of the base tree, each with a code-checked
quote. Design: [records/DESIGN-L3V5.md](records/DESIGN-L3V5.md).

- Go/no-go on 8 seen PRs with missed bugs, frozen before the check. A blind Opus judge saw the fix diff and the facts.
  The null items had lower-ranked facts of the same PR. Rule: GO only with at least 2 "yes", and at least 2 more than
  on the null items. Spec: [records/L3V5-ADJ.md](records/L3V5-ADJ.md), section 5.
- Result: 0 "yes" of 8. Null items 0. Decision: NO-GO. No A/B run. Cost $2.35.
- Limits: 8 PRs, in-sample, one model judge. Record: [records/GONOGO-L3V5.json](records/GONOGO-L3V5.json).

## 4. Attribution v4 experiment (defect gate and verifier): stopped after its pre-check

Goal: attribution v4 should answer more fixes than attribution v3 at about the same precision. Attribution v4
added a defect gate ("is this a real bug fix?"). It also added a verifier that checks if the faulty code already existed
before the picked PR.

- A pre-check on the development and holdout fixes came first. The lab registered its targets before it ran.
- The verifier was safe. But it accepted too few right picks. A fresh-set run would give far fewer new answers than
  the registered minimum. So the attempt stopped. No fresh-set run of attribution v4.
- The analysis showed that most abstentions of attribution v3 are correct: the culprit is older than the search
  window, there is no culprit, or the fix is not a bug fix.
- Attribution v3 stays the attributor. Numbers and design: [records/ATTRIBUTION-V4.md](records/ATTRIBUTION-V4.md) (sections 2 and 9).

## 5. Two "is this a real defect?" judges failed their check

The first plan in the head-to-head (76 merged PRs) was a judge. This judge decides from the code alone if a comment
names a real defect. Such a judge could also count defects that the author did not repair.

- Calibration: 20 PRs with 36 known real catches (the author repaired them before merge). The gate fixed before the run
  needed at least 24 "yes" of 36.
- One judge said "yes" on 8 of 36. The other judge said "yes" on 14 of 36. Both failed.
- So the lab uses neither judge. The repair rule replaced them: the author later changed the lines. A judge then says
  that the change repaired the named defect.

## 6. Gate demotion: a gain in the metric only

Proposal (v5 amendment, change C4): an idea that a test gate stopped, or that no prover finished, becomes an untested
alert in the all-alerts list. The pipeline no longer drops it.

- Facts on set 2 (seen data): 4 of the 15 all-alert misses had a matching stored v4 idea. The pipeline lost these
  ideas after the idea stage.
- An estimate on stored data showed more hits in the all-alerts list. But none of the gained hits would be in a
  shown top-3 slot. Each PR would also get more untested alerts.
- So the gain is in the primary metric (all alerts), not in what a developer sees. The lab wrote the rule after it
  saw the data. So this estimate is not a result.

## 6b. Show rules C1 and C2 (21 December 2026)

A loss trace of v4 on sets 2 and 4 found 7 PRs where v4 had the right idea. v4 lost it after the idea step: at a test
gate, in a test that could not show the bug, or in the show rules. Two show-rule changes came from it. Both are general
rules. A replay of the stored v4 runs (58 PRs) checked them at $0. A replay with no change gave exactly the stored output.
Only the new alerts went to the frozen judge ($3.89).

- C1: take a test that fails on the PR and passes on the base, but fails a strictness gate (it mocks changed code, or a
  cited quote is not found). Take also a test that cannot run on the base. Each such test becomes a lower-rank alert
  instead of a drop. At most 2
  per PR. Result: 24 new alerts on 20 PRs, 3 new hit PRs, null control 0 of 20, top 3 changed on 4 of 58 PRs (one shown
  hit moved out of the top 3). It passed by its rule. The 3 new hits are the cases that led to the rule. So this shows
  only that the rule works as written. It is the same idea as section 6, now with a cap and a written rule. It runs
  only on an unseen set, as a secondary line beside v4.
- C2: two alerts at one code line name different defects, and both have a failing test. Then the pipeline does not
  hide the second. Result: 2 new hit PRs and no lost hit. But the top 3 changed on 3 PRs that had a top-3 hit. The rule written
  before the check forbids that. So NO-GO. The lab does not change the rule after the result.
- Not tested: a second test attempt when the first test cannot show the bug (about $4 to check).
- Limit: together, these changes reach at most 3 of the 19 set-4 bugs that both v4 and the plain agent missed. 16 of
  the 19 had no right idea in either arm (section 6c).

## 6c. The plain agent: where it lost bugs, and what the extra agents add (22 December 2026)

This is a loss trace of the plain agent on set 4, the counterpart of the v4 trace in section 6b. $0: stored outputs only.

- Right idea at the idea level: v4 on 18 of 34 PRs, the plain agent on 12. Every right idea of the plain agent was also a
  right idea of v4. The extra v4 agents add 6 PRs.
- Lost after the idea: v4 lost 4 of 18 (test gates, a test that could not show the bug, show rules). The plain agent lost
  1 of 12. So v4 ends with 3 more hits, not 6.
- The one plain-agent loss is a fault of the lab's sandbox audit. The audit read the `-p` option of a TypeScript compiler command as a
  forbidden npx option. It voided both runs. A void removes a whole plain-agent run but only one v4 agent. So this
  fault works against the plain agent. The set-4 result stays as scored. A general fix is in review before the next run.
- The plain agent never hit its turn, budget or time limit. It used about 30 turns per PR. It read code outside the diff
  in 33 of 34 PRs. On 4 PRs it answered "no bug" after 7 to 10 turns.
- 16 PRs had no right idea in either arm.
- Limits: idea level read from stored output against the fix, without a model call. Seen data. No human check.

## 8. The model risk tier did worse than PR size in one test

On 73 bug PRs and 120 random PRs, the model tier failed both pass rules. PR size did better: [RESULTS.md, section 9](RESULTS.md#9-risk-step-does-a-model-tier-find-risky-prs).
