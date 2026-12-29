"""Write docs/LEADERBOARD.md from the candidate cards and the rows of each PR. Usage: python3 tools/leaderboard.py

Each card in candidates/*/card.json names the columns of method/data/set4-experiments.csv that hold its hits (1 = the
judge found the bug in the first K alerts). Only candidates that one judge graded the same way are ranked. A candidate
is in the top group when an exact paired test (McNemar) against the candidate with most hits at K=3 gives p >= 0.05. CI checks that the
file is the one this script writes."""
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAME = "first K re-judged"


def wilson(h, n, z=1.959964):
    p = h / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    w = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - w), min(1.0, c + w)


def mcnemar_p(a, b):
    """Exact two-sided p for paired 0/1 lists: binomial test on the PRs where only one of the two found the bug."""
    x = sum(1 for i, j in zip(a, b) if i and not j)
    y = sum(1 for i, j in zip(a, b) if j and not i)
    n = x + y
    if n == 0:
        return 1.0
    k = min(x, y)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def hits(rows, cols):
    """Hits per PR. With several runs, the mean of the runs for each PR."""
    return [sum(int(r[c]) for c in cols) / len(cols) for r in rows]


def main():
    with open(ROOT / "method/data/set4-experiments.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    n = len(rows)
    cards = [json.loads(p.read_text()) for p in sorted((ROOT / "candidates").glob("*/card.json"))]
    ranked = [c for c in cards if c["judging"] == SAME]
    for c in cards:
        c["h"] = {k: hits(rows, cols) for k, cols in c["rows"].items()}
        c["s"] = {k: sum(v) for k, v in c["h"].items()}
    ranked.sort(key=lambda c: (-c["s"]["k3"], c["usd_per_pr"]))
    lead = ranked[0]
    out = ["# Leaderboard", "",
           "<!-- Written by tools/leaderboard.py from candidates/*/card.json and method/data/set4-experiments.csv. Do not edit. -->", "",
           f"Target: n8n, set 4, {n} merged PRs that each caused a bug that a later PR fixed. Seen data: the designs were",
           "changed while these results were known, so this board is for exploring, not a final ranking. One frozen model judge",
           "(claude-opus-5-5) decided whether an alert names the bug. No human check yet. What the words mean:",
           "[BENCHMARK.md](BENCHMARK.md).", "",
           "## Ranked: one judge, graded the same way", "",
           "The judge saw only the first K alerts of each candidate. Recall at 3 alerts is the main measure.", "",
           "| Group | Candidate | Design | Found at 1 alert | Found at 3 alerts (95% interval) | Found at 7 alerts | $ per PR | Paired test against the one with most found, at 3 alerts |",
           "|---|---|---|---|---|---|---|---|"]
    for c in ranked:
        lo, hi = wilson(c["s"]["k3"], n)
        p = mcnemar_p(c["h"]["k3"], lead["h"]["k3"]) if c is not lead else None
        grp = "top" if p is None or p >= 0.05 else "lower"
        k1 = f'{c["s"]["k1"]:g}' if "k1" in c["s"] else "-"
        out.append(f'| {grp} | [{c["name"]}](../candidates/{c["id"]}/card.json) | {c["design"]} | {k1} | '
                   f'{c["s"]["k3"]:g} of {n} ({lo:.0%} to {hi:.0%}) | {c["s"]["k7"]:g} | {c["usd_per_pr"]:.2f} | '
                   + ("most found" if p is None else f"p = {p:.2f}") + " |")
    top = sum(1 for c in ranked if c is lead or mcnemar_p(c["h"]["k3"], lead["h"]["k3"]) >= 0.05)
    out += ["", f"{top} of {len(ranked)} ranked candidates are in the top group: the test finds no difference between them. "
            f"With {n} PRs, only large gaps can show.", "",
            "## Not ranked: measured another way", "",
            "These candidates were graded with other judge settings, so their numbers do not compare directly with the table above.", "",
            "| Candidate | Design | Found at 3 alerts | Found at 7 alerts | $ per PR | Runs | How it was judged |",
            "|---|---|---|---|---|---|---|"]
    for c in sorted((c for c in cards if c["judging"] != SAME), key=lambda c: c["id"]):
        out.append(f'| [{c["name"]}](../candidates/{c["id"]}/card.json) | {c["design"]} | {c["s"]["k3"]:g} | {c["s"]["k7"]:g} | '
                   f'{c["usd_per_pr"]:.2f} | {c["runs"]} | {c["judging"]} |')
    out += ["", "With 2 runs, the numbers are the mean of the runs. The experiments behind each row: [EXPERIMENTS.md](EXPERIMENTS.md).", ""]
    (ROOT / "docs/LEADERBOARD.md").write_text("\n".join(out))


if __name__ == "__main__":
    main()
