# Worked example: one set 4 hit

This page follows one bug PR through the test bench. Reviewer v4 named the bug, and the plain agent did not. The
example shows how a hit looks. It is not typical: v4 named the bug on 14 of 34 set 4 PRs.

## 1. The PR

[n8n-io/n8n#41716](https://github.com/n8n-io/n8n/pull/41716), "feat(core): Add memory guard metrics and telemetry",
merged on 2026-10-26. The reviewers saw the PR at its merge commit, before the fix existed.

## 2. The alert

Reviewer v4 wrote 2 alerts on this PR. Alert 1 (the lab's reviewer output, shortened):

> **File:** `packages/cli/src/events/relays/telemetry.event-relay.ts`, line 2129
>
> When telemetry is enabled and the guard stops any execution, the registered event has no user_id, so
> Telemetry.track composes a bare-instance distinct id that PostHogClient.track drops. [...] The stop details never
> reach PostHog [...]. Why: Telemetry.track calls warnAboutMissingUserId for typed events that have no user_id
> (telemetry/index.ts:694). The new relay handler passes a TelemetryEventDef and no user_id.
>
> **Fix:** pass a user_id (for example, the workflow owner or the user who started the run) in
> memoryGuardExecutionStopped, or send it as a string event.

## 3. The test

Reviewer v4 writes a test for each idea. For this alert, the test
`packages/cli/src/events/__tests__/memory-guard-telemetry-user-id.test.ts` failed on the PR tree. The PR adds new code,
so the test cannot pass on the base (the code before the PR). The harness marks such a test as `new_feature`: it shows
the failure on the PR, not a regression.

## 4. The later fix

[n8n-io/n8n#43366](https://github.com/n8n-io/n8n/pull/43366), "fix(core): Send memory guard stop event with workflow
owner as user", merged on 2026-11-10. It changes the same relay file. It sends the workflow owner as the user, because
PostHog dropped the event without a user id.

## 5. The scores

| Step | Result |
|---|---|
| Attribution | The fix PR traces back to #41716. The label check kept the label |
| Frozen judge, v4 | Grade 2 (names the bug), alert 1 of 2 |
| Frozen judge, plain agent | Grade 0. It wrote 1 alert, on another problem |
| Cost at API list price | v4 $8.47, plain agent $0.89 |

The row is in [data/set4-rows.csv](data/set4-rows.csv). A model judged the hit. No human checked it yet.
