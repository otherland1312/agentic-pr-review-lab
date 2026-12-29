"""Recompute the set 4 numbers of the README results table from method/data/set4-rows.csv.

Usage: python3 method/recompute_set4.py        ($0, standard library only, no network)

Each row is one bug PR of set 4. A hit is judge grade 2 (the alert names the known bug).
v4 counts all its alerts. The plain agent counts its first K alerts, K = ceil(mean v4 alerts per PR).
Costs are API list-price USD per PR for the reviewer run, without the judge."""
import csv
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROWS = os.path.join(HERE, "data", "set4-rows.csv")


def load(path=ROWS):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def binom_cdf(k, n, p):
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))


def _solve(f, lo=0.0, hi=1.0):
    # f is increasing in p on [lo, hi]; return the root by bisection
    for _ in range(200):
        mid = (lo + hi) / 2
        if f(mid) < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def clopper_pearson(k, n, alpha=0.05):
    lo = 0.0 if k == 0 else _solve(lambda p: (1 - binom_cdf(k - 1, n, p)) - alpha / 2)
    hi = 1.0 if k == n else _solve(lambda p: alpha / 2 - binom_cdf(k, n, p))
    return lo, hi


def mcnemar_exact(b, c):
    n = b + c
    return min(1.0, 2 * binom_cdf(min(b, c), n, 0.5)) if n else 1.0


def compute(rows):
    n = len(rows)
    v4 = [r["v4_hit"] == "1" for r in rows]
    pl = [r["plain_hit_first7"] == "1" for r in rows]
    pl_all = [r["plain_hit_all"] == "1" for r in rows]
    v4_alerts = [int(r["v4_alerts"]) for r in rows]
    both = sum(a and b for a, b in zip(v4, pl))
    only_v4 = sum(a and not b for a, b in zip(v4, pl))
    only_pl = sum(b and not a for a, b in zip(v4, pl))
    return {
        "n": n,
        "K": max(1, min(10, math.ceil(sum(v4_alerts) / n))),
        "v4_hits": sum(v4),
        "v4_cp95": clopper_pearson(sum(v4), n),
        "plain_hits_first_K": sum(pl),
        "plain_hits_all": sum(pl_all),
        "plain_cp95": clopper_pearson(sum(pl), n),
        "paired_both_onlyv4_onlyplain_neither": (both, only_v4, only_pl, n - both - only_v4 - only_pl),
        "mcnemar_exact_p": mcnemar_exact(only_v4, only_pl),
        "v4_alerts_per_pr": sum(v4_alerts) / n,
        "plain_alerts_per_pr": sum(int(r["plain_alerts"]) for r in rows) / n,
        "v4_usd_per_pr": sum(float(r["v4_usd"]) for r in rows) / n,
        "plain_usd_per_pr": sum(float(r["plain_usd"]) for r in rows) / n,
        "plain_void_audit_fault": [r["pr"] for r in rows if r["plain_void_audit_fault"] == "1"],
    }


def main():
    r = compute(load())
    n = r["n"]
    pct = lambda lo_hi: f"{lo_hi[0] * 100:.0f}-{lo_hi[1] * 100:.0f} %"
    print(f"Reviewer v4, set 4, all its alerts:  {r['v4_hits']} of {n} ({r['v4_hits'] / n * 100:.0f} %), 95 % interval (Clopper-Pearson) {pct(r['v4_cp95'])}")
    print(f"Plain agent, set 4:  {r['plain_hits_first_K']} of {n} ({r['plain_hits_first_K'] / n * 100:.0f} %) "
          f"in its first K = {r['K']} alerts, 95 % interval {pct(r['plain_cp95'])}; all alerts: {r['plain_hits_all']}")
    print("Same PRs, both / only v4 / only plain agent / neither: %d / %d / %d / %d"
          % r["paired_both_onlyv4_onlyplain_neither"] + f", exact McNemar p = {r['mcnemar_exact_p']:.3f}")
    print(f"Alerts per PR: v4 {r['v4_alerts_per_pr']:.1f}, plain agent {r['plain_alerts_per_pr']:.1f}")
    print(f"List-price USD per PR: v4 {r['v4_usd_per_pr']:.2f}, plain agent {r['plain_usd_per_pr']:.2f}")
    print(f"Plain-agent runs voided by the audit fault: {', '.join(r['plain_void_audit_fault'])}")


if __name__ == "__main__":
    main()
