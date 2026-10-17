"""Evaluation sets (PR id lists). The sets are not published in this repo.
The code reads them from a JSON file. Give its path in the env var SETS_FILE. Format:
    {"blocks_table": {"1": [["<bug pr>", ...], ["<clean pr>", ...]], ...},   # blocks.py, ITER validation blocks 1-8
     "slice": ["<pr>", ...]}                                                  # run_step5.py / score_step5.py, slice PRs"""
import json, os


def load():
    p = os.environ.get('SETS_FILE')
    if not p or not os.path.exists(p):
        raise SystemExit('evaluation sets are not published: set SETS_FILE to the path of the sets JSON file')
    return json.load(open(p))


def blocks_table():
    return {int(k): (list(b), list(c)) for k, (b, c) in load()['blocks_table'].items()}


def slice_prs():
    return tuple(load()['slice'])
