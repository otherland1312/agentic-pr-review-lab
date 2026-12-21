"""Prompts for mas-exec variant l2a = prompts_l1.py + DETECT-DECISION.md section 2.3 (T1-T4; T5 is in run_detect.py) +
IMPROVE-DECISION.md P4/P7/P8 (T7 claim rule, pre-existing channel). R-siblings is dropped (IMPROVE-DECISION section 1).
Build rules (DETECT-DECISION 2.2):
- prompts_l1.py stays unchanged. Every edit is a str.replace on a COPY, with an assert that the old text occurs once.
- MAPPER_SYS, mapper_prompt, REFUTER_SYS, DEDUP_SYS, ENV, ENV_AGENT, TEST_RULES, HYPOTHESES*, BREADTH are byte-equal to l1.
- LENS is a NEW dict (the l1 dict is never changed in place). gen_sys is defined here again, so that it reads the l2a texts.
- No prompt names a PR, a file, an API or a value from a known bug. Each rule is a general bug class.
Provenance (PROTOCOL section 11.1), one line per rule:
- T1 (V1B_ITEMS last line; omission at a peer site, new input into unchanged code): source = the l1 rule text itself and the
  empty "propagation" row of the coverage matrix (DETECT-P1/P2/P3, panel 2026-10-11); author of this file saw no fix diff,
  no slice output, no bug text. Date 2026-10-12.
- T2 (L-logic PEER SITES): same source as T1 (DETECT-DECISION conflict 3). Date 2026-10-12.
- T3 (L-contracts: both sides new; text that a program reads): DETECT-P1-P4 / P3-P3 (classic interface class). Date 2026-10-12.
- T4 (LENS_SCOPE: a K-item is a root cause, not a reviewed area): DETECT-P1-P1 (meaning fix of existing text). Date 2026-10-12.
- STEP2 fix round 2026-10-12 (STEP2-REV-overfit items 1-3, 6): T7 only for claims the PR adds or edits; shorter T2 and T3;
  T5 dropped. T1 keeps ', except under the CLAIMS rule below' (recorded deviation from the exact DD text).
- T7 (claims vs code, also when /base has the same gap; generalists + L-logic): IMPROVE-PLAN M1 / IMPROVE-REV-primed P4, P7
  (limits). Source = the existing GEN_SYS_TAIL intent rule read the other way round. Date 2026-10-12.
- PRE (pre-existing channel, max 3, outside all metrics): owner addendum 2026-10-12 (DETECT-DECISION addendum, IMPROVE P8)."""
import hashlib
import prompts_l1 as _L1
from prompts_l1 import *   # noqa: F401,F403  (ENV, MAPPER_SYS, mapper_prompt, ENV_AGENT, TEST_RULES, HYPOTHESES*, BREADTH,
#                            DEDUP_SYS, dedup_prompt, REFUTER_SYS, refuter_prompt, num, gen_prompt, ...)

VARIANT_NAME = 'l2a'
_L1_SHA_AT_IMPORT = hashlib.sha256(repr(sorted((k, v) for k, v in vars(_L1).items() if isinstance(v, str))).encode() +
                                   repr(sorted(_L1.LENS.items())).encode()).hexdigest()


def _edit(text, old, new):
    assert old in text and text.count(old) == 1, f'edit anchor not found once: {old[:60]!r}'
    out = text.replace(old, new)
    assert out != text
    return out


# ---- T1 + T7: generalists (V1B_ITEMS reaches GEN-1, GEN-2 and GEN-fill) ----
T1_OLD = 'Report only problems introduced by the lines this PR adds or changes, not ones already in the surrounding code.'
T1_NEW = ("Report only problems that this PR introduces. These are problems in the lines it adds or changes, and also: (a) a place\n"
          "outside the diff that handles the siblings of a value, type or name that the PR adds, and does not handle the new one although\n"
          "the new behaviour needs it; (b) unchanged code that fails for a new input that the PR now sends to it. For (a) and (b), quote\n"
          "how that place handles the siblings or the old inputs, quote the PR line that adds the new value or sends the new input, give\n"
          "the wrong outcome, and use the hunk_id of that PR line. A problem that also occurs before the PR with the same inputs is not a\n"
          "finding, except under the CLAIMS rule below.")
T7 = ("\nCLAIMS: PR text and code comments that the PR adds or edits are claims to test, not evidence. A gap between such a\n"
      "concrete claim and the code is a finding, also when /base has the same gap, if you give: the claim word for word\n"
      "(intent.pr_quote or file:line), a wrong outcome in the case the claim describes, and the hunk_id of a changed line on that\n"
      "path.")
V1B_ITEMS = _edit(_L1.V1B_ITEMS, T1_OLD, T1_NEW) + T7

# ---- LENS: a new dict; generalists rebuilt from the new V1B_ITEMS ----
LENS = dict(_L1.LENS)
for _r in ('GEN-1', 'GEN-2'):
    assert LENS[_r].endswith(_L1.V1B_ITEMS) and LENS[_r].count(_L1.V1B_ITEMS) == 1
    LENS[_r] = LENS[_r][:-len(_L1.V1B_ITEMS)] + V1B_ITEMS

# ---- T2 + T7: L-logic ----
T2 = ("\nPEER SITES: for each new member of an existing family (enum or union member, event or message type, node type, setting\n"
      "key, status, scope), read 'Peer sites' in /pr/s0.md and grep /repo for switches, maps, allow-lists, serializers, schemas and\n"
      "type guards that list 2 or more siblings. A place that does not handle the new member as the new behaviour needs is a\n"
      "finding: quote how it handles the siblings, give the wrong outcome, use the hunk_id that adds the member. A place that omits\n"
      "the member on purpose (the siblings' reason does not apply) is not a finding.")
LENS['L-logic'] = _L1.LENS['L-logic'] + T2 + T7

# ---- T3: L-contracts (contracts with both sides new; text that a program reads) ----
T3_OPEN = '\nOPENING:'
T3_INS = (" Contracts where both sides are new count too: for each producer that the PR adds (API shape, event, key, schema, or a\n"
          "format that program-read text asks for, such as prompts, templates, regexes or placeholders), find each consumer in the PR\n"
          "and /repo and compare names, optional fields, types, enum values, units, order and error cases. Report a mismatch only with\n"
          "file:line on BOTH sides and a wrong outcome; wording or style alone is not a finding.")
T3_APPEND = ' Also list each producer and consumer pair that the PR adds on both sides.'
LENS['L-contracts'] = _edit(_L1.LENS['L-contracts'], T3_OPEN, T3_INS + T3_OPEN) + T3_APPEND

# ---- T4: LENS_SCOPE (a K-item is one root cause, not a reviewed area) ----
T4_OLD = 'nor a variant with the same root cause and the same wrong outcome.'
T4_INS = (" A K-item marks one root cause as known. It does not mark its file, function or hunk as reviewed: a different root cause in\n"
          "  the same code is a new finding.")
LENS_SCOPE = _edit(_L1.LENS_SCOPE, T4_OLD, T4_OLD + T4_INS)

# ---- PRE: pre-existing channel (all generator roles; never ranked, alerted, judged or counted) ----
PRE_RULE = ('- A problem that /base has in the same way (same code, same inputs) is not a finding, except under a CLAIMS rule\n'
            '  in your ROLE. You may put up to 3 such problems that you see by chance in "preexisting" (file:line, /base quote). Do\n'
            '  not search for them; they are never ranked or reported.\n')
PRE_ANCHOR = '- An empty findings list is normal.\n'
PRE_SCHEMA_OLD = '"one_line_fix": "..."}],\n "hypotheses"'
PRE_SCHEMA_NEW = ('"one_line_fix": "..."}],\n "preexisting": [{"file": "path", "line": 0, "claim": "...", "base_quote": "..."}],\n'
                  ' "hypotheses"')
GEN_SYS_TAIL = _edit(_edit(_L1.GEN_SYS_TAIL, PRE_ANCHOR, PRE_RULE + PRE_ANCHOR), PRE_SCHEMA_OLD, PRE_SCHEMA_NEW)
PRE_MAX = 3
for _old, _new in EXEC_EDITS:   # the EXEC tail edits of l1 must still apply once
    assert GEN_SYS_TAIL.count(_old) == 1, _old


def gen_sys(role):
    """Same code as prompts_l1.gen_sys, but it reads the l2a globals (LENS, LENS_SCOPE, GEN_SYS_TAIL)."""
    lens = role.startswith('L-')
    work = ('' if role == 'EXEC' else (HYPOTHESES_LENS if lens else HYPOTHESES) + BREADTH + (LENS_SCOPE if lens else '')) + TEST_RULES
    ex = role == 'EXEC'
    tail = (GEN_SYS_TAIL.replace('<<WORK>>\n', work).replace('<<LEDGER>>\n', '' if ex else LEDGER_LENS if lens else LEDGER_GEN)
            .replace('<<LEDGER_RULE>>', RULE_EXEC if ex else RULE_LENS if lens else RULE_GEN))
    for old, new in EXEC_EDITS if ex else ():
        tail = tail.replace(old, new)
    return ENV_AGENT + '\nROLE: ' + LENS[role] + tail


# T5 (known.md header) is DROPPED after the step-2 overfit review (it repeated T4). run_detect.py rewrites only if the headers differ.
KNOWN_HEADER_L1 = '# Already reported for this PR by other reviewers (verified separately)'
KNOWN_HEADER_L2A = KNOWN_HEADER_L1   # STEP2 overfit item 6: T5 dropped; T4 already says that a K-item is not a reviewed area

# ---- frozen-equality asserts (DETECT-DECISION 2.2; IMPROVE-DECISION P3: REFUTER_SYS stays frozen) ----
for _n in ('ENV', 'ENV_AGENT', 'MAPPER_SYS', 'REFUTER_SYS', 'DEDUP_SYS', 'TEST_RULES', 'HYPOTHESES', 'HYPOTHESES_LENS', 'BREADTH'):
    assert globals()[_n] == getattr(_L1, _n), _n
assert mapper_prompt() == _L1.mapper_prompt() and refuter_prompt is _L1.refuter_prompt and dedup_prompt is _L1.dedup_prompt
assert set(LENS) == set(_L1.LENS)
for _r in LENS:   # roles without an l2a rule keep their l1 lens text
    if _r not in ('GEN-1', 'GEN-2', 'L-logic', 'L-contracts'):
        assert LENS[_r] == _L1.LENS[_r], _r
assert _L1.gen_sys('L-local') != gen_sys('L-local')   # T4 + PRE reach every lens
assert _L1_SHA_AT_IMPORT == hashlib.sha256(repr(sorted((k, v) for k, v in vars(_L1).items() if isinstance(v, str))).encode() +
                                           repr(sorted(_L1.LENS.items())).encode()).hexdigest(), 'prompts_l1 changed in place'
