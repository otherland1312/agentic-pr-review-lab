"""The quick checks: a few seconds, standard library only, no network. Usage: python3 tools/check.py

Links and headings exist, files can be read, the README has the numbers of the data, the frozen hashes match.
Node and bash are used when they are installed. CI has both. Exit code 1 if a check fails."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import xml.dom.minidom
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "method"), str(ROOT / "tools")]
sys.dont_write_bytecode = True
import notes  # noqa: E402
import recompute_set4 as set4  # noqa: E402


def files(*patterns):
    out = subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard", "-z", "--", *patterns], cwd=ROOT, text=True)
    return [ROOT / p for p in out.split("\0") if p and (ROOT / p).is_file()]


def anchors(page):
    """The heading anchors as GitHub makes them."""
    text = re.sub(r"(?ms)^```.*?^```", "", page.read_text())
    seen, out = {}, set()
    for h in re.findall(r"(?m)^#+ +(.*)", text):
        h = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", h)
        s = re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-")
        out.add(f"{s}-{seen[s]}" if s in seen else s)
        seen[s] = seen.get(s, 0) + 1
    return out


def links():
    for page in files("*.md"):
        text = page.read_text()
        for link in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'src="([^"]+)"', text):
            if re.match(r"https?:|mailto:|\.\./\.\./(actions|releases)", link):
                continue
            path, _, anchor = link.partition("#")
            target = Path(os.path.normpath(page.parent / path)) if path else page
            if not target.exists():
                yield f"{page.relative_to(ROOT)}: {link} does not exist"
            elif anchor and target.suffix == ".md" and anchor not in anchors(target):
                yield f"{page.relative_to(ROOT)}: {link} has no such heading"


def readable():
    for pattern, read in (("*.py", ast.parse), ("*.json", json.loads), ("*.svg", xml.dom.minidom.parseString)):
        for f in files(pattern):
            try:
                read(f.read_text())
            except Exception as e:
                yield f"{f.relative_to(ROOT)}: {e}"
    for pattern, command in (("*.mjs", ["node", "--check"]), ("*.sh", ["bash", "-n"])):
        if not shutil.which(command[0]):
            print(f"      {command[0]} is not installed: {pattern} not checked")
            continue
        for f in files(pattern):
            p = subprocess.run([*command, str(f)], capture_output=True, text=True)
            if p.returncode:
                yield f"{f.relative_to(ROOT)}: {p.stderr.strip()}"


def numbers():
    """The main result in the README is what the rows of set 4 give."""
    rows = set4.load()
    n = len(rows)
    v4 = [r["v4_hit"] == "1" for r in rows]
    plain = [r["plain_hit_first7"] == "1" for r in rows]
    pair = [sum(a == x and b == y for a, b in zip(v4, plain)) for x, y in ((1, 1), (1, 0), (0, 1), (0, 0))]
    p = set4.mcnemar_exact(pair[1], pair[2])

    def usd(column):
        return sum(float(r[column]) for r in rows) / n

    readme = (ROOT / "README.md").read_text()
    for want in (f"{sum(v4)} of {n} ({sum(v4) / n:.0%})".replace("%", " %"),
                 f"{sum(plain)} of {n} ({sum(plain) / n:.0%})".replace("%", " %"),
                 f"{' / '.join(map(str, pair))} (p = {p:.3f})",
                 f"v4 ${usd('v4_usd'):.2f}, plain agent ${usd('plain_usd'):.2f}"):
        if want not in readme:
            yield f"README.md does not have \"{want}\", which the rows of set 4 give"


def site_table():
    """The table on the start page has the same lines as the chart: the lines of designs.csv judged the same way."""
    import csv
    import chart_designs
    with open(ROOT / "method/data/designs.csv", newline="") as f:
        want = sorted((r["design"], r["k3"], r["k7"], f"{float(r['usd_per_pr']):.2f}")
                      for r in csv.DictReader(f) if r["judging"] == chart_designs.SAME)
    html = (ROOT / "docs/site/index.html").read_text()
    got = sorted(tuple(re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row))
                 for row in re.findall(r"<tr>(.*?)</tr>", html.split("<tbody>", 1)[-1].split("</tbody>", 1)[0]))
    if got != want:
        yield f"docs/site/index.html: the table {got} is not the chart lines of designs.csv {want}"


def frozen():
    p = subprocess.run([sys.executable, str(ROOT / "docs/freeze/verify.py")], capture_output=True, text=True)
    if p.returncode:
        yield "\n".join(x for x in p.stdout.splitlines() if "MATCH " not in x or "MISMATCH" in x) + p.stderr


def changes():
    found = notes.versions()
    if not found:
        yield "CHANGES.md has no version"
    if found != sorted(found, key=notes.number, reverse=True):
        yield "CHANGES.md: the newest version must be first"


def main():
    bad = False
    for name, check in (("links and headings", links), ("files can be read", readable), ("numbers in the README", numbers),
                        ("start page table", site_table),
                        ("frozen hashes", frozen), ("list of changes", changes)):
        problems = list(check())
        print("WRONG" if problems else "ok   ", name)
        for p in problems:
            print("     ", p)
        bad = bad or bool(problems)
    sys.exit(bad)


if __name__ == "__main__":
    main()
