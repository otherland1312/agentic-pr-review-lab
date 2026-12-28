"""The text of a release, from CHANGES.md. Usage: python3 tools/notes.py v0.1.0

The tag must be the newest version in CHANGES.md. Else it stops, and there is no release."""
import re
import sys
from pathlib import Path

CHANGES = Path(__file__).resolve().parents[1] / "CHANGES.md"
HEAD = r"(?m)^## (\d+\.\d+\.\d+), .*\n"


def number(version):
    return tuple(int(x) for x in version.split("."))


def versions():
    return re.findall(HEAD, CHANGES.read_text())


def main():
    tag = sys.argv[1]
    parts = re.split(HEAD, CHANGES.read_text())
    if len(parts) < 3 or tag != f"v{parts[1]}":
        sys.exit(f"the newest version in CHANGES.md is not {tag}")
    print(parts[2].strip())


if __name__ == "__main__":
    main()
