"""Run the Code-node files locally, the way n8n's Python runner does.

    python3 -m unittest -v        # from n8n/code/

Each file is a function body that reads `_items` and returns a list of items.
The runner wraps it in a function; `run_node` does the same.
"""
import textwrap
import unittest
from pathlib import Path

HERE = Path(__file__).parent


def run_node(filename, *items):
    source = (HERE / filename).read_text()
    wrapped = "def _node(_items):\n" + textwrap.indent(source, "    ")
    scope = {}
    exec(compile(wrapped, filename, "exec"), scope)
    return [out["json"] for out in scope["_node"]([{"json": item} for item in items])]


# Trimmed copy: only the shared helper. The tests of the older pilot workflow are not part of this repo.
