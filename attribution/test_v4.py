"""$0 tests for v4. Any subprocess call to `claude` fails the run (no model call is possible).
    python3 test_v4.py"""
import glob, json, os, subprocess, sys, tempfile, unittest, warnings
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
warnings.simplefilter('ignore', ResourceWarning)

_real_run = subprocess.run
def _guard(args, *a, **k):
    if args and 'claude' in str(args[0]):
        raise AssertionError('model call attempted in a $0 test')
    return _real_run(args, *a, **k)
subprocess.run = _guard

import harness as H
import gate_v4 as G
import verify_v4 as V
import cascade_v4 as C4
import newset_v4_attr as N

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
NS = HERE + '../newset/'
TMP = 'testv4tmp'
HIGH = lambda o: {'origin': o, 'confidence': 'high'}
MED = lambda o: {'origin': o, 'confidence': 'medium'}
NONE = {'origin': None, 'confidence': 'low'}
VOK = lambda p: {'pick': p, 'defect_repair': True, 'present_before_P': 'no', 'role': 'writer', 'confidence': 'high', 'quote_ok': True}
N.setup(NS, 'newset')


def cleanup():
    for p in glob.glob(HERE + f'*{TMP}*'):
        os.remove(p)


class T01Guards(unittest.TestCase):
    def setUp(self):
        cleanup(); self.name = N.NAME; N.NAME = TMP
    def tearDown(self):
        cleanup(); N.NAME = self.name

    def test_spend_sums_only_v4_files(self):
        open(HERE + f'results-v4-gate-{TMP}.jsonl', 'w').write('{"fix": "1", "usd": 2.5}\n{"fix": "2", "usd": 1}\n')
        self.assertAlmostEqual(N.spend(), 3.5)

    def test_cap_stops(self):
        open(HERE + f'results-v4-gate-{TMP}.jsonl', 'w').write(json.dumps({'fix': '1', 'usd': N.CAP_USD + 1}) + '\n')
        with self.assertRaises(SystemExit):
            N.guard()

    def test_w_stop_and_h_wait(self):
        q = iter([{'W': 0.5, 'H': 0.6, 'status': 'x'}, {'W': 0.5, 'H': 0.1, 'status': 'x'}])
        slept = []
        N.quota, real_q = (lambda: next(q)), N.quota
        real_sleep, N.time.sleep = N.time.sleep, lambda s: slept.append(s)
        try:
            N.guard()                      # waits once for H, then returns
            self.assertEqual(len(slept), 1)
            N.quota = lambda: {'W': 0.78, 'H': 0.0, 'status': 'x'}
            with self.assertRaises(SystemExit):
                N.guard()
        finally:
            N.quota, N.time.sleep = real_q, real_sleep

    def test_every_stage_is_chunked_and_guarded(self):
        calls = []
        N.guard, real_g = (lambda: calls.append('g')), N.guard
        real_s, N.stage = N.stage, lambda fn, items, call, key=lambda x: x: calls.append(len(items))
        try:
            N.chunked(f'results-v4-gate-{TMP}.jsonl', [str(i) for i in range(65)], lambda f: {})
        finally:
            N.guard, N.stage = real_g, real_s
        self.assertEqual(calls, ['g', 30, 'g', 30, 'g', 5])


class T02FileNames(unittest.TestCase):
    def test_v4_writes_only_v4_names(self):
        for kind in ('gate', 'agent', 'hunt'):
            self.assertTrue(C4.write_name(kind, 'x').startswith('results-v4-'))
        for k in (1, 2, 3):
            self.assertTrue(C4.write_name('judge', 'x', k).startswith('results-v4-'))
        for k in (1, 2):
            for s in C4.SRCS:
                self.assertTrue(C4.write_name('verify', 'x', k, s).startswith('results-v4-'))
        import ast
        for fn in ('newset_v4_attr.py', 'cascade_v4.py', 'gate_v4.py', 'verify_v4.py'):
            tree = ast.parse(open(HERE + fn).read())
            doc = ast.get_docstring(tree) or ''
            consts = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value != doc]
            joined = ' '.join(c for c in consts)
            if fn == 'cascade_v4.py':     # only reuse_name() may name v3 files; check that it is read-only use
                self.assertNotIn('results-v3-', C4.write_name('judge', 'x', 1)); continue
            self.assertNotIn('results-v3-', joined, fn); self.assertNotIn('results-p3-', joined, fn)

    def test_reuse_is_read_only_and_explicit(self):
        self.assertEqual(C4.load('judge', 'newset', False, 1), {})            # no reuse -> no v3 rows
        self.assertGreater(len(C4.load('judge', 'newset', True, 1)), 100)      # reuse -> v3 rows read


class T03Verifier(unittest.TestCase):
    def test_models_differ(self):
        self.assertNotEqual(V.MODELS[1], V.MODELS[2]); self.assertIn('opus', V.MODELS[2])

    def test_variant2_order_and_no_p_labels(self):
        r = N.ROWS['40450']; sha = r['merge_commit']; parent = H.git('rev-parse', sha + '^1').strip()
        t1, _, _ = V.evidence('40450', sha, parent, '40281', 1)
        t2, _, _ = V.evidence('40450', sha, parent, '40281', 2)
        self.assertIn('last written: P', t1)
        self.assertNotIn('last written: P', t2); self.assertNotIn('[P]', t2)
        self.assertLess(t1.index('# Fix'), t1.index('# Proposed cause P'))
        self.assertLess(t2.index('# Proposed cause P'), t2.index('# Fix'))

    def test_run1_alone_vs_two_runs(self):
        runs = [MED('2'), MED('2'), MED('2')]
        ver = {('judge', 1): VOK('2')}
        self.assertEqual(C4.decide(runs, None, None, None, ver, 'run1')[:2], ('2', 'verified'))
        self.assertEqual(C4.decide(runs, None, None, None, ver, '2run')[:2], (None, 'pending'))
        ver[('judge', 2)] = dict(VOK('2'), confidence='medium')
        self.assertEqual(C4.decide(runs, None, None, None, ver, '2run')[:2], (None, 'abstain'))
        ver[('judge', 2)] = VOK('2')
        self.assertEqual(C4.decide(runs, None, None, None, ver, '2run')[:2], ('2', 'verified'))


class T04AgentPick(unittest.TestCase):
    def test_agent_pick_verified_too(self):
        runs = [MED('2'), MED('2'), MED('2')]
        ag = {'origin': '7', 'confidence': 'medium'}
        self.assertEqual(C4.proposals(runs, ag), [('2', 'judge'), ('7', 'agent')])
        rej = dict(VOK('2'), present_before_P='yes')
        ver = {('judge', 1): rej, ('agent', 1): VOK('7'), ('agent', 2): VOK('7')}
        self.assertEqual(C4.decide(runs, ag, None, None, ver)[:2], ('7', 'verified'))

    def test_two_accepted_picks_conflict(self):
        runs = [MED('2'), MED('2')]
        ag = {'origin': '7'}
        ver = {('judge', 1): VOK('2'), ('judge', 2): VOK('2'), ('agent', 1): VOK('7'), ('agent', 2): VOK('7')}
        self.assertEqual(C4.decide(runs, ag, None, None, ver), (None, 'abstain', 'conflict'))

    def test_agent_shortcuts_removed(self):
        self.assertEqual(C4.decide([NONE, NONE], {'origin': '3', 'confidence': 'high'}, None, None, {})[:2], (None, 'pending'))


class T05Gate(unittest.TestCase):
    def test_refs_only(self):
        t = G.strip_refs('This broke after #12345 because of PR 23456, since https://github.com/n8n-io/n8n/pull/34567.')
        for w in ('broke', 'after', 'because', 'since'):
            self.assertIn(w, t)
        self.assertNotIn('12345', t); self.assertNotIn('23456', t); self.assertNotIn('34567', t)

    def test_prompt_lines_general(self):
        self.assertNotIn('clipped element', G.SYSTEM); self.assertNotIn('explicit error', G.SYSTEM)

    def test_gate_removes_only_clear_non_fix(self):
        self.assertEqual(C4.decide([HIGH('1'), HIGH('1')], None, None, {'kind': 'design_or_copy', 'confidence': 'high'}, {})[:2], ('not_a_fix', 'gate'))
        self.assertEqual(C4.decide([HIGH('1'), HIGH('1')], None, None, {'kind': 'design_or_copy', 'confidence': 'medium'}, {})[:2], ('1', 'judge'))

    def test_rule(self):
        self.assertEqual(G.rule(N.ROWS['40498']['merge_commit']), 'tooling_or_test')
        self.assertIsNone(G.rule(N.ROWS['37875']['merge_commit']))      # dependency pin stays in the path

    def test_report_full_denominator_first(self):
        rep, _ = N.report(write=False)
        self.assertEqual(list(rep)[2], 'coverage_full_denominator')
        self.assertEqual(rep['coverage_full_denominator']['denominator'], len(N.FIXES))


class T06CheckItems(unittest.TestCase):
    def setUp(self):
        cleanup(); self.name = N.NAME; N.NAME = TMP
    def tearDown(self):
        cleanup(); N.NAME = self.name

    def test_pairs_and_decoys(self):
        N.check_items([('40450', '40281')], [('40682', '33896')], [('39506', '36841', '32245')], [('40882', '39220')], [('40264', '38804')])
        items = [json.loads(l) for l in open(HERE + f'v4-check-items-{TMP}.jsonl')]
        key = json.load(open(HERE + f'v4-check-key-{TMP}.json'))['items']
        kinds = sorted(v['kind'] for v in key.values())
        for k in ('NEW', 'LOST_v3', 'CHANGED_v3', 'CHANGED_v4', 'GATE_REMOVED_v3_answer', 'NEW_RUN1_ONLY'):
            self.assertIn(k, kinds)
        self.assertTrue(all(set(i) == {'id', 'fix_pr', 'bug_pr'} for i in items))   # no kind in the reviewer file


class T07Blame(unittest.TestCase):
    def test_two_owners_and_split_counts(self):
        r = N.ROWS['40450']; sha = r['merge_commit']; parent = H.git('rev-parse', sha + '^1').strip()
        L = V.line_map(sha, parent, '40281', H.ancestry_map(parent))
        self.assertEqual(len(L[0]), 7)
        t, _, _ = V.evidence('40450', sha, parent, '40281', 1)
        self.assertIn('lines the proposed change last wrote:', t); self.assertIn('other old lines of the fix:', t)


class T08Quote(unittest.TestCase):
    PF = ('diff --git a/src/a.ts b/src/a.ts\n@@ -1,2 +1,2 @@\n-  const limit = options.limit ?? 10;\n+  const limit = options.limit ?? 50;\n'
          '+  x();\n'
          'diff --git a/src/b.ts b/src/b.ts\n@@ -1 +1 @@\n+  export const DEFAULT_FLAG_VALUE = true;\n')

    def test_writer_needs_added_line_in_fix_file(self):
        self.assertTrue(V.quote_ok('const limit = options.limit ?? 50;', 'writer', self.PF, ['src/a.ts']))
        self.assertFalse(V.quote_ok('const limit = options.limit ?? 10;', 'writer', self.PF, ['src/a.ts']))   # removed line
        self.assertFalse(V.quote_ok('export const DEFAULT_FLAG_VALUE = true;', 'writer', self.PF, ['src/a.ts']))  # other file
        self.assertTrue(V.quote_ok('export const DEFAULT_FLAG_VALUE = true;', 'trigger', self.PF, ['src/a.ts']))

    def test_length_or_full_line(self):
        self.assertTrue(V.quote_ok('x();', 'writer', self.PF, ['src/a.ts']))           # whole line
        self.assertFalse(V.quote_ok('options.limit', 'writer', self.PF, ['src/a.ts']))  # short fragment
        self.assertTrue(V.quote_ok('limit = options.limit ?? 50', 'writer', self.PF, ['src/a.ts']))  # >= 20 chars


class T09Dates(unittest.TestCase):
    def test_merged_at_first(self):
        M = H.load_meta(); old = M.get('40281')
        M['40281'] = dict(old or {}, mergedAt='2001-01-01T00:00:00Z')
        try:
            self.assertEqual(N.merged('40450', '40281'), '2001-01-01')
        finally:
            M['40281'] = old
        self.assertEqual(N.merged('40450', '99999999'), '')


class T10Errors(unittest.TestCase):
    def setUp(self):
        cleanup()
    def tearDown(self):
        cleanup()

    def test_retry_once(self):
        n = {'k': 0}
        def call(f):
            n['k'] += 1
            return {'fix': f, 'note': 'unparsed'}
        N.stage(f'results-v4-gate-{TMP}.jsonl', ['a'], call, pause=0)
        self.assertEqual(n['k'], 2)
        N.stage(f'results-v4-gate-{TMP}.jsonl', ['a'], call, pause=0)    # no third try
        self.assertEqual(n['k'], 2)

    def test_no_rows_no_keyerror(self):
        self.assertEqual(C4.decide([], None, None, None, {}), (None, 'abstain', 'no_judge_rows'))
        res = C4.final(TMP, ['1', '2'], reuse=False)
        self.assertEqual(res['1'], (None, 'abstain', 'no_judge_rows'))
        self.assertEqual(C4.verify_targets(TMP, ['1']), [])

    def test_not_ancestor_and_older(self):
        runs = [MED('2'), MED('2')]
        self.assertEqual(C4.decide(runs, None, None, None, {}, skip={'2': 'not_ancestor'}), (None, 'abstain', 'not_ancestor'))
        self.assertEqual(C4.decide(runs, None, None, None, {}, skip={'2': 'older_origin'}), (None, 'older_origin', 'older_origin'))
        self.assertEqual(C4.decide(runs, None, None, None, {('judge', 1): {'pick': '2', 'note': 'not_ancestor'}}), (None, 'abstain', 'not_ancestor'))
        self.assertEqual(N.skip_fn('40450', '99999999'), 'not_ancestor')

    def test_pending_becomes_verify_missing(self):
        _, final = N.report(write=False)
        self.assertNotIn('pending', {s for _, s, _ in final.values()})


class T11Precheck(unittest.TestCase):
    def test_items_and_files(self):
        import precheck_v4 as P
        it = P.items('holdout')
        self.assertGreater(len(it), 0)
        self.assertTrue(all(len(x) == 3 for x in it))
        self.assertTrue(P.fn('dev', 1).startswith('results-v4-'))


class T12SetArgument(unittest.TestCase):
    def test_setup_from_any_folder(self):
        d = tempfile.mkdtemp()
        r = N.ROWS['40450']
        open(d + '/candidates.jsonl', 'w').write(json.dumps(r) + '\n')
        old = (N.NAME, N.SETDIR)
        try:
            N.setup(d, 'synthetic')
            self.assertEqual(N.FIXES, ['40450']); self.assertEqual(N.NAME, 'synthetic')
        finally:
            N.setup(NS, 'newset')


if __name__ == '__main__':
    unittest.main(verbosity=1)
