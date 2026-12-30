# Changes

The newest version is first. The version is the one of this repository. The reviewer has its own version names
(v1 to v8), which [RESULTS.md](https://github.com/otherland223/agentic-pr-review-lab/blob/main/method/RESULTS.md#version-names) explains. The research is in progress, so the version stays below 1.0.

## Not released yet

- Benchmark: [docs/BENCHMARK.md](docs/BENCHMARK.md) treats n8n as the first target of a benchmark for review designs. 8 cards in [candidates/](candidates/README.md) and a [leaderboard](docs/LEADERBOARD.md) with 95% intervals and a paired test, made by `tools/leaderboard.py` and checked in CI. On seen data, all ranked candidates are in one group.
- Test jobs on Kubernetes: [cloud/](cloud/README.md) runs the stored tests on a local kind cluster or on GKE, with Terraform and BigQuery. Model calls stay on the PC, and the test pods have no network. First GKE run on 30 December 2026: one n8n case, 4 of 4 verdicts as expected.
- README: it now starts with the method and the parts of the lab, and n8n follows as the first target. It says how
  set 4 was made (194 fixes, 76 traced, 51 checked, 34 kept), that a set holds only bugs fixed within weeks, and why
  set 3 is not used. The other pages were cut, and each fact has one page. No number changed.
- `docs/freeze/verify.py` also prints how many frozen files it cannot check here (edited copies and private files).
- Accessibility check: `tools/a11y/check.mjs` tests the start page in seven views (axe, side scroll, visible focus).
  The Pages workflow runs it on every push.
- Test jobs: a test pod now waits until the network rule blocks the internet before it runs a test. In the first kind
  test, one run in a pod still reached the internet. A pod that stays open gets the verdict `network_open`.
- Test jobs on GKE: fixes from the first runs. Terraform waits for the APIs. The stage job stops at a failed download.
  Build pods give back their disks early (500 GB SSD quota of a new project). A pod stuck in Pending stops the run.
  `down.sh` deletes the disks that a deleted cluster leaves behind. Run ids are unique, and BigQuery table names work.

## 0.2.0, 29 December 2026

README and start page reorganised around the experiments, with a comparison to published work.

- Eight experiments in one place: [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) gives each experiment with its question, the rule fixed before the run, the result, the cost and the verdict. New since 0.1.0: a single-agent pilot, other orders of v4's alerts, a fair judge for the first K alerts, a ticket leak probe, a written ticket for v4, and votes of several plain runs. None of them showed a better reviewer.
- A corrected number: a judge that sees only the first 3 alerts gives v4 10 hits there, not 7. With 3 alerts, v4 and one plain agent each find 10 of 34.
- Main finding so far: no design showed a difference that 34 PRs can detect, and 15 bugs were never found by any run. Three explanations are open: facts outside the PR, wrong labels, or the shared model family. This is on seen data.
- Comparison with research: [docs/RESEARCH.md](docs/RESEARCH.md) puts the numbers of the lab next to published benchmarks, with a note on how far each one compares and which models were used.
- Reproducibility: one row per PR for all new experiments, a script that recomputes them with readable output, tests that check them, and the power of the test. The rules of the voting test are published unchanged with their hash.
- New in the repository: a start page for GitHub Pages, a chart of the designs that one judge graded the same way, a glossary, SECURITY.md, READMEs for the folders `attribution/` and `tools/`, and CI that draws the chart again, checks the start-page table, recomputes all experiments and pins each action by its commit.

## 0.1.0, 28 December 2026

The first release: the reviewer, the test bench and all results so far.

- Main result: on 34 unseen PRs, each with a bug that got through review, the multi-agent reviewer v4 named the bug on 14 and one plain agent on 11. The test is too small to show a difference (p = 0.375). The plain agent costs about one sixth as much. A model judged the hits, and no human has checked them yet.
- Check it yourself: one row per PR for the main result with a script that recomputes it, the freeze records with a hash check, and one hit explained step by step.
- Four n8n workflows: multi-agent review, CI with a one-call review, risk check, and bug attribution. They write local drafts and post nothing to GitHub.
- Failures: each attempt with its idea, result and cost, and a sort of the missed bugs by the fact that a reviewer needed.
- Corrected claims: the sort of the missed bugs is a hypothesis, and the main result does not say that the two reviewers are equal. An audit fault that worked against the plain agent is described.
- Ticket context: the live workflow can add a linked ticket to the reviewer's input. This is not measured, because most n8n tickets are private.
- New in the repository: a shorter README with a part "Try it", own pages for the attempts, the limits of the reviewer and the related research, quick checks on each push, tests on the oldest and newest supported Python, and releases made from tags.
