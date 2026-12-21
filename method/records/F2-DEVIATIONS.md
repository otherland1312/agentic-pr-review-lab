# Changes after the F2 freeze (operator settings only; no prompt, judge, scorer or draw change)

Version names: v1 = reviewer v1, v2 = reviewer v2 (see [RESULTS.md](../RESULTS.md#version-names)).

- 2026-10-14: run_detect.py gets the operator setting DETECT_W_STOP (raises the 0.78 container stop and the 0.85 Q3 stop
  together; default unchanged). Reason: owner rule 2026-10-14 (USER-DECISIONS: up to 0.93 W before the reset).
  Prompt shas unchanged (v1 7cca40e36d52, v2 00447ae6794c). DETECT-HASHES re-computed after this change.
- GEN-J stays OFF (DETECT-PREREG), also after the reset.
- 2026-10-14 14:00 (owner approved: "allow"): quota status "allowed_warning" (provider warning near the weekly limit)
  counts as "allowed" in run_detect.quota_now. Reason: Q3 stopped guard PRs 3-4 at W 0.75 on this status, below every
  W stop. W stops unchanged; a real block still stops (status not allowed, and run.py QUOTA_STOP on a refused call).
- 2026-10-14 21:40: out-detect-l1-guard/34367/FAILED (13:58, Q3 stop on allowed_warning) renamed to FAILED.stale-1358; the 14:14 restart completed the PR (summary.json).
- 2026-10-14 21:33: earlycheck re-run by mistake; review/detect-earlycheck.json rewritten with identical content (prs, sums, diff -1, continue); only the date changed.

## Step 5 (F3) deviations
- 2026-10-16 ~17:00: v2 final dedup failed on one bug PR (OAuth session expired for a few minutes, 4 retries). The PR finished without the final merge of duplicates (11 unique alerts). Counts as 1 infra item in the v2 health guard. Not rerun.
- 2026-10-17 18:20 (the owner approved a cap raise): the v1 cap ($300, projected $300.14) blocked one bug PR in all 3 arms. step5_capraise.py raises every arm cap to $340 at runtime and runs this PR as one pair batch. run_step5.py is unchanged (F3 hash equal). The old v1 FAILED/INFRA markers of this PR come from the cap block, not from an infra fault.
