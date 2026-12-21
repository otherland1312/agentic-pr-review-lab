# Ceiling analysis plan (written before any paid call)

## Question
For set-2 bug PRs that reviewer l3.1 missed with no matching idea
(ideacheck-v2/sample.json, key idea_miss_order, 11 PRs): what did a reviewer need to see the bug at PR time?

## Inputs per item
- Bug PR: sha from newset2-run-v1/newset-set.json; diff against its first parent (git, read only,
  repo bench-work/n8n-history). Title and body from `gh pr view N --repo n8n-io/n8n --json title,body` (read only).
- Fix PR(s): fix shas from the same file; diff against first parent, with the commit message.
- Each diff is cut at about 1500 lines. In the bug PR diff, files that the fix also touches come first, so the cut keeps them.

## Method
- Two independent graders per item. Claude CLI, subscription only (no ANTHROPIC_ env, no API key),
  model opus, effort high, no tools (all text is in the prompt).
- Grader A: neutral prompt. Grader B: skeptical prompt ("assume the label may be wrong").
- Each grader answers JSON: category, confidence (0..1), one-sentence reason in general words (no code quotes).
- Categories:
  - DIFF: the bug is visible in the PR diff alone.
  - REPO: needs code in the repo at the PR commit, outside the diff.
  - LATER: needs knowledge that did not exist at PR time (later change, external API change, runtime data, product decision).
  - LABEL_WRONG: the fix does not repair a defect that this PR wrote.
- Final per item = the category when A and B agree. On disagreement a third grader (adjudicator,
  same model and effort) sees the inputs and both answers and gives the final category.

## Limits
- Hard cost cap 35 USD total (sum of total_cost_usd from the claude JSON output). Stop before a call if the sum is >= 35.
- Stop if the weekly limit W >= 0.78 (quota.py reads rate_limit_event lines; our own transcripts go to ceiling/transcripts/).
- New files only, in ceiling/. No change to any reviewer prompt or file. The result does not go back into reviewer text.
- Nothing is posted to GitHub.

## Output
- ceiling/RESULT.json: counts per category, agreement rate, cost, per-item answers.
- ceiling/RESULT.md: short summary.
