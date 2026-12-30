# Bug attribution

Code that traces a bug fix back to the PR that caused the bug. The test bench uses it to make the bug labels of each set.
The [README](../README.md#how-the-lab-measures) shows how the labels are made and checked. Most fixes do not give a usable
label. For set 4, 194 fixes gave 34 bug PRs:

<p align="center">
<img src="../docs/img/set4-funnel.svg" width="900" alt="How set 4 was made: 194 fixes, 76 with a cause PR, 51 labels in the label check, 34 bug PRs kept. The label reviewers rejected 8 of 10 planted wrong labels.">
</p>

| File | What it does |
|---|---|
| `pool.py`, `pool_p1.py` | collect candidate PRs from git history before the fix (no model) |
| `judge_v2.py`, `judge_v3.py`, `rules.py` | model judges pick the PR that caused the bug, and fixed rules turn 3 judge runs into one answer |
| `agent_p3.py`, `cascade_v3.py` | an agent and the cascade of attribution v3 |
| `gate_v4.py`, `verify_v4.py`, `cascade_v4.py`, `newset_v4_attr.py` | attribution v4: first decide if a fix repairs a bug at all, then check the proposed PR against the code that the fix corrects |
| `harness.py`, `score_holdout.py`, `precheck_v4.py`, `check_attr.py`, `silver_run.py` | measure attribution against fixes where the developer named the cause |
| `test_v4.py` | tests. They need private data, so `run_tests.py` reports them as `SKIPPED` here |

The runs need the private evaluation data ([docs/RUN.md](../docs/RUN.md)). Results: [RESULTS.md](../method/RESULTS.md).
