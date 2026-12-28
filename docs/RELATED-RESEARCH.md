# Related research

A short look at recent papers (December 2026). Most are preprints, so they are not peer reviewed yet. We read the
abstracts and, for the first paper, its result table.

| Paper | What it found | What it means for this lab |
|---|---|---|
| [Benchmarking code review agents on bug detection](https://arxiv.org/abs/2610.13668) (Microsoft, Oct 2026, preprint) | 1,800 review tasks, made with a method close to ours (bug fix, then the PR that caused it). Multi-agent setups added about 2.8 points of recall at 3.68 times the cost. Agents do worse when the bug is not visible in the diff | The same pattern as our set-4 result. Next: tag each bug "visible in the diff: yes or no" |
| [When single agent is enough](https://arxiv.org/abs/2611.23283) (Oct 2026, preprint) | One agent is about as good as multi-agent systems in code review, and sometimes better | Supports a single-agent arm in the next test |
| [Just-in-time catching tests at Meta](https://arxiv.org/abs/2601.22832) (2026) | Tests aimed at the change find 4 times more bug candidates than general tests. Of 41 candidates sent to engineers, 8 were real bugs | Supports our test step. A failing test is a candidate, not proof |
| [Risks of LLM-generated regression tests](https://arxiv.org/abs/2610.11835) (Oct 2026, preprint) | On 145 PRs, 8-17 % of generated tests locked in wrong behaviour, and 2.4-4.8 % revealed a fault | Our test shows only that the PR changed behaviour. Next: check if a test asserts correct behaviour |
| [LLM agents find bug-introducing commits](https://arxiv.org/abs/2603.29378) (2026) | On a Linux kernel set, an agent reached F1 0.81 against 0.64 for the best earlier method (F1: 0 to 1, higher is better) | Our attribution is of the same type. About 1 label in 5 can still be wrong, so the label check stays |
| [Diff risk scores at Meta](https://arxiv.org/abs/2410.06351) (2024) | A simple regression model caught 18.7 % of severe incidents when it held back the riskiest 5 % of changes. LLMs did 1.05-1.52 times better | Simple baselines are strong. Our model tier lost against PR size |
