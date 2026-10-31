# Ceiling analysis: result

Set: 11 set-2 bug PRs that reviewer v4 (the current reviewer) missed with no matching idea (ideacheck-v2/sample.json, idea_miss_order).
Plan: PLAN.md, sha256 07c88d66... (written before any paid call). Graders: opus, effort high, no tools.

| Category | Count | PRs |
|---|---|---|
| DIFF | 0 | - |
| REPO | 6 | 36716, 40337, 36558, 39919, 39169, 40547 |
| LATER | 3 | 40520, 39535, 41398 |
| LABEL_WRONG | 2 | 39454, 40891 |

- Agreement A/B: 9/11. The 2 disagreements (36716, 36558) were DIFF (A) against REPO (B). The adjudicator gave REPO for both.
- Grader confidence is low to medium (0.5 to 0.8).
- Cost: 6.00 USD (5.98 run + 0.02 smoke test). Weekly limit W stayed at 0.72.

## What it means
No miss is a pure diff-reading miss. 6 of 11 need code outside the diff (callers, shared helpers, dependency behaviour).
5 of 11 are out of reach at PR time (3 LATER) or are not real misses (2 LABEL_WRONG).
Thus a diff-only reviewer is near its ceiling on this set. More reach must come from repository context, not from more diff rules.

Limits: 11 items, one model family for all graders, diffs cut at 1500 lines. This result does not go into reviewer text.
