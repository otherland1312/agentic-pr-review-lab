#!/usr/bin/env python3
"""Check the freeze records in this folder against the files in this repo.

For each file row with state "published", compute the sha256 of the file at
lab_path and compare it with the sha256 in the record.
Run from any folder: python3 docs/freeze/verify.py
Exit code 0: all published files match. Exit code 1: one or more do not match.
"""
import glob
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def rows(record):
    out = list(record.get('files', []))
    amendments = record.get('amendments')
    if isinstance(amendments, list):
        for a in amendments:
            out += a.get('files', [])
    return out


def main():
    ok = bad = other = 0
    for path in sorted(glob.glob(os.path.join(HERE, '*.json'))):
        record = json.load(open(path))
        for row in rows(record):
            if row.get('state') != 'published':
                other += 1
                continue
            target = os.path.join(ROOT, row['lab_path'])
            if not os.path.isfile(target):
                got = 'missing'
            else:
                got = hashlib.sha256(open(target, 'rb').read()).hexdigest()
            if got == row['sha256']:
                ok += 1
                print('MATCH    %-12s %s' % (record['record'], row['lab_path']))
            else:
                bad += 1
                print('MISMATCH %-12s %s (record %s, repo %s)'
                      % (record['record'], row['lab_path'], row['sha256'][:12], got[:12]))
    print('\n%d match, %d mismatch, %d not checkable here (edited copies and private files)' % (ok, bad, other))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
