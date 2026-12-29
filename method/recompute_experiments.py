"""Recompute the experiment numbers of docs/EXPERIMENTS.md from method/data/set4-experiments.csv.

Usage: python3 method/recompute_experiments.py
One row per set-4 PR. A cell is 1 (hit: the frozen judge gave grade 2), 0 (no hit) or empty (the PR was not in this
experiment). Python standard library only. Nothing here calls a model."""
import csv
import math
from pathlib import Path

ROWS = Path(__file__).resolve().parent / "data" / "set4-experiments.csv"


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



def never_found(rows):
    """PRs that no run of any design found at any K. The all-alert hits of set4-rows.csv count too."""
    cols = [c for c in rows[0] if c not in ("pr", "ticket_probe_grade", "ticket_leak")]
    with open(ROWS.parent / "set4-rows.csv", newline="") as f:
        found = {r["pr"] for r in csv.DictReader(f) if r["v4_hit"] == "1" or r["plain_hit_all"] == "1"}
    return sorted((r["pr"] for r in rows if r["pr"] not in found and not any(r[c] == "1" for c in cols)), key=int)


def main():
    rows = load()
    print(f"{len(rows)} PRs")
    for name, cols in [("v4, re-judged", ("v4_k1", "v4_k3", "v4_k7")),
                       ("plain agent, re-judged", ("plain_k1", "plain_k3", "plain_k7")),
                       ("vote of 3 plain runs (E3)", ("e3_k1", "e3_k3", "e3_k7")),
                       ("vote of 7 single runs (E7)", ("e7_k1", "e7_k3", "e7_k7"))]:
        print(f"{name}: K=1 {hits(rows, cols[0])}, K=3 {hits(rows, cols[1])}, K=7 {hits(rows, cols[2])}")
    for k in (1, 3, 7):
        t, p = paired(rows, f"v4_k{k}", f"plain_k{k}")
        print(f"v4 against plain at K={k}: both {t[0]}, only v4 {t[1]}, only plain {t[2]}, neither {t[3]}, p = {p:.3f}")
    for run in ("b1", "b2", "p51", "p52", "td1", "td2"):
        print(f"pilot run {run}: K=7 {hits(rows, run + '_k7')}")
    for o in ("order_voter_k3", "order_ranker1_k3", "order_ranker2_k3", "order_voter_ranker_k3"):
        print(f"{o}: {hits(rows, o)}")
    print(f"ticket leaks: {hits(rows, 'ticket_leak')}")
    print(f"ticket test (10 PRs): control K=7 {hits(rows, 'p1_control_k7')}, ticket K=7 {hits(rows, 'p1_ticket_k7')}")
    nf = never_found(rows)
    print(f"no run of any design found {len(nf)} of {len(rows)} bugs")


if __name__ == "__main__":
    main()
