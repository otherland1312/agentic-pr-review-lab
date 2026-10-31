"""Gate v4 (DESIGN-V4.md change 1): decide "is this fix a defect repair at all" BEFORE attribution.
A fix that is a feature, a design or copy change, a refactor, or a tooling/test-only change has no culprit PR. Such a
fix leaves the denominator as `not_a_fix` and gets no judge call. v3 files stay unchanged.
Two steps:
  1. rule (git only, $0): every changed file is tooling (CI, lint/format/test config, ignore files) or test.
     Lock files and dependency manifests are NOT tooling: a version pin can repair a real defect.
  2. model (one short call, no tools, no candidates): kind = defect_repair | feature | design_or_copy | refactor |
     tooling_or_test, with confidence. The fix leaves the denominator only at confidence high and kind != defect_repair.
     Any doubt keeps the fix in the attribution path (the gate can only remove clear non-fixes).
    python3 gate_v4.py --dry <fix_sha>      print the rule result and the prompt for one fix commit ($0)"""
import json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import re as _re
from harness import git, load_meta
import judge_v3 as J   # TEST regex and extract(); importing it does not change any v3 file

TOOLING = re.compile(r'(^\.github/|(^|/)\.gitignore$|(^|/)\.npmignore$|(^|/)\.prettier|(^|/)\.eslintrc|(^|/)eslint\.config\.|'
                     r'(^|/)biome\.jsonc?$|(^|/)turbo\.json$|(^|/)(vitest|jest|playwright)\.config\.|(^|/)tsconfig[^/]*\.json$|'
                     r'(^|/)\.changeset/|(^|/)lefthook\.yml$|(^|/)renovate\.json$)')
KINDS = ('defect_repair', 'feature', 'design_or_copy', 'refactor', 'tooling_or_test')

SYSTEM = """You classify one merged change in the n8n monorepo (TypeScript/Vue workflow-automation platform).
Question: does this change REPAIR A DEFECT, that is, behaviour that was wrong compared with what the code was meant to do
(a crash, wrong output, wrong state, lost data, a broken UI state, a security or permission gap, a wrong message that
misleads the user)? The title prefix "fix" alone is NOT evidence: teams use it for many changes.
Kinds:
- defect_repair: the old behaviour was wrong and the change makes it right.
- feature: adds a capability or option that did not exist; the old behaviour was correct for what it was built to do.
- design_or_copy: changes layout, styling, wording, labels, names or icons where the old version worked as designed.
- refactor: changes structure, dependencies or deprecated APIs with no change of visible behaviour.
- tooling_or_test: changes only build, CI, lint, test, eval fixtures or developer tooling.
Wrong behaviour counts as a defect in every area, also in layout and visuals: if the old code did not do what its own
code, comments, tests or description say it should do, the kind is defect_repair.
If the old behaviour was intended when it was written and the change makes it do something new, the kind is feature.
Give confidence "high" only when the diff and the description both support the kind.
Final line ONLY JSON: {"kind": "<one kind>", "confidence": "high|medium|low", "reason": "<one sentence>"}"""


def changed(sha):
    return git('show', '--name-only', '--format=', sha).split()


def rule(sha):
    """-> 'tooling_or_test' when every changed file is tooling or test (no model call needed), else None"""
    files = changed(sha)
    if files and all(TOOLING.search(f) or J.TEST.search(f) for f in files):
        return 'tooling_or_test'
    return None


REFS = _re.compile(r'(https?://github\.com/n8n-io/n8n/(pull|issues)/\d+)|#\d{3,6}|\b(PR|pr|pull request)\s+\d{4,6}\b')


def strip_refs(text):
    """gate text: remove PR/issue references ONLY. No sentence is dropped (unlike harness.strip_text, which drops causal
    sentences for the attribution stages): words like 'broke', 'since' or 'caused' help to see if a change is a repair."""
    return REFS.sub('#…', text or '')


def prompt(fix, sha, parent):
    meta = load_meta().get(fix, {})
    text = strip_refs(f"{git('log', '-1', '--format=%s', sha).strip()}\n{(meta.get('body') or '')[:2000]}")
    files = changed(sha)
    code = [f for f in files if not J.TEST.search(f)] or files
    tests = [f for f in files if J.TEST.search(f) and f not in code]
    diff = git('diff', '-U3', '-w', parent, sha, '--', *code)[:9000]
    tdiff = git('diff', '-U2', parent, sha, '--', *tests)[:2000] if tests else ''
    return f"# Change\n{text}\n\n## Diff\n```diff\n{diff}\n```\n" + (f"\n## Test diff\n```diff\n{tdiff}\n```\n" if tdiff else '')


def parse(raw):
    obj = J.extract(raw or '', 'kind')
    if not obj or obj.get('kind') not in KINDS:
        return None
    return {'kind': obj['kind'], 'confidence': obj.get('confidence'), 'reason': (obj.get('reason') or '')[:300]}


def not_a_fix(g):
    """the gate removes a fix only on a clear, high-confidence non-defect verdict (or the tooling rule)"""
    if not g:
        return False
    if g.get('rule'):
        return True
    return g.get('kind') in KINDS[1:] and g.get('confidence') == 'high'


def call(text):
    """PAID: one model call through the subscription CLI (never with an API key). Not used by --dry or tests."""
    if any(k.startswith('ANTHROPIC') for k in os.environ):
        raise SystemExit('ANTHROPIC_* env var set: subscription only, stop')
    os.makedirs('/tmp/llm-worker-empty', exist_ok=True)
    p = subprocess.run(['claude', '-p', '--model', 'claude-sonnet-5-5', '--effort', 'low', '--tools', '',
                        '--strict-mcp-config', '--setting-sources', '', '--no-session-persistence',
                        '--system-prompt', SYSTEM, '--output-format', 'json'],
                       input=text, capture_output=True, text=True, cwd='/tmp/llm-worker-empty', timeout=600)
    try:
        r = json.loads(p.stdout)
    except Exception:
        return None, 0.0, ''
    raw = r.get('result', '') or ''
    return parse(raw), r.get('total_cost_usd', 0) or 0, raw


def gate(fix, sha, parent):
    """PAID unless the rule decides. -> row for results-v4gate-<set>.jsonl"""
    r = rule(sha)
    if r:
        return {'fix': fix, 'kind': r, 'confidence': 'high', 'rule': True, 'usd': 0}
    out, usd, raw = call(prompt(fix, sha, parent))
    if not out:
        return {'fix': fix, 'kind': None, 'note': 'unparsed', 'usd': usd, 'raw': raw[-1500:]}
    return dict(out, fix=fix, rule=False, usd=usd)


if __name__ == '__main__':
    if '--dry' in sys.argv:
        sha = sys.argv[sys.argv.index('--dry') + 1]
        parent = git('rev-parse', sha + '^1').strip()
        print('rule:', rule(sha))
        t = prompt('dry', sha, parent)
        print(f'prompt chars: {len(t)} (system {len(SYSTEM)})\n' + t[:3000])
