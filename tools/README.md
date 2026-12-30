# Tools

Scripts that CI runs on each push. None of them calls a model. The Python scripts use only the standard library.

| File | What it does |
|---|---|
| `check.py` | the quick checks: links and headings exist, files can be read, the README has the numbers of the set-4 rows, the table on the start page matches the chart rows, the frozen hashes match, the list of changes is in order |
| `chart_designs.py` | draws `docs/img/designs.svg` from `method/data/designs.csv`. CI draws it again and fails if the file differs |
| `notes.py` | takes the release notes for a tag from [CHANGES.md](../CHANGES.md) |
| `leaderboard.py` | writes [docs/LEADERBOARD.md](../docs/LEADERBOARD.md) from the cards in `candidates/`. CI writes it again and fails if the file differs |
| `a11y/check.mjs` | checks the start page in seven views (wide, wide and dark, 900 px, phone, phone and dark, 360 px, 200 % zoom): axe rules of WCAG 2.2 AA, no side scroll, a visible focus on each Tab stop. Node, with two pinned packages (`npm ci --prefix tools/a11y`) |
