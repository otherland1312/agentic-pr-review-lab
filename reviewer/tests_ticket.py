"""$0 tests for the optional ticket context (2026-12-22). No network: gh_get is replaced."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prcheck_run as P


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp() + '/'
        self.old = P.MXP, P.gh_get
        P.MXP = self.d
        os.makedirs(self.d + '1-abc', exist_ok=True)
        P.jdump({'pr': '1', 'title': 'Fix x', 'body': 'Fixes #12\nhttps://linear.app/n8n/issue/NODE-9'}, self.d + '1-abc/meta.json')
        self.meta = {'key': '1-abc', 'body': 'Fixes #12, closes https://github.com/n8n-io/n8n/issues/13 and #14\n'
                     'https://linear.app/n8n/issue/NODE-9'}
        P.gh_get = lambda path: ({'title': 'T' + path[-2:], 'body': 'B'} if path != '/issues/14' else {'pull_request': {}})

    def tearDown(self):
        P.MXP, P.gh_get = self.old

    def test_no_ticket_text_unchanged(self):
        self.assertEqual(P.pr_text('1-abc'), "# PR #1: Fix x\n\n## Description\nFixes #12\nhttps://linear.app/n8n/issue/NODE-9\n")
        info = P.set_ticket(self.meta)
        self.assertEqual(info['source'], 'none')
        self.assertFalse(info['used'])
        self.assertNotIn('Linked ticket', P.pr_text('1-abc'))

    def test_auto(self):
        info = P.set_ticket(self.meta, 'auto')
        self.assertEqual(info['issues'], ['#12', '#13'])   # #14 is a PR: skipped
        self.assertEqual(info['linear_not_read'], ['NODE-9'])
        t = P.pr_text('1-abc')
        self.assertIn('## Linked ticket', t)
        self.assertIn('### GitHub issue #12: T12', t)

    def test_text_and_removal(self):
        f = self.d + 't.md'
        open(f, 'w').write('x' * 7000)
        info = P.set_ticket(self.meta, None, f)
        self.assertEqual((info['source'], info['chars']), ('text', P.TICKET_MAX))
        P.set_ticket(self.meta)   # a later run without a ticket removes the old file
        self.assertFalse(os.path.exists(self.d + '1-abc/ticket.md'))

    def test_auto_nothing(self):
        info = P.set_ticket({'key': '1-abc', 'body': 'no refs'}, 'auto')
        self.assertFalse(info['used'])
        self.assertNotIn('Linked ticket', P.pr_text('1-abc'))

    def test_bad_mode(self):
        with self.assertRaises(SystemExit):
            P.set_ticket(self.meta, 'linear')

    def test_l1_refused(self):
        import io, contextlib
        with contextlib.redirect_stdout(io.StringIO()) as o:
            P.main(['review', '1', '--ticket', 'auto'])
        self.assertIn('l3.1 (v4) only', o.getvalue())


if __name__ == '__main__':
    unittest.main()
