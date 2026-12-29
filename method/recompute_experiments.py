"""Recompute the experiment numbers of docs/EXPERIMENTS.md from method/data/set4-experiments.csv.

Usage: python3 method/recompute_experiments.py
One row per set-4 PR. A hit cell is 1 (hit: the frozen judge gave grade 2), 0 (no hit) or empty (the PR was not in
this experiment). The column names are explained in method/data/README.md. Python standard library only. Nothing here
calls a model."""
import csv
import math
import re
from pathlib import Path

ROWS = Path(__file__).resolve().parent / "data" / "set4-experiments.csv"
HIT = re.compile(r"_k[137](_known)?$")   # hit columns. Other columns hold a grade or a count.


def load():
    with open(ROWS, newline="") as f:
        return list(csv.DictReader(f))


def hits(rows, col):
    return sum(1 for r in rows if r[col] == "1")


def mcnemar_exact(b, c):
    """Two-sided exact McNemar p from the two discordant counts."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, p)


def paired(rows, a, b):
    """(both, only a, only b, neither) and the exact McNemar p, over the rows where both cells are set."""
    rs = [r for r in rows if r[a] != "" and r[b] != ""]
    both = sum(1 for r in rs if r[a] == "1" and r[b] == "1")
    oa = sum(1 for r in rs if r[a] == "1" and r[b] != "1")
    ob = sum(1 for r in rs if r[a] != "1" and r[b] == "1")
    return (both, oa, ob, len(rs) - both - oa - ob), mcnemar_exact(oa, ob)


def power(n, disagree, gap, alpha=0.05):
    """Chance that the exact McNemar test gives p < alpha with the better arm ahead.
    Model: each of n PRs is discordant with probability `disagree`. A discordant PR goes to the better arm with
    probability q, so that the true gap in hit rate is disagree * (2q - 1). None if the gap needs q > 1."""
    q = (gap / disagree + 1) / 2
    if q > 1:
        return None
    total = 0.0
    for m in range(n + 1):
        pm = math.comb(n, m) * disagree ** m * (1 - disagree) ** (n - m)
        for b in range(m // 2 + 1, m + 1):
            if mcnemar_exact(b, m - b) < alpha:
                total += pm * math.comb(m, b) * q ** b * (1 - q) ** (m - b)
    return total


def never_found(rows):
    """PRs that no run of any design found at any K. The all-alert hits of set4-rows.csv count too."""
    cols = [c for c in rows[0] if HIT.search(c)]
    with open(ROWS.parent / "set4-rows.csv", newline="") as f:
        found = {r["pr"] for r in csv.DictReader(f) if r["v4_hit"] == "1" or r["plain_hit_all"] == "1"}
    return sorted((r["pr"] for r in rows if r["pr"] not in found and not any(r[c] == "1" for c in cols)), key=int)


def never_found_in_columns(rows):
    """The same, from the experiment columns alone (without the all-alert hits of set4-rows.csv)."""
    cols = [c for c in rows[0] if HIT.search(c)]
    return sorted((r["pr"] for r in rows if not any(r[c] == "1" for c in cols)), key=int)


def k3k7(rows, prefix, suffix=""):
    return ", ".join(f"K={k} {hits(rows, f'{prefix}_k{k}{suffix}')}" for k in (1, 3, 7))


def main():
    rows = load()
    n = len(rows)
    print(f"Set 4: {n} PRs. 'K=3 10' means: 10 bugs named in the first 3 alerts.\n")
    print("Card 5, one judge on the first K alerts:")
    print(f"  reviewer v4 (multi-agent): {k3k7(rows, 'v4')}")
    print(f"  one plain agent:           {k3k7(rows, 'plain')}")
    for k in (1, 3, 7):
        t, p = paired(rows, f"v4_k{k}", f"plain_k{k}")
        print(f"  v4 and plain agent at K={k}: both {t[0]}, only v4 {t[1]}, only plain {t[2]}, neither {t[3]}, p = {p:.3f}")
    print("\nPower with 34 PRs (exact McNemar, p < 0.05), if two designs disagree on 6 of 34 PRs as v4 and the plain agent did at K=3:")
    for gap in (0.10, 0.15):
        print(f"  a true gap of {gap:.0%} shows in {power(n, 6 / 34, gap):.0%} of tests".replace("%", " %"))
    print("  a larger gap is not possible with that much disagreement. With 12 of 34 PRs in disagreement:")
    for gap in (0.20, 0.30):
        print(f"  a true gap of {gap:.0%} shows in {power(n, 12 / 34, gap):.0%} of tests".replace("%", " %"))

    print("\nCard 3, single-agent pilot, K=7 (the judge saw all alerts, K from the position of the hit):")
    for name, a, b in (("plain agent rerun", "b1", "b2"), ("plain agent with v4 prompts", "p51", "p52"),
                       ("plain agent with a written ticket", "td1", "td2")):
        print(f"  {name}: run 1 {hits(rows, a + '_k7')}, run 2 {hits(rows, b + '_k7')}")

    print("\nCard 4, other orders of v4's alerts, K=3 (the judge saw the first 3 of the new order):")
    for name, c in (("plain agent as voter", "order_voter_k3"), ("model ranker, run 1", "order_ranker1_k3"),
                    ("model ranker, run 2", "order_ranker2_k3"), ("voter, ranker breaks ties", "order_voter_ranker_k3")):
        print(f"  {name}: {hits(rows, c)}")

    print(f"\nCard 6, tickets that leak the bug: {hits(rows, 'ticket_leak')} of {n}")
    print("\nCard 7, a written ticket for v4 (10 PRs):")
    print(f"  v4 as it is:      K=3 {hits(rows, 'p1_control_k3')}, K=7 {hits(rows, 'p1_control_k7')}")
    print(f"  v4 with a ticket: K=3 {hits(rows, 'p1_ticket_k3')}, K=7 {hits(rows, 'p1_ticket_k7')}")

    print("\nCard 8, votes of several runs (one judge on the first K alerts of the vote list):")
    print(f"  vote of 3 plain runs (E3):                   {k3k7(rows, 'e3')}")
    print(f"  vote of 7 runs of 3 single-agent designs (E7): {k3k7(rows, 'e7')}")
    t, p = paired(rows, "e3_k3", "plain_k3")
    print(f"  E3 and the best single plain run at K=3: both {t[0]}, only E3 {t[1]}, only plain {t[2]}, p = {p:.3f}")
    e2 = {tag: [hits(rows, f"{tag}_k{k}_known") for k in (1, 3, 7)] for tag in ("e2a", "e2b", "e2c")}
    for i, k in enumerate((1, 3, 7)):
        vals = [v[i] for v in e2.values()]
        print(f"  votes of 2 plain runs (3 pairs, known-alert count) at K={k}: mean {sum(vals) / 3:.1f}, range {min(vals)} to {max(vals)}")
    for arm in ("e3", "e7"):
        cl = [int(r[f"{arm}_clusters"]) for r in rows]
        shown = ", ".join(f"K={k} {sum(min(k, c) for c in cl) / n:.2f}" for k in (1, 3, 7))
        print(f"  {arm.upper()}: {sum(cl)} distinct alerts in all, alerts shown per PR: {shown}")

    nf, nfc = never_found(rows), never_found_in_columns(rows)
    print(f"\nNo run of any design found {len(nf)} of {n} bugs (all alerts of every run count).")
    extra = sorted(set(nfc) - set(nf), key=int)
    print(f"In the experiment columns alone it is {len(nfc)}: PR {', '.join(extra)} was found only at alert 12 of v4's first run.")


if __name__ == "__main__":
    main()
