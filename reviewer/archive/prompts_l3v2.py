"""l3.2 prompt texts (DESIGN-L3V2.md). New file 2026-10-27. It changes no frozen file.
It is prompts_l3v1 plus one line for repeated runs (C1): run k >= 2 gets a seeded file order. Run 1 and K = 1 get the
l3.1 text without any change. The C2 dossier section has a code-written header only (no rule text).
Overfit rule (as prompts_l3): no PR, file, API, value or identifier of a known bug."""
import json

import prompts_l3v1 as _V1
from prompts_l3v1 import *   # noqa: F401,F403  (all l3.1 texts and helpers)
from prompts_l3v1 import CLASS_NAMES, UI_CLASSES   # noqa: F401

VERSION = 'l3.2'
ORDER_TEXT = """FILE ORDER (run {k}): read the changed files in this order. The order is random; it does not rank the files.
{files}"""
C2_HEAD = '## Callers and callees of changed exported symbols (code-computed; windows, not whole files)'
C2_NOTE = ('Code took these windows from /repo: up to {nc} call sites and {nd} callee definitions per changed exported '
           'symbol. They are context, not findings.')


def parse_v2(extra):
    """Splits the job's lens slot into (l3.1 slot, run k, file order). l3.2 parts: 'R:<k>' and 'O:<file>\\t<file>...'."""
    keep, k, order = [], 1, []
    for part in str(extra or '').split('|'):
        if part.startswith('R:'):
            k = int(part[2:])
        elif part.startswith('O:'):
            order = [f for f in part[2:].split('\t') if f]
        elif part:
            keep.append(part)
    return ('|'.join(keep) or None), k, order


def gen_prompt(role, lens=None, slice_files=None):
    rest, k, order = parse_v2(lens)
    t = _V1.gen_prompt(role, rest, slice_files)
    if k >= 2 and order:
        head, tail = t.rsplit('\n\nStart with ', 1)
        t = head + '\n\n' + ORDER_TEXT.format(k=k, files='\n'.join(f'- {f}' for f in order)) + '\n\nStart with ' + tail
    return t


def all_texts():
    base = json.loads(_V1.all_texts())
    base.update({'VERSION': VERSION, 'ORDER_TEXT': ORDER_TEXT, 'C2_HEAD': C2_HEAD, 'C2_NOTE': C2_NOTE})
    return json.dumps(base, sort_keys=True)
