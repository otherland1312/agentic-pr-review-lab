# Freeze records

## What a freeze record is

Before a paid run, we write a freeze record. The record gives the sha256 hash of each file that controls the run: plans, code, prompts, seeds and PR sets. After the freeze, these files must not change. If a crash fix is necessary, we add an amendment with the new hash and the date.

This folder holds a public copy of each record. Each JSON file gives:

- `record`, `date`, `status` and `purpose`.
- `files`: one row for each frozen file, with `private_path` (the path in our private work folder), `sha256` and `state`.
- Counts, seeds and decision values, where they are safe to publish.

The `state` of a file row has one of these values:

| State | Meaning |
|---|---|
| `published` | The file in this repo at `lab_path` has the frozen hash. `verify.py` checks it. |
| `published with edits (private paths replaced), so the hash is different` | The file in this repo is a copy with private folder paths replaced by `PROJECT_ROOT`. Some copies also have small text changes in comments. The private original still has the frozen hash. `verify.py` does not check these rows. |
| `private file, not published` | The file is not in this repo. The hash lets us show the file later without a change. |

## What a record proves

If a file in this repo has the hash in a record, the file did not change after the record was written. For a published file, you can check this yourself with `verify.py`.

## What a record does not prove

- The dates in the records are our own records. No third party signed them. The first external timestamp is the date of the public commit that adds a record to this repo.
- A record does not show that the run itself was correct. It shows only that the frozen inputs did not change.
- For a private file, you cannot check the hash until we publish the file.

## What we removed

The public copies do not contain host paths, user names, credentials, or the names of closed files (for example, files that hold answer keys). We removed the PR numbers of sets that are not run yet. For set 5 we publish only the hash of `SET.json` and the PR count. The field `source_record_sha256` is the hash of the full private record. It lets us show later that the private record did not change.

## Records

"Identical" counts files in this repo with the frozen hash. "Edited" counts copies with private paths replaced.

| Record | Date | Status | Purpose | Files | Identical | Edited |
|---|---|---|---|---|---|---|
| [l3v4](l3v4.json) | 2026-10-31 10:24 | frozen | l3v4 reviewer code, seeds, go/no-go rule and decision code, before the first paid call | 36 | 17 | 8 |
| [n24-amend](n24-amend.json) | 2026-11-01 14:35 | signed by the owner | Amendment to l3v4 for runs on Node 24: runtime files and image ids | 12 | 0 | 0 |
| [v4n24](v4n24.json) | 2026-11-12 10:40 | frozen | v4 reviewer run on Node 24: code, plan, 24 PRs, order and seed | 34 | 11 | 3 |
| [l3v5-prereg](l3v5-prereg.json) | 2026-11-12 20:38 | frozen | l3v5 test (knowledge base for the reviewer): code, design, prompt texts, decision rule and seeds | 9 | 2 | 0 |
| [newset4](newset4.json) | 2026-11-12 21:38 | frozen | Set 4 build code, plan and inputs; amendments add the set hashes (34 bug PRs) | 26 | 6 | 1 |
| [v4n4](v4n4.json) | 2026-11-17 09:26 | frozen | v4 and base1 reviewer runs on set 4: code, plan, 34 PRs, order and seed | 38 | 11 | 3 |
| [newset5](newset5.json) | 2026-12-21 23:38 | set frozen, not run yet | Set 5: hash of `SET.json` and PR count (131) only | 1 | 0 | 0 |
| [plan-v4n5](plan-v4n5.json) | 2026-12-22 | final, not frozen yet | Plan for the v4 run on set 5; hash of the final plan text | 1 | 0 | 0 |

The "Files" column counts the main file rows of each record. The newset4 record also has amendment rows, which are not in this count.

## How to check

```
python3 docs/freeze/verify.py
```

The script uses only the Python standard library. It prints one line for each published file and a total. Result at the time of writing: 47 match, 0 mismatch.
