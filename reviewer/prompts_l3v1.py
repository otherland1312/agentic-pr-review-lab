"""l3.1 prompt texts (DESIGN-L3V1.md). New file 2026-10-26. It changes no frozen file.
It starts from prompts_l3 (frozen) and adds or replaces, in this module only:
  C1 spread rule: each idea names one bug CLASS; a repeat class in one agent is kept but proved last (not for GAP); each
     generator gets one CHARTER class (code assigns distinct charters per PR) to check; no forced charter idea.
  C2 lens INTENT and C3 lens UI-TEXT: texts verbatim from L3V1-CLEAN-TEXT.md (written without data access).
  C3 prover addendum for component tests (no stubs of changed components; "sibling" contract source).
Overfit rule (as prompts_l3): every rule names a general bug class or a general reasoning error. No PR, file, API, value or
identifier of a known bug.
"""
import json

import prompts_l3 as _B
from prompts_l3 import (MAX_IDEAS, MAX_IDEAS_SLICE, IMPACTS, ROLES, ROLE_TEXT, SLICE_TEXT, GAP_TEXT, TRACER_SYS,  # noqa: F401
                        INTENT_SYS, DUP_SYS, idea_sentence, prover_prompt, tracer_prompt, intent_prompt, dup_prompt)

VERSION = 'l3.1'

# ---------------------------------------------------------------- C1: bug classes and charters
# The 10 bug classes and the two lens texts below are copied VERBATIM from L3V1-CLEAN-TEXT.md. An agent with no access to
# the design data (misses, fixes, alerts) wrote them (coordinator, 2026-10-26). tests_l3v1 checks that they are equal.
CLEAN_TEXT_FILE = 'L3V1-CLEAN-TEXT.md'
CLASSES = {
    'INPUT-EDGE': 'The code does not correctly handle input at the limits of its range or form. Examples are empty, null, very large, malformed or unexpected values, and missing or wrong validation.',
    'REPEAT-LIFECYCLE': 'The code does not keep the state of an object correct through its full life (create, update, delete, repeat, restart, retention). Resources, records or side effects stay behind, are lost, or are applied two times.',
    'CONCURRENCY': 'The result depends on the timing or order of operations that can run at the same time. This includes race conditions, lost updates, missing locks and wrong ordering of async steps.',
    'ERROR-PATH': 'The code does not handle a failure correctly. An error is ignored, hidden, reported wrongly, or leaves the system in a partial or inconsistent state.',
    'ACCESS': 'A user or component gets data or actions that it must not get, or does not get data or actions that it must get. This includes missing permission checks and data exposure in responses, logs or errors.',
    'CONTRACT': 'Two components do not agree on the shape or meaning of data that they exchange. This includes types, schemas, API requests and responses, events and function signatures.',
    'CONFIG-ENV': 'The code behaves wrongly for a specific configuration, feature flag value, deployment mode or environment. A default is wrong, or one setting combination is not supported.',
    'STORED-DATA': 'The code does not work with data that is already stored, or a change to storage breaks old data. This includes missing or wrong migrations and incompatible formats of saved records.',
    'UI-RENDER': 'The user interface shows a wrong state or does not react correctly to user actions. This includes conditional rendering, loading, empty and error states, disabled controls, focus, keyboard use, layout and theming.',
    'USER-TEXT': 'Text that the user sees is wrong, missing, misleading or not translated. This includes wrong messages, missing translation keys and placeholder text left in the product.',
}
CLASS_NAMES = tuple(CLASSES)
UI_CLASSES = ('UI-RENDER', 'USER-TEXT')

CLASS_LIST = """BUG CLASSES. Each idea names ONE class in the field "class":
{classes}"""
SPREAD_TEXT = """SPREAD RULE: write your ideas in DIFFERENT classes. An idea in a class that you already used is kept, but code
proves it only after all ideas that are not repeats.
Many reviewers work on this PR at the same time. The most visible theme of a PR usually gets ideas from all of them. A
repeat of that theme adds nothing. Spend your slots on defects that other reviewers are likely to miss."""

CHARTER_TEXT = """YOUR CHARTER CLASS: {cls} ({desc})
Check this class on the changed files where it applies. Write an idea in this class only if you find a defect. If not,
write one sentence about what you checked in the field "charter_note" of your first idea."""


def class_rule(spread=True):
    lst = CLASS_LIST.format(classes='\n'.join(f'  {k}: {v}' for k, v in CLASSES.items()))
    return lst + ('\n' + SPREAD_TEXT if spread else '')


# The format block of GEN_SYS gets one more field; the impact rule for text changes.
GEN_SYS = _B.GEN_SYS.replace(
    '  "doubt": "<optional: a reason why the idea can be wrong>"}',
    '  "doubt": "<optional: a reason why the idea can be wrong>",\n'
    '  "class": "<one class name from the list BUG CLASSES>",\n'
    '  "charter_note": "<optional; see YOUR CHARTER CLASS>"}'
).replace(
    'dev-tooling = only build, test, lint, CI or developer scripts; text-only = only wording, labels or translations.',
    'dev-tooling = only build, test, lint, CI or developer scripts; text-only = only wording, labels or translations that are\n'
    'correct but could be better. A text that users read and that is FALSE for what the code does, or a screen element that\n'
    'is wrong, is user-facing.'
).replace(
    f'- Write at most {MAX_IDEAS} ideas. Choose the ones with the most concrete trigger and the largest impact.',
    f'- Write at most {MAX_IDEAS} ideas. Choose the ones with the most concrete trigger and the largest impact, in different\n'
    '  bug classes (see BUG CLASSES in the prompt).'
)
assert GEN_SYS.count('"class"') == 1 and 'in different\n  bug classes' in GEN_SYS and 'is user-facing.' in GEN_SYS, 'GEN_SYS patch'

# ---------------------------------------------------------------- C2 + C3: new lenses (verbatim clean text)
LENS_TEXT = dict(_B.LENS_TEXT)
LENS_TEXT['INTENT'] = """LENS INTENT
You check if the pull request (PR) does the job that it says it does.
1. Read the PR title, description, linked issue and the tests that the PR adds or changes. Write down the job in one or two sentences.
2. Find every code path that must do this job (for example, each entry point, each mode, each caller). Make sure that each path does the job.
3. Find the existing code in the repository that does the same or a similar job. Compare. Report when the PR skips a step, check or case that the existing code has.
4. Check the access rules in two directions: the users or components that must get the result get it, and the users or components that must not get it do not get it.
5. Check that the PR tests prove the job. Report when a test passes but the job stays undone on a path.
Report a defect only when you can name the path, the input and the wrong result.
Do not report style, naming or design preferences."""
LENS_TEXT['UI-TEXT'] = """LENS UI-TEXT
You check the frontend rendering, the interaction state and the text that users see.
1. Conditional rendering: each condition shows the correct element, and no element shows when it must not show.
2. States: loading, empty and error states show correctly and end correctly. The user is not left with a spinner, a blank area or old data.
3. Controls: disabled and enabled states agree with the real state. The user cannot start an action that must be blocked, and is not blocked from an action that must be possible.
4. Focus and keyboard: the user can reach and use each control with the keyboard. Focus goes to a correct place after open, close and submit.
5. Layout and theming: content does not overlap, overflow or become hidden at usual screen sizes and in each supported theme.
6. Text: report text that is wrong, missing or misleading, translation keys that do not exist, raw keys that show to the user, and placeholder text left in.
Report a defect only when you can name the observable wrong behaviour for a user: what the user does, what the user sees, and what the user must see.
Do not report a matter of taste or of consistency alone."""

UI_FILES_TEXT = """PRIMARY FILES (frontend and text files of this PR; code selected them):
{files}
You may read any other file. Write ideas only for defects whose changed line is in a PRIMARY FILE."""

# ---------------------------------------------------------------- prover addendum (C3)
PROVER_SYS = _B.PROVER_SYS.replace(
    'RULES\n',
    'UI IDEAS (a component, a template, a style block or a user text): write a component test with the runner and the\n'
    'render helper that the nearest component test of that package uses (for example Vitest with Testing Library and the\n'
    "package's own render helper and store setup). Render the REAL changed components: do not stub, mock or replace a\n"
    'component of a changed file (code checks "stubs:" and mocks). Render the component in the trigger state and assert what\n'
    'the user sees: text, an element present or absent, element order, an attribute, a class or a prop given to a child\n'
    'component, a disabled state. For a text idea, assert the rendered text against a value or a behaviour that the code\n'
    'really has, and quote that code line (file:line in /repo) as the contract. If the expected outcome comes ONLY from\n'
    'another element elsewhere that looks or reads differently, set contract.source to "sibling".\n'
    'Computed layout (pixels, real CSS cascade) does not exist in the test DOM; then assert the class, prop or structure that\n'
    'causes it, or report CANNOT_RUN.\n\n'
    'RULES\n', 1)
PROVER_SYS = PROVER_SYS.replace('"source": "caller|base_test|pr_text|type_or_doc|old_behaviour|other"',
                                '"source": "caller|base_test|pr_text|type_or_doc|old_behaviour|sibling|other"')
assert PROVER_SYS.count('UI IDEAS') == 1 and '|sibling|' in PROVER_SYS, 'PROVER_SYS patch'


def gen_sys():
    return GEN_SYS


def parse_extra(extra):
    """The 'lens' slot of a job carries '<LENS>|C:<CLASS>' or 'C:<CLASS>' in l3.1 (l3_run job tuples keep 5 fields)."""
    lens, charter = None, None
    for part in str(extra or '').split('|'):
        if part.startswith('C:'):
            charter = part[2:] or None
        elif part:
            lens = part
    return lens, charter


def gen_prompt(role, lens=None, slice_files=None):
    """role in ROLES, or 'LENS'. lens: '<LENS>|C:<CLASS>' / 'C:<CLASS>' / '<LENS>' / None. slice_files: PRIMARY FILES."""
    lens, charter = parse_extra(lens)
    parts = [LENS_TEXT[lens] if role == 'LENS' else ROLE_TEXT[role]]
    if slice_files:
        if role == 'LENS' and lens == 'UI-TEXT':
            parts.append(UI_FILES_TEXT.format(files='\n'.join(f'- {f}' for f in slice_files)))
        else:
            parts.append(SLICE_TEXT.format(files='\n'.join(f'- {f}' for f in slice_files), n=MAX_IDEAS_SLICE))
    parts.append(class_rule(spread=True))
    if charter:
        parts.append(CHARTER_TEXT.format(cls=charter, desc=CLASSES[charter]))
    parts.append('Start with /pr/pr.md, /pr/dossier.md and /pr/hunks/index.tsv. End with ONLY the JSON {"ideas": [...]}.')
    return '\n\n'.join(parts)


def gap_prompt(points, n=MAX_IDEAS):
    return '\n\n'.join([GAP_TEXT.format(points='\n'.join(points), n=n), class_rule(spread=False),
                        'Start with /pr/pr.md and the files above. End with ONLY the JSON {"ideas": [...]}.'])


def all_texts():
    """Every prompt text, for hashing and the overfit review."""
    return json.dumps({'VERSION': VERSION, 'GEN_SYS': GEN_SYS, 'ROLE_TEXT': ROLE_TEXT, 'LENS_TEXT': LENS_TEXT,
                       'SLICE_TEXT': SLICE_TEXT, 'UI_FILES_TEXT': UI_FILES_TEXT, 'CLASSES': CLASSES, 'CLASS_LIST': CLASS_LIST, 'SPREAD_TEXT': SPREAD_TEXT,
                       'CHARTER_TEXT': CHARTER_TEXT, 'PROVER_SYS': PROVER_SYS, 'TRACER_SYS': TRACER_SYS,
                       'INTENT_SYS': INTENT_SYS, 'GAP_TEXT': GAP_TEXT, 'DUP_SYS': DUP_SYS}, sort_keys=True)
