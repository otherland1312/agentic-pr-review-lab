"""Offline tests for labcloud.py: no cluster, no network. python3 -m unittest test_labcloud"""
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import labcloud as L

GIT = {'id': '42538', 'sides': ['old', 'new'], 'cmd': 'cd /repo && true', 'repeats': 3,
       'sources': {'old': {'git_sha': 'a' * 40}, 'new': {'git_sha': 'b' * 40}}, 'files': {'x.test.ts': 'it()'}}
GKE = {'image': 'img', 'bucket': 'b'}


def all_objs(backend, cfg, c=GIT, spot=False):
    return (L.base_objects(backend, cfg) + [o for s in c['sides'] for o in L.prep_objects(c, s, backend, cfg, spot)]
            + L.stage_objects(c, backend, cfg) + L.test_objects(c, backend, cfg, spot))


def pods(objs):
    return {o['metadata']['name']: o['spec']['template']['spec'] for o in objs if o['kind'] == 'Job'}


class Rules(unittest.TestCase):
    def test_classify_rules_match_reviewer(self):
        src = open(os.path.join(HERE, '..', '..', 'reviewer', 'run.py')).read()
        for rx in (L.ASSERT, L.LOADERR):
            name = 'ASSERT' if rx is L.ASSERT else 'LOADERR'
            m = re.search(rf'^{name} = re\.compile\((.*?)\)\n', src, re.M | re.S)
            self.assertEqual(eval("(" + m.group(1) + ")"), rx.pattern, name)   # the literal from run.py, same pattern
        for fn in ('classify', 'tests_ran_ok'):
            body = re.search(rf'^def {fn}\(.*?(?=^\S)', src, re.M | re.S).group(0).strip()
            mine = re.search(rf'^def {fn}\(.*?(?=^\S)', open(L.__file__).read(), re.M | re.S).group(0).strip()
            self.assertEqual(body, mine, fn)

    def test_classify(self):
        self.assertEqual(L.classify(0, ''), 'pass')
        self.assertEqual(L.classify(1, 'Tests  1 failed | 1 passed\nexpect(received).toBe(expected)'), 'assertion')
        self.assertEqual(L.classify(1, 'Cannot find module x'), 'load_error')
        self.assertEqual(L.classify(124, 'TIMEOUT'), 'load_error')
        self.assertEqual(L.classify(2, 'boom'), 'other_error')


class Isolation(unittest.TestCase):
    def test_test_pod_has_no_identity_and_no_network(self):
        for backend, cfg in (('gke', GKE), ('kind', {'image': 'img'})):
            objs = all_objs(backend, cfg)
            t = pods(objs)['test-42538']
            self.assertEqual(t['serviceAccountName'], 'tester')
            self.assertFalse(t['automountServiceAccountToken'])
            sa = next(o for o in objs if o['kind'] == 'ServiceAccount' and o['metadata']['name'] == 'tester')
            self.assertFalse(sa['automountServiceAccountToken'])
            self.assertNotIn('annotations', sa['metadata'])
            pols = [o for o in objs if o['kind'] == 'NetworkPolicy']
            deny = next(p for p in pols if p['metadata']['name'] == 'deny-all')
            self.assertEqual(deny['spec']['podSelector'], {})
            self.assertEqual(sorted(deny['spec']['policyTypes']), ['Egress', 'Ingress'])
            allowed = [p['spec']['podSelector'].get('matchLabels', {}).get('lab/role') for p in pols if p['spec'].get('egress')]
            self.assertNotIn('test', allowed)
            self.assertNotIn(None, allowed)        # no allow rule that selects every pod

    def test_only_prep_has_internet(self):
        objs = all_objs('gke', GKE)
        for p in (o for o in objs if o['kind'] == 'NetworkPolicy' and o['spec'].get('egress')):
            role = p['spec']['podSelector']['matchLabels']['lab/role']
            open_rule = any(r == {} for r in p['spec']['egress'])
            self.assertEqual(open_rule, role == 'prep', p['metadata']['name'])
            if role == 'stage':
                cidrs = {b['ipBlock']['cidr'] for r in p['spec']['egress'] for b in r.get('to', []) if 'ipBlock' in b}
                self.assertEqual(cidrs, {L.PRIVATE_GOOGLE_VIP, *L.GKE_METADATA, L.NODE_LOCAL_DNS})

    def test_ai_files_reach_only_the_test_pod(self):
        objs = all_objs('gke', GKE)
        text = {o['metadata']['name']: json.dumps(o) for o in objs}
        holders = {n for n, t in text.items() if 'it()' in t}
        self.assertEqual(holders, {'case-42538'})                    # the case ConfigMap
        self.assertIn('case-42538', json.dumps(pods(objs)['stage-42538']))
        self.assertNotIn('case-42538', json.dumps({k: v for k, v in pods(objs).items() if k.startswith('prep')}))

    def test_pods_are_restricted_and_limited(self):
        for o in all_objs('gke', GKE, spot=True):
            if o['kind'] != 'Job':
                continue
            self.assertEqual(o['spec']['backoffLimit'], 0)
            self.assertGreater(o['spec']['activeDeadlineSeconds'], 0)
            self.assertLessEqual(o['spec']['activeDeadlineSeconds'], 3 * 3600)
            self.assertEqual(o['spec']['ttlSecondsAfterFinished'], L.TTL)
            for c in o['spec']['template']['spec']['containers']:
                sc = c['securityContext']
                self.assertTrue(sc['runAsNonRoot'] and sc['readOnlyRootFilesystem'])
                self.assertFalse(sc['allowPrivilegeEscalation'])
                self.assertEqual(sc['capabilities'], {'drop': ['ALL']})
                self.assertEqual(c['resources']['requests'], c['resources']['limits'])
        ns = L.base_objects('gke', GKE)[0]
        self.assertEqual(ns['metadata']['labels']['pod-security.kubernetes.io/enforce'], 'restricted')

    def test_gke_uses_bucket_and_kind_uses_store(self):
        g = json.dumps(all_objs('gke', GKE))
        k = json.dumps(all_objs('kind', {'image': 'img'}))
        self.assertIn('storage.googleapis.com/upload', g)
        self.assertNotIn('/store', g)
        self.assertIn('/store/trees/42538', k)
        self.assertNotIn('googleapis', json.dumps([o for o in all_objs('kind', {'image': 'img'}) if o['kind'] == 'Job']))
        self.assertIn('prep-n8n.sh ' + 'a' * 40, g)


class Results(unittest.TestCase):
    LOG = ('noise\nLABRESULT ' + json.dumps({'case': 'd', 'side': 'old', 'repeat': 1, 'rc': 1, 'secs': 2.0, 'unpack_secs': 0.1,
                                              'out': '\x1b[31mTests\x1b[39m  1 failed\nexpect(x).toBe(y)'}) +
           '\nLABRESULT ' + json.dumps({'case': 'd', 'side': 'new', 'repeat': 1, 'rc': 0, 'secs': 1.5, 'unpack_secs': 0.1,
                                        'out': 'Tests  2 passed'}) + '\n')

    def test_rows_match_schema(self):
        rows = L.rows_from_log(self.LOG, 'r1', 'kind')
        self.assertEqual([r['verdict'] for r in rows], ['assertion', 'pass'])
        schema = json.load(open(os.path.join(HERE, '..', 'bigquery', 'test_runs.schema.json')))
        self.assertEqual({f['name'] for f in schema}, set(rows[0]))

    def test_open_network_is_its_own_verdict(self):
        log = 'LABRESULT ' + json.dumps({'case': 'd', 'side': 'old', 'repeat': 1, 'rc': None, 'secs': 0, 'unpack_secs': 0,
                                          'out': 'NETWORK OPEN: reached 1.1.1.1:443'})
        self.assertEqual([r['verdict'] for r in L.rows_from_log(log, 'r1', 'kind')], ['network_open'])

    def test_pod_waits_for_the_block_before_any_test(self):
        script = open(os.path.join(HERE, '..', 'image', 'run-case.sh')).read()
        self.assertLess(script.index('if reached:'), script.index("subprocess.run(['bash', '-c', k['cmd']]"))
        self.assertIn('sys.exit(3)', script)

    def test_stage_stops_at_a_failed_download(self):
        c = {'id': 'x', 'sides': ['old', 'new'], 'cmd': 'true'}
        cmd = [o for o in L.stage_objects(c, 'gke', {'bucket': 'b', 'image': 'i'}) if o['kind'] == 'Job'][0]
        sh = cmd['spec']['template']['spec']['containers'][0]['command'][2]
        self.assertTrue(sh.startswith('set -eo pipefail;'))
        self.assertNotIn('&&', sh)                      # set -e does not stop inside an && chain
        self.assertEqual(sh.count('test -s /case/'), 2)

    def test_pod_stuck_in_pending_is_found(self):
        pod = lambda n, ph, ts: {'metadata': {'name': n, 'creationTimestamp': ts}, 'status': {'phase': ph}}
        now = L.datetime.datetime(2026, 12, 30, 21, 0, tzinfo=L.datetime.timezone.utc).timestamp()
        pods = [pod('old', 'Pending', '2026-12-30T20:30:00Z'), pod('new', 'Pending', '2026-12-30T20:55:00Z'),
                pod('busy', 'Running', '2026-12-30T20:00:00Z')]
        self.assertEqual(L.stuck_pods(pods, now), ['old'])

    def test_bq_table_name(self):
        self.assertEqual(L.bq_name('p-1.lab.test_runs'), 'p-1:lab.test_runs')
        self.assertEqual(L.bq_name('lab.test_runs'), 'lab.test_runs')

    def test_majority_and_summary(self):
        self.assertEqual(L.majority(['pass', 'pass', 'assertion']), 'pass')
        self.assertEqual(L.majority(['pass', 'assertion']), 'no_majority')
        spec = {'cases': [{'id': 'd', 'sides': ['old', 'new'], 'expect': {'old': 'assertion', 'new': 'pass'}}]}
        _, agree, n = L.summary(spec, L.rows_from_log(self.LOG, 'r1', 'kind'))
        self.assertEqual((agree, n), (2, 2))

    def test_cost(self):
        self.assertAlmostEqual(L.cost('test', 3600, False), 4 * 0.0445 + 12 * 0.0049225)
        self.assertAlmostEqual(L.cost('prep', 3600, False), 12 * 0.0445 + 20 * 0.0049225)


class Cases(unittest.TestCase):
    def test_bad_cases_refused(self):
        for bad in ({**GIT, 'id': 'A B'}, {**GIT, 'sides': ['old']}, {**GIT, 'sources': {'old': {'git_sha': 'x'}, 'new': {'git_sha': 'b' * 40}}}):
            with self.assertRaises(AssertionError):
                L.check_cases({'cases': [bad]})
        L.check_cases(json.load(open(os.path.join(HERE, '..', 'kind', 'demo-cases.json'))))


if __name__ == '__main__':
    unittest.main()
