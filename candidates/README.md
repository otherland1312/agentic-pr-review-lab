# Candidates

One folder for each review strategy that the benchmark compares ([docs/BENCHMARK.md](../docs/BENCHMARK.md)). The board
is [docs/LEADERBOARD.md](../docs/LEADERBOARD.md). `tools/leaderboard.py` writes it from these cards.

## The card

`candidates/<id>/card.json`:

| Field | Meaning |
|---|---|
| `id`, `name` | short id (folder name) and the name on the board |
| `target` | the case set that the numbers are from |
| `design` | single agent, multi-agent, ensemble, ... |
| `models`, `effort` | the models and their reasoning effort |
| `reads` | what the candidate gets: diff, repository at merge, ticket, ... |
| `tools` | what it may do: read, search, run tests in a sandbox, ... |
| `usd_per_pr` | measured cost per PR at API list price |
| `code` | where the code is. Some candidates still run only in the private pilot repository. The card says so. |
| `runs`, `judging` | how many runs, and how the judge graded them. Only cards with the same judging are ranked together. |
| `rows` | the columns of [`method/data/set4-experiments.csv`](../method/data/set4-experiments.csv) with the hits for each PR, per K |
| `experiments` | the numbers of the experiments in [docs/EXPERIMENTS.md](../docs/EXPERIMENTS.md) |

## What a candidate must do

Input, the same for every candidate: the PR at merge time (diff, PR text, the repository at the merge commit, no
`.git` history after it). A card may add context, for example a ticket. Then the context is part of the candidate.

Output: a ranked list of alerts, best first.

```json
[{"rank": 0, "file": "packages/cli/src/workflow.service.ts", "line": 120, "problem": "one or two sentences"}]
```

A new candidate gets a folder and a card, runs on the seen set first, and goes on the board when the judge has graded it
the same way as the others.
