"""Write the case file of the first GKE run: one public n8n bug fix and its own test, plus the kind demo.
Usage: python3 -I cloud/gke/make-first-case.py OUT.json

The n8n case: fix PR 43366 (merged 2026-11-10) repaired a bug that PR 41716 brought in. The test is the test file of the
fix itself, read from GitHub at the merge commit. It runs on the base of the fix ("old") and on the merge ("new").
Only public data: the test text is fetched at run time and is not stored in this repository."""
import json, os, sys, urllib.request

MERGE = '65ec56b5b2e40ad7159ac74b98c74182cc01e4ef'   # n8n-io/n8n PR 43366, merge commit
BASE = 'c11c7c7e711316ed17b7ede8292cb2f78336e6c5'    # its base
TEST = 'packages/cli/src/events/__tests__/telemetry-event-relay.test.ts'
HERE = os.path.dirname(os.path.abspath(__file__))

out = sys.argv[1]
test = urllib.request.urlopen(f'https://raw.githubusercontent.com/n8n-io/n8n/{MERGE}/{TEST}', timeout=30).read().decode()
demo = json.load(open(os.path.join(HERE, '..', 'kind', 'demo-cases.json')))['cases'][0]
n8n = {'id': 'n8n-43366', 'sides': ['old', 'new'],
       'sources': {'old': {'git_sha': BASE}, 'new': {'git_sha': MERGE}},
       'files': {TEST: test},
       'cmd': ('cd /repo/packages/cli && N8N_LOG_LEVEL=silent DB_TYPE=sqlite DB_SQLITE_POOL_SIZE=4 '
               f'./node_modules/.bin/vitest run {TEST.removeprefix("packages/cli/")}'),
       'repeats': 3, 'timeout': 900, 'disk': '40Gi',
       'expect': {'old': 'assertion', 'new': 'pass'}}
json.dump({'run_id': 'gke-first-' + __import__('datetime').datetime.now().strftime('%Y%m%d-%H%M'), 'cases': [demo, n8n]}, open(out, 'w'), indent=1)
print(out, len(test), 'bytes of test text')
