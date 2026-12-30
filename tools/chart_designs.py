"""Draw docs/img/designs.svg from method/data/designs.csv. Usage: python3 tools/chart_designs.py

A dot chart: one row per reviewer design, bugs found of 34 at the first 3 alerts (open ring) and the first 7 alerts
(filled dot), and the cost per PR at API list price. Light and dark colours come from the reader's system setting.
Only the rows that a judge graded the same way (it saw only the first K alerts) go into the chart. The other rows of
designs.csv were measured differently, so docs/EXPERIMENTS.md gives them in their own cards."""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
W, LEFT, X0, X1, TOP, ROW = 900, 300, 300, 700, 104, 34
SAME = "first K re-judged"  # the judging method of the rows in the chart
SCALE = 20  # bugs on the axis


def x(v):
    return X0 + (X1 - X0) * v / SCALE


def main():
    with open(ROOT / "method/data/designs.csv", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["judging"] == SAME]
    rows.sort(key=lambda r: float(r["usd_per_pr"]))
    h = TOP + ROW * len(rows) + 70
    desc = ". ".join(f"{r['design']}: {r['k3']} of 34 at 3 alerts, {r['k7']} at 7 alerts, ${r['usd_per_pr']} per PR"
                     for r in rows)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" role="img" aria-labelledby="t d">',
         '<title id="t">Bugs found by each reviewer design, and cost per PR</title>',
         f'<desc id="d">Set 4, 34 PRs with an escaped bug, one model judge that saw only the first 3 or 7 alerts of each design. {desc}. '
         'No difference between the designs is shown: with 34 PRs, only large gaps can show.</desc>',
         '<style>text{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}.t{font-size:17px;font-weight:600}'
         '.h{font-size:13px;font-weight:600}.l{font-size:13px}.s{font-size:12px}.m{font-size:11px}'
         '.bg{fill:#fcfcfb}text{fill:#0b0b0b}.s{fill:#52514e}.m{fill:#6b6a65}.g{stroke:#e1e0d9;stroke-width:1}.ax{stroke:#c3c2b7;stroke-width:1}'
         '.span{stroke:#2a78d6;stroke-width:2;stroke-linecap:round}.k7{fill:#2a78d6;stroke:#fcfcfb;stroke-width:2}.k3{fill:#fcfcfb;stroke:#2a78d6;stroke-width:2}'
         '@media (prefers-color-scheme: dark){.bg{fill:#1a1a19}text{fill:#f0efec}.s{fill:#c3c2b7}.m{fill:#a9a79f}.g{stroke:#2c2c2a}.ax{stroke:#383835}'
         '.span{stroke:#3987e5}.k7{fill:#3987e5;stroke:#1a1a19}.k3{fill:#1a1a19;stroke:#3987e5}}</style>',
         f'<rect width="{W}" height="{h}" class="bg" rx="12"/>',
         '<text class="t" x="20" y="32">Bugs found of 34, at the first 3 and the first 7 alerts</text>',
         '<text class="s" x="20" y="54">Set 4: 34 merged PRs, each with a bug that a later PR fixed. One frozen model judge saw only the first 3 or 7 alerts. No human check yet.</text>',
         f'<circle class="k3" cx="{X0 + 6}" cy="80" r="6"/><text class="s" x="{X0 + 18}" y="84">first 3 alerts</text>',
         f'<circle class="k7" cx="{X0 + 128}" cy="80" r="6"/><text class="s" x="{X0 + 140}" y="84">first 7 alerts</text>',
         f'<circle class="k7" cx="{X0 + 250}" cy="80" r="6"/><circle class="k3" cx="{X0 + 250}" cy="80" r="3"/>'
         f'<text class="s" x="{X0 + 262}" y="84">same at 3 and 7</text>',
         f'<text class="h" x="{W - 20}" y="84" text-anchor="end">$ per PR</text>']
    yb = TOP + ROW * len(rows) - 10
    for v in range(0, SCALE + 1, 5):
        o.append(f'<line class="g" x1="{x(v):.1f}" y1="{TOP - 6}" x2="{x(v):.1f}" y2="{yb}"/>')
        o.append(f'<text class="m" x="{x(v):.1f}" y="{yb + 16}" text-anchor="middle">{v}</text>')
    o.append(f'<text class="m" x="{X0}" y="{yb + 34}">bugs found (of 34)</text>')
    for i, r in enumerate(rows):
        y = TOP + ROW * i + 8
        k3, k7 = int(r["k3"]), int(r["k7"])
        name = r["design"]
        o.append(f'<text class="l" x="20" y="{y + 4}">{name}</text>')
        if k7 != k3:
            o.append(f'<line class="span" x1="{x(k3):.1f}" y1="{y}" x2="{x(k7):.1f}" y2="{y}"/>')
        o.append(f'<circle class="k7" cx="{x(k7):.1f}" cy="{y}" r="6"/>')
        o.append(f'<circle class="k3" cx="{x(k3):.1f}" cy="{y}" r="{6 if k3 != k7 else 3}"/>')
        o.append(f'<text class="s" x="{x(max(k3, k7)) + 12:.1f}" y="{y + 4}">{k3} / {k7}</text>')
        o.append(f'<text class="l" x="{W - 20}" y="{y + 4}" text-anchor="end">{float(r["usd_per_pr"]):.2f}</text>')
    o.append(f'<text class="m" x="20" y="{h - 14}">Each design was judged once. Designs measured another way are in docs/EXPERIMENTS.md. '
             'Rows: method/data/designs.csv</text>')
    o.append('</svg>')
    (ROOT / "docs/img/designs.svg").write_text("\n".join(o) + "\n")


if __name__ == "__main__":
    main()
