"""Run all test modules of this repo. Usage: python3 run_tests.py

Without PROJECT_ROOT, modules that need private code or data are reported as SKIPPED with the reason.
With PROJECT_ROOT set to the full stack layout (docs/RUN.md), they run too.
Each module runs in its own folder and process. Exit code 1 if a module fails."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODULES = [
    ("n8n-workflows/code", "test_agent_pr_check"),
    ("n8n-workflows/code", "test_agent_pr_check_mas"),
    ("n8n-workflows/code", "test_agent_pr_check_l3v1"),
    ("n8n-workflows/code", "test_agent_pr_risk"),
    ("n8n-workflows/code", "test_bug_attribution"),
    ("n8n-workflows/attr-service", "test_attr_service"),
    ("reviewer", "tests_ticket"),
    ("reviewer", "tests_l3"),
    ("reviewer", "tests_l3v1"),
    ("attribution", "test_v4"),
    ("method", "test_set4_rows"),
    ("method", "test_experiments_rows"),
    ("cloud/runner", "test_labcloud"),
]
# These need private modules or data. Without PROJECT_ROOT they are reported as SKIPPED and not run.
# (They stay unchanged here, so their hashes match the freeze records.)
NEEDS_FULL_STACK = {"test_attr_service", "tests_l3", "tests_l3v1", "test_v4"}
RUN = """
import sys, unittest
sys.path.insert(0, '.')
try:
    suite = unittest.defaultTestLoader.loadTestsFromName(sys.argv[1])
except unittest.SkipTest as e:
    print('SKIPPED:', e)
    sys.exit(0)
r = unittest.TextTestRunner(verbosity=0, stream=sys.stderr).run(suite)
print('OK' if r.wasSuccessful() else 'FAILED', f'({r.testsRun} tests, {len(r.skipped)} skipped)')
sys.exit(0 if r.wasSuccessful() else 1)
"""


def main():
    bad = 0
    for folder, mod in MODULES:
        if mod in NEEDS_FULL_STACK and not os.environ.get("PROJECT_ROOT"):
            print(f"{folder}/{mod}: SKIPPED: needs private modules and data under PROJECT_ROOT (docs/RUN.md)")
            continue
        p = subprocess.run([sys.executable, "-c", RUN, mod], cwd=os.path.join(HERE, folder),
                           capture_output=True, text=True, timeout=900)
        line = (p.stdout.strip().splitlines() or ["FAILED (no output)"])[-1]
        if p.returncode:
            bad += 1
            line += "\n" + p.stderr[-1500:]
        print(f"{folder}/{mod}: {line}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
