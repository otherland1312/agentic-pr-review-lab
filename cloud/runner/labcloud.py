"""Run the finished tests of the lab as Kubernetes jobs, on a local kind cluster or on GKE Autopilot.

The review agents and the model calls stay on the PC. The cluster only runs the tests the agents wrote.

  python3 labcloud.py --backend kind|gke CASES.json up        namespace, service accounts, network rules
  python3 labcloud.py --backend kind|gke CASES.json run       prep -> stage -> test -> collect
  python3 labcloud.py --backend kind|gke CASES.json down      delete the namespace (the cluster itself: cloud/down.sh)

Three kinds of job, each with the least it needs:
  prep   builds a tree (n8n's own install and build). Internet: yes. AI code: never. May write trees to the bucket.
  stage  copies the trees and the case file onto a disk for one case. Internet: Google APIs only (GKE). AI code: never.
  test   runs the stored test. Network: none. Service account token: none. Google permissions: none.
Results come back as pod logs. This script writes them to a local JSONL file and, on GKE, to BigQuery with the
operator's own login. No job writes to BigQuery.
"""
import argparse
import base64
import datetime
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NS = 'lab'
PRIVATE_GOOGLE_VIP = '199.36.153.8/30'          # private.googleapis.com (terraform: dns.tf)
GKE_METADATA = ['169.254.169.252/32', '169.254.169.254/32']
NODE_LOCAL_DNS = '169.254.20.10/32'
# Autopilot list prices per hour (GKE pricing page, read 2026-12-29; Frankfurt can differ). Only for the cost estimate that collect prints.
PRICE = {'vcpu': 0.0445, 'gib': 0.0049225, 'spot_factor': 0.4}
RES = {'prep': ('12', '20Gi'), 'stage': ('500m', '1Gi'), 'test': ('4', '12Gi')}
DEADLINE = {'prep': 5400, 'stage': 1200}
TTL = 6 * 3600
TMP = {'lab/tmp': '1'}                          # objects of one run; clean() deletes them

# Same rules as classify() and tests_ran_ok() in reviewer/run.py. test_labcloud.py checks that they stay the same.
ASSERT = re.compile(r'expect\(|AssertionError|Expected:|Received:|toBe|toEqual|toHaveBeenCalled|toThrow|assert\.')
LOADERR = re.compile(r'No tests found|No test files found|Test suite failed to run|Cannot find module|is not a function|SyntaxError|TS\d{4}|'
                     r'Failed to load|ERR_MODULE_NOT_FOUND|Transform failed|TIMEOUT')


def classify(rc, out):
    if rc == 0:
        return 'pass'
    if rc == 124 or LOADERR.search(out):
        return 'load_error'
    if re.search(r'Tests?:?\s+\d+ failed|\d+ failed', out) and ASSERT.search(out):
        return 'assertion'
    return 'other_error'


def tests_ran_ok(out):
    return bool(re.search(r'Tests:\s+\d+ passed|Tests\s+\d+ passed', out)) and not re.search(r'\d+ failed', out)


def name(kind, case, side=None):
    s = f'{kind}-{case}' + (f'-{side}' if side else '')
    return re.sub(r'[^a-z0-9-]', '-', s.lower())[:63].strip('-')


def check_cases(spec):
    ids = set()
    for c in spec['cases']:
        assert re.fullmatch(r'[a-z0-9][a-z0-9-]{0,30}', c['id']), c['id']
        assert c['id'] not in ids, c['id']
        ids.add(c['id'])
        assert c['sides'] and all(re.fullmatch(r'[a-z]{1,10}', s) for s in c['sides']), c['sides']
        assert set(c['sources']) == set(c['sides']), 'one source per side'
        for src in c['sources'].values():
            assert ('git_sha' in src) != ('files' in src), 'a source is git_sha or files'
            if 'git_sha' in src:
                assert re.fullmatch(r'[0-9a-f]{40}', src['git_sha'])
        assert int(c.get('repeats', 1)) >= 1
    return spec


# ---------- manifests ----------

def security(read_only_root=True):
    return {'runAsNonRoot': True, 'runAsUser': 1000, 'runAsGroup': 1000, 'allowPrivilegeEscalation': False,
            'readOnlyRootFilesystem': read_only_root, 'capabilities': {'drop': ['ALL']}, 'seccompProfile': {'type': 'RuntimeDefault'}}


def scratch(vol, backend, size):
    """A writable volume that disappears with the pod. GKE: a generic ephemeral disk (Autopilot limits emptyDir size)."""
    if backend == 'gke':
        return {'name': vol, 'ephemeral': {'volumeClaimTemplate': {'spec': {
            'accessModes': ['ReadWriteOnce'], 'storageClassName': 'standard-rwo', 'resources': {'requests': {'storage': size}}}}}}
    return {'name': vol, 'emptyDir': {}}


def base_objects(backend, cfg):
    sa = lambda n, gsa=None, token=True: {
        'apiVersion': 'v1', 'kind': 'ServiceAccount', 'automountServiceAccountToken': token,
        'metadata': {'name': n, 'namespace': NS, **({'annotations': {'iam.gke.io/gcp-service-account': gsa}} if gsa else {})}}
    pol = lambda n, sel, egress: {'apiVersion': 'networking.k8s.io/v1', 'kind': 'NetworkPolicy', 'metadata': {'name': n, 'namespace': NS},
                                  'spec': {'podSelector': sel, 'policyTypes': ['Egress'] if egress is not None else ['Ingress', 'Egress'],
                                           **({'egress': egress} if egress is not None else {})}}
    dns = {'to': [{'namespaceSelector': {}, 'podSelector': {'matchLabels': {'k8s-app': 'kube-dns'}}},
                  {'ipBlock': {'cidr': NODE_LOCAL_DNS}}],          # GKE Autopilot answers DNS from a cache on each node
           'ports': [{'protocol': 'UDP', 'port': 53}, {'protocol': 'TCP', 'port': 53}]}
    google = [dns, {'to': [{'ipBlock': {'cidr': PRIVATE_GOOGLE_VIP}}], 'ports': [{'protocol': 'TCP', 'port': 443}]},
              {'to': [{'ipBlock': {'cidr': c}} for c in GKE_METADATA], 'ports': [{'protocol': 'TCP', 'port': 80}, {'protocol': 'TCP', 'port': 988}]}]
    objs = [
        {'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': NS, 'labels': {
            'pod-security.kubernetes.io/enforce': 'restricted', 'pod-security.kubernetes.io/enforce-version': 'latest'}}},
        sa('prep', None, backend == 'gke'),                          # GKE: bucket rights go to this account directly (terraform)
        sa('stage', None, backend == 'gke'),
        sa('tester', None, False),                                    # no Google identity, no Kubernetes token
        pol('deny-all', {}, None),                                    # nothing in, nothing out, unless a rule below allows it
        pol('prep-internet', {'matchLabels': {'lab/role': 'prep'}}, [{}]),
    ]
    if backend == 'gke':
        objs.append(pol('stage-google-only', {'matchLabels': {'lab/role': 'stage'}}, google))
    else:
        objs.append({'apiVersion': 'v1', 'kind': 'PersistentVolumeClaim', 'metadata': {'name': 'store', 'namespace': NS},
                     'spec': {'accessModes': ['ReadWriteOnce'], 'resources': {'requests': {'storage': '20Gi'}}}})
    return objs


def job(kind, jname, backend, cfg, containers, volumes, sa, deadline, labels=None, spot=False):
    cpu, mem = RES[kind]
    for c in containers:
        c.setdefault('image', cfg['image'])
        c.setdefault('imagePullPolicy', 'IfNotPresent' if backend == 'kind' else 'Always')
        c['securityContext'] = security()
        c['resources'] = {'requests': {'cpu': cpu, 'memory': mem}, 'limits': {'cpu': cpu, 'memory': mem}}
        c['volumeMounts'] = c.get('volumeMounts', []) + [{'name': 'tmp', 'mountPath': '/tmp'}]
    pod = {'serviceAccountName': sa, 'restartPolicy': 'Never', 'containers': containers,
           'automountServiceAccountToken': sa != 'tester' and backend == 'gke',
           'volumes': volumes + [{'name': 'tmp', 'emptyDir': {}}],
           'securityContext': {'runAsNonRoot': True, 'fsGroup': 1000, 'seccompProfile': {'type': 'RuntimeDefault'}}}
    if spot and backend == 'gke':
        pod['nodeSelector'] = {'cloud.google.com/gke-spot': 'true'}
        pod['terminationGracePeriodSeconds'] = 25
    return {'apiVersion': 'batch/v1', 'kind': 'Job', 'metadata': {'name': jname, 'namespace': NS, 'labels': {'lab/role': kind, **(labels or {})}},
            'spec': {'backoffLimit': 0, 'activeDeadlineSeconds': deadline, 'ttlSecondsAfterFinished': TTL,
                     'template': {'metadata': {'labels': {'lab/role': kind, **(labels or {})}}, 'spec': pod}}}


def gcs_put(local, obj):
    return ('T=$(curl -sf -H "Metadata-Flavor: Google" http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token'
            ' | jq -r .access_token) && curl -sf -X POST -H "Authorization: Bearer $T" -H "Content-Type: application/zstd"'
            f' --data-binary @{local} "https://storage.googleapis.com/upload/storage/v1/b/$BUCKET/o?uploadType=media&name={obj}" >/dev/null')


def gcs_get(obj, local):
    enc = obj.replace('/', '%2F')
    # Each step is its own command, so that set -e stops at the first failure (it does not stop inside an && chain).
    return ('T=$(curl -sS --fail-with-body -H "Metadata-Flavor: Google" http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token'
            ' | jq -er .access_token); '
            f'curl -sS --fail-with-body -H "Authorization: Bearer $T" -o {local}'
            f' "https://storage.googleapis.com/storage/v1/b/$BUCKET/o/{enc}?alt=media"; test -s {local}')


def prep_objects(c, side, backend, cfg, spot):
    src = c['sources'][side]
    out, obj = '/work/out.tar.zst', f'trees/{c["id"]}/{side}.tar.zst'
    objs, vols, mounts, env = [], [scratch('work', backend, '40Gi')], [{'name': 'work', 'mountPath': '/work'}], []
    if 'git_sha' in src:
        env.append({'name': 'PREP_MERGE_SHA', 'value': c['sources'][c['sides'][-1]].get('git_sha', src['git_sha'])})
        build = f'prep-n8n.sh {src["git_sha"]} {out}'
    else:                       # small demo trees, given as files in a ConfigMap
        cm = name('src', c['id'], side)
        blob = base64.b64encode(json.dumps(src['files']).encode()).decode()
        objs.append({'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': cm, 'namespace': NS, 'labels': TMP}, 'data': {'tree.b64': blob}})
        vols.append({'name': 'src', 'configMap': {'name': cm}})
        mounts.append({'name': 'src', 'mountPath': '/src', 'readOnly': True})
        build = ('python3 -c "import base64,json,os;f=json.loads(base64.b64decode(open(\'/src/tree.b64\').read()))\n'
                 'for p,t in f.items():\n d=os.path.join(\'/work/tree\',p);os.makedirs(os.path.dirname(d),exist_ok=True);open(d,\'w\').write(t)"'
                 ' && cd /work/tree && (curl -sfI -m 10 https://registry.npmjs.org >/dev/null && echo net=ok || echo net=none)'
                 ' && (test ! -f package.json || npm install --no-audit --no-fund --ignore-scripts)'
                 f" && (cd /work/tree && find . -mindepth 1 -maxdepth 1 -printf '%P\\0' | tar -cf - --null -T -) | zstd -q -o {out}"
                 f' && echo pack_bytes=$(stat -c %s {out})')
    if backend == 'gke':
        env.append({'name': 'BUCKET', 'value': cfg['bucket']})
        put = gcs_put(out, obj)
    else:
        vols.append({'name': 'store', 'persistentVolumeClaim': {'claimName': 'store'}})
        mounts.append({'name': 'store', 'mountPath': '/store'})
        put = f'mkdir -p /store/trees/{c["id"]} && cp {out} /store/{obj}'
    cont = {'name': 'prep', 'command': ['bash', '-c', f'set -e; {build}; {put}; echo stored={obj}'], 'env': env, 'volumeMounts': mounts}
    objs.append(job('prep', name('prep', c['id'], side), backend, cfg, [cont], vols, 'prep', DEADLINE['prep'],
                    {'lab/case': c['id'], 'lab/side': side}, spot))
    return objs


def case_file(c):
    return {'case': c['id'], 'sides': c['sides'], 'repeats': int(c.get('repeats', 1)), 'cmd': c['cmd'],
            'timeout': int(c.get('timeout', 600)), 'files': c.get('files') or {}}


def stage_objects(c, backend, cfg):
    pvc = name('case', c['id'])
    cm = name('case', c['id'])
    objs = [{'apiVersion': 'v1', 'kind': 'PersistentVolumeClaim', 'metadata': {'name': pvc, 'namespace': NS, 'labels': TMP},
             'spec': {'accessModes': ['ReadWriteOnce'], 'resources': {'requests': {'storage': c.get('disk', '20Gi')}},
                      **({'storageClassName': 'standard-rwo'} if backend == 'gke' else {})}},
            {'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': cm, 'namespace': NS, 'labels': TMP},
             'data': {'case.json': json.dumps(case_file(c))}}]
    vols = [{'name': 'case', 'persistentVolumeClaim': {'claimName': pvc}}, {'name': 'cfg', 'configMap': {'name': cm}}]
    mounts = [{'name': 'case', 'mountPath': '/case'}, {'name': 'cfg', 'mountPath': '/cfg', 'readOnly': True}]
    env = []
    if backend == 'gke':
        env.append({'name': 'BUCKET', 'value': cfg['bucket']})
        get = '; '.join(gcs_get(f'trees/{c["id"]}/{s}.tar.zst', f'/case/{s}.tar.zst') for s in c['sides'])
    else:
        vols.append({'name': 'store', 'persistentVolumeClaim': {'claimName': 'store', 'readOnly': True}})
        mounts.append({'name': 'store', 'mountPath': '/store', 'readOnly': True})
        get = '; '.join(f'cp /store/trees/{c["id"]}/{s}.tar.zst /case/' for s in c['sides'])
    cont = {'name': 'stage', 'command': ['bash', '-c', f'set -eo pipefail; {get}; cp /cfg/case.json /case/; ls -l /case'], 'env': env, 'volumeMounts': mounts}
    objs.append(job('stage', name('stage', c['id']), backend, cfg, [cont], vols, 'stage', DEADLINE['stage'], {'lab/case': c['id']}))
    return objs


def test_objects(c, backend, cfg, spot):
    k = case_file(c)
    deadline = min(3 * 3600, len(k['sides']) * k['repeats'] * (k['timeout'] + 180) + 300)
    vols = [{'name': 'case', 'persistentVolumeClaim': {'claimName': name('case', c['id']), 'readOnly': True}},
            scratch('repo', backend, c.get('disk', '20Gi'))]
    cont = {'name': 'test', 'command': ['run-case.sh', '/case'],
            'volumeMounts': [{'name': 'case', 'mountPath': '/case', 'readOnly': True}, {'name': 'repo', 'mountPath': '/repo'}]}
    return [job('test', name('test', c['id']), backend, cfg, [cont], vols, 'tester', deadline, {'lab/case': c['id']}, spot)]


# ---------- cluster calls ----------

def kubectl(*args, input_obj=None, check=True):
    inp = json.dumps({'apiVersion': 'v1', 'kind': 'List', 'items': input_obj}) if input_obj is not None else None
    p = subprocess.run(['kubectl', *args], input=inp, capture_output=True, text=True)
    if check and p.returncode != 0:
        sys.exit(f'kubectl {" ".join(args)} failed: {p.stderr.strip()}')
    return p.stdout


def apply(objs):
    kubectl('apply', '-f', '-', input_obj=objs)


def clean():
    kubectl('-n', NS, 'delete', 'job', '--all', '--wait=true', check=False)
    kubectl('-n', NS, 'delete', 'pvc,configmap', '-l', 'lab/tmp=1', '--wait=true', check=False)


PENDING_MAX = 20 * 60          # Autopilot needs some minutes for a new node. Longer than this = stuck (quota, disk, image).


def stuck_pods(pods, now, limit=PENDING_MAX):
    """Names of pods that have waited in Pending for longer than limit seconds."""
    t = lambda s: datetime.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
    return [p['metadata']['name'] for p in pods
            if p['status'].get('phase') == 'Pending' and now - t(p['metadata']['creationTimestamp']) > limit]


def wait_jobs(names, limit):
    """Wait until every job has finished. Returns {name: job status}. Stops the run when a pod is stuck in Pending."""
    end, done = time.time() + limit, {}
    while time.time() < end:
        open_jobs = [n for n in names if n not in done]
        if open_jobs:
            pods = json.loads(kubectl('-n', NS, 'get', 'pods', '-l', f'job-name in ({",".join(open_jobs)})', '-o', 'json'))['items']
            if stuck := stuck_pods(pods, time.time()):
                ev = kubectl('-n', NS, 'get', 'events', '--field-selector', f'involvedObject.name={stuck[0]}', check=False)
                sys.exit(f'pods stuck in Pending for more than {PENDING_MAX // 60} min: {stuck}\n{(ev or "")[-1500:]}')
        for n in names:
            if n in done:
                continue
            st = json.loads(kubectl('-n', NS, 'get', 'job', n, '-o', 'json'))['status']
            if st.get('succeeded') or st.get('failed'):
                done[n] = st
                print(f'  {n}: {"ok" if st.get("succeeded") else "FAILED"}', flush=True)
        if len(done) == len(names):
            return done
        time.sleep(10)
    sys.exit(f'jobs not done after {limit}s: {sorted(set(names) - set(done))}')


def job_secs(st):
    f = lambda s: datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))
    end = st.get('completionTime') or next((c['lastTransitionTime'] for c in st.get('conditions', []) if c['type'] == 'Failed'), None)
    return (f(end) - f(st['startTime'])).total_seconds() if end and st.get('startTime') else None


def cost(kind, secs, spot):
    cpu, mem = RES[kind]
    v = float(cpu[:-1]) / 1000 if cpu.endswith('m') else float(cpu)
    g = float(mem[:-2])
    return (v * PRICE['vcpu'] + g * PRICE['gib']) * secs / 3600 * (PRICE['spot_factor'] if spot else 1)


def logs(jname):
    return kubectl('-n', NS, 'logs', f'job/{jname}', '--tail=-1', check=False)


def rows_from_log(text, run_id, backend):
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    out = []
    for line in text.splitlines():
        if not line.startswith('LABRESULT '):
            continue
        r = json.loads(line[len('LABRESULT '):])
        o = re.sub(r'\x1b\[[0-9;]*m', '', r.pop('out'))           # as reviewer/run.py run_in_tree does before classify
        out.append({'run_id': run_id, 'backend': backend, 'case_id': r['case'], 'side': r['side'], 'repeat': r['repeat'], 'rc': r['rc'],
                    'verdict': ('network_open' if o.startswith('NETWORK OPEN') else 'unpack_failed') if r['rc'] is None else classify(r['rc'], o), 'tests_ran_ok': tests_ran_ok(o),
                    'secs': r['secs'], 'unpack_secs': r['unpack_secs'], 'out_tail': o[-2000:], 'recorded_at': now})
    return out


def majority(verdicts):
    best = max(set(verdicts), key=verdicts.count)
    return best if verdicts.count(best) * 2 > len(verdicts) else 'no_majority'


def summary(spec, rows):
    lines, agree, n = [], 0, 0
    for c in spec['cases']:
        for s in c['sides']:
            v = [r['verdict'] for r in rows if r['case_id'] == c['id'] and r['side'] == s]
            m = majority(v) if v else 'missing'
            exp = (c.get('expect') or {}).get(s)
            if exp:
                n += 1
                agree += m == exp
            lines.append(f'  {c["id"]:>8} {s:<6} {m:<12} runs={",".join(v) or "-"}' + (f'  expected={exp} {"OK" if m == exp else "DIFFERENT"}' if exp else ''))
    return lines, agree, n


# ---------- commands ----------

def bq_name(table):
    """Terraform gives project.dataset.table, the bq tool wants project:dataset.table."""
    return table.replace('.', ':', 1) if table.count('.') == 2 else table


def load_cfg(backend, args):
    if backend == 'kind':
        return {'image': args.image or 'lab-runner:dev'}
    out = json.loads(subprocess.run(['terraform', f'-chdir={os.path.join(HERE, "..", "terraform")}', 'output', '-json'],
                                    capture_output=True, text=True, check=True).stdout)
    v = {k: x['value'] for k, x in out.items()}
    if not v.get('bucket'):
        sys.exit('no cluster: run cloud/up.sh first')
    return {'image': args.image or v['runner_image'], 'bucket': v['bucket'],
            'bq_table': v['bq_results_table'], 'bq_prep_table': v['bq_prep_table'], 'project': v['project']}


def cmd_run(spec, backend, cfg, spot, out_dir):
    run_id = spec.get('run_id') or datetime.datetime.now().strftime('r%Y%m%d-%H%M%S')
    print(f'run {run_id} on {backend}, {len(spec["cases"])} cases', flush=True)
    t0 = time.time()
    clean()
    prep_objs = [o for c in spec['cases'] for s in c['sides'] for o in prep_objects(c, s, backend, cfg, spot)]
    apply(prep_objs)
    preps = wait_jobs([o['metadata']['name'] for o in prep_objs if o['kind'] == 'Job'], DEADLINE['prep'] + 600)
    prep_rows = []
    for c in spec['cases']:
        for s in c['sides']:
            n = name('prep', c['id'], s)
            lg = logs(n)
            g = lambda k: (re.findall(rf'{k}=(\d+)', lg) or [None])[-1]
            prep_rows.append({'run_id': run_id, 'backend': backend, 'case_id': c['id'], 'side': s, 'ok': bool(preps[n].get('succeeded')),
                              'job_secs': job_secs(preps[n]), 'prep_secs': g('prep_secs'), 'pack_bytes': g('pack_bytes'),
                              'install_rc': g('install_rc'), 'build_rc': g('build_rc'), 'log_tail': lg[-2000:]})
    kubectl('-n', NS, 'delete', 'pod', '-l', 'lab/role=prep', '--wait=false', check=False)   # frees their work disks
    ok_cases = [c for c in spec['cases'] if all(r['ok'] for r in prep_rows if r['case_id'] == c['id'])]
    stage_objs = [o for c in ok_cases for o in stage_objects(c, backend, cfg)]
    apply(stage_objs)
    stages = wait_jobs([o['metadata']['name'] for o in stage_objs if o['kind'] == 'Job'], DEADLINE['stage'] + 300)
    stage_logs = {c['id']: logs(name('stage', c['id'])) for c in ok_cases}
    for c in ok_cases:
        print(f"  stage {c['id']}: {'ok' if stages[name('stage', c['id'])].get('succeeded') else 'FAILED'}\n    "
              + stage_logs[c['id']][-800:].strip().replace('\n', '\n    '))
    staged = [c for c in ok_cases if stages[name('stage', c['id'])].get('succeeded')]
    test_objs = [o for c in staged for o in test_objects(c, backend, cfg, spot)]
    apply(test_objs)
    tests = wait_jobs([o['metadata']['name'] for o in test_objs], max(o['spec']['activeDeadlineSeconds'] for o in test_objs) + 600)
    rows = [r for c in staged for r in rows_from_log(logs(name('test', c['id'])), run_id, backend)]
    os.makedirs(out_dir, exist_ok=True)
    for fn, rs in ((f'{run_id}-results.jsonl', rows), (f'{run_id}-preps.jsonl', prep_rows)):
        with open(os.path.join(out_dir, fn), 'w') as f:
            f.writelines(json.dumps(r) + '\n' for r in rs)
    est = (sum(cost('prep', r['job_secs'] or 0, spot) for r in prep_rows) + sum(cost('stage', job_secs(s) or 0, False) for s in stages.values())
           + sum(cost('test', job_secs(s) or 0, spot) for s in tests.values()))
    lines, agree, n = summary(spec, rows)
    print('\n'.join(lines))
    print(f'same verdict as expected: {agree} of {n}' if n else 'no expected verdicts given')
    print(f'wall time {time.time() - t0:.0f}s; pod cost if this ran on Autopilot{" Spot" if spot else ""}: ${est:.2f} (list price, cluster fee and disks not included)')
    if backend == 'gke':
        for table, fn in ((cfg['bq_table'], f'{run_id}-results.jsonl'), (cfg['bq_prep_table'], f'{run_id}-preps.jsonl')):
            subprocess.run(['bq', '--headless', '--project_id', cfg['project'], 'insert', bq_name(table), os.path.join(out_dir, fn)], check=True)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--backend', choices=['kind', 'gke'], required=True)
    ap.add_argument('--image')
    ap.add_argument('--spot', action='store_true', help='GKE only: Spot pods (cheaper, can be stopped by Google)')
    ap.add_argument('--out', default=os.path.join(HERE, '..', 'results'))
    ap.add_argument('--print', action='store_true', help='print the manifests and stop')
    ap.add_argument('cases')
    ap.add_argument('command', choices=['up', 'run', 'down'])
    a = ap.parse_args(argv)
    spec = check_cases(json.load(open(a.cases)))
    cfg = load_cfg(a.backend, a)
    if a.print:
        objs = base_objects(a.backend, cfg) + [o for c in spec['cases'] for s in c['sides'] for o in prep_objects(c, s, a.backend, cfg, a.spot)] \
            + [o for c in spec['cases'] for o in stage_objects(c, a.backend, cfg) + test_objects(c, a.backend, cfg, a.spot)]
        print(json.dumps(objs, indent=1))
        return
    if a.command == 'up':
        apply(base_objects(a.backend, cfg))
    elif a.command == 'run':
        cmd_run(spec, a.backend, cfg, a.spot, a.out)
    else:
        kubectl('delete', 'namespace', NS, '--wait=true', check=False)


if __name__ == '__main__':
    main()
