"""Write review/DETECT-HASHES.json (F2 material; IMPROVE-DECISION section 3 F2, DETECT-DECISION 2.7 item 3). $0.
Run again after any approved change (for example m4-decision.json after the operator's M4 command), then re-run check_l2a.sh.
    python3 detect_hashes.py"""
import hashlib, json, os, time
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
ROOT = os.environ.get('PROJECT_ROOT', '<PROJECT_ROOT>') + '/research/2026-10-04-phase2/v3/'


def tree_sha(d):
    """D9: one sha256 over a directory tree (sorted relative paths + file sha256)."""
    h = hashlib.sha256()
    for dp, dn, fn in sorted(os.walk(d)):
        dn.sort()
        for f in sorted(fn):
            p = os.path.join(dp, f)
            h.update(os.path.relpath(p, d).encode() + b'\0' + hashlib.sha256(open(p, 'rb').read()).digest())
    return h.hexdigest()


def main():
    FILES = ['prompts_l2a.py', 'run_detect.py', 'mutate.py', 'peer_sites.py', 'm4_turncheck.py', 'leakcheck_detect.py', 'check_l2a.sh',
             'detect_hashes.py', 'review/DETECT-PREREG.md', 'review/M4-DECISION.md', 'm4-decision.json', 'detect-plan.json',
             'detect-draw.json', 'detect-noise.json', 'detect-leakcheck.json', 'detect-predraw-hashes.json', 'review/L2A-PROMPT-DELTA.txt',
             'judge_detect.py', 'fa_guard.py', '../reviewer-eval/reviewers/mas_exec_detect.py', 'detect-tags-strict.json', 'tests_detect.py']
    out = {'date': time.strftime('%F %T'), 'status': 'F2 FROZEN 2026-10-12 (step 2 signed off by coordinator: STEP2-REV-*, STEP2-FIX-REPORT, STEP2-FIXLEAK)',
           'files': {f'mas-exec/{f}': hashlib.sha256(open(HERE + f, 'rb').read()).hexdigest() for f in FILES if os.path.exists(HERE + f)},
           'missing': [f for f in FILES if not os.path.exists(HERE + f)]}
    draw = json.load(open(HERE + 'detect-draw.json'))
    ids = [m['id'] for m in draw['mutants']] + [g['pr'] for g in draw['guard']]
    out['s0_trees'] = {f'mas-exec/{d}/{i}/pub': tree_sha(f'{HERE}{d}/{i}/pub') for d in ('out-s0-detect', 'out-s0-detect-l2a') for i in ids
                       if os.path.isdir(f'{HERE}{d}/{i}/pub')}
    json.dump(out, open(HERE + 'review/DETECT-HASHES.json', 'w'), indent=1)
    print(json.dumps({'n': len(out['files']), 'n_s0_trees': len(out['s0_trees']), 'missing': out['missing']}))


if __name__ == '__main__':
    main()
