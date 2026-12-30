# Test jobs on Kubernetes

The review agents can write a test that shows the bug they suspect. This folder runs those finished tests as
Kubernetes jobs, on a local [kind](https://kind.sigs.k8s.io/) cluster or on Google Kubernetes Engine (GKE) Autopilot.
The agents and all model calls stay on the PC. The cluster only runs tests.

The lab does not need the cloud: 34 cases run on one PC. The cloud gives more repeats in parallel, and code that an AI
wrote runs away from the PC. Status: tested on kind, and run once on GKE on 30 December 2026 with one n8n case (results below).

## How a run works

| Job | What it does | Network | Rights in Google Cloud | Code from an AI |
|---|---|---|---|---|
| prep | gets n8n at one commit, installs and builds it (same steps as [`reviewer/prep.sh`](../reviewer/prep.sh)), packs the tree | internet | write trees to the bucket | never |
| stage | copies the trees of one case and the case file to a disk | Google APIs only | read trees | never |
| test | unpacks each tree, adds the stored test, runs it N times, prints one result line for each run | none | none, and no Kubernetes token | yes |

[`runner/labcloud.py`](runner/labcloud.py) makes the jobs, waits, reads the result lines from the pod logs and judges each
run with the rules of `classify()` in [`reviewer/run.py`](../reviewer/run.py). It writes the rows to a local JSONL file
and, on GKE, to BigQuery with the operator's own login. No job writes to BigQuery.

Each job has a time limit, no retry, a CPU and memory limit, a non-root user and a read-only root file system. The
namespace enforces the Kubernetes "restricted" pod security level, and a network rule blocks all traffic that no other
rule allows. That rule can start to work some seconds after the pod: in the first kind test, the first of three runs in a
pod still reached the internet. So a test pod first tries to reach three public addresses, and runs no test until all of
them fail. After 90 seconds it gives up, and its runs get the verdict `network_open`.

## Try it on your PC

Needs docker, kind and kubectl. Costs nothing and needs no cloud account.

```
cloud/kind/test-on-kind.sh
```

It builds the image, makes a cluster, runs [the demo case](kind/demo-cases.json) and removes the cluster. The demo has an
old version with a bug and a new version without it. Expected result:

```
      demo old    assertion    runs=assertion,assertion,assertion  expected=assertion OK
      demo new    pass         runs=pass,pass,pass  expected=pass OK
same verdict as expected: 2 of 2
```

The demo test also checks that the test pod has no network.

Offline tests of the runner: `python3 cloud/runner/test_labcloud.py`.

## Run on GKE

These steps cost money.

1. Make a Google Cloud project, link a billing account, install `gcloud` and log in.
2. Copy `terraform/terraform.tfvars.example` to `terraform/terraform.tfvars` and fill it in.
3. `cloud/run.sh CASES.json` builds the cluster (Terraform shows the plan and asks), pushes the image, runs the cases,
   and then removes the cluster, the NAT, the DNS zone and the bucket, also after an error. Add `--spot` for Spot pods.
4. `cloud/down.sh --all` removes everything, also the results dataset, the registry and the budget alert.

The budget alert only sends mail at 50, 90 and 100 percent. It does not stop spending. The removal at the end of
`run.sh` does that. It also deletes the disks of the volumes, because deleting a cluster leaves them behind.

### First GKE run, 30 December 2026

Case: n8n bug brought in by PR 41716 and fixed by PR 43366. The test is the fix's own test file. It ran 3 times on the
code before the fix and 3 times after it, in europe-west3.

| Side | Verdict, 3 runs | What the output says |
|---|---|---|
| before the fix | assertion, assertion, assertion | `AssertionError` in the test the fix added |
| after the fix | pass, pass, pass | 239 of 239 tests pass |

A demo case in the same run also gave its 2 expected verdicts. Wall time 27 minutes, of which about 11 minutes were the
two n8n builds and about 9 minutes the 6 test runs. All six tries of the day cost about $1 at list price (the bill
arrives a day later). The first five tries found these faults, each now fixed and, where code changed, tested:

- Terraform made the node service account before the IAM API was on.
- The stage job reported success after a failed download: `set -e` does not stop inside an `&&` chain.
- A new project has 500 GB of SSD in the region. Finished build pods kept their 40 GB disks, so the test disk got no
  space. The runner now deletes build pods after it reads their logs.
- A pod that waits for a disk could hold the run for hours. The runner now stops (and so removes the cluster) when a pod
  waits in Pending for more than 20 minutes.
- Deleting the cluster left 9 volume disks (208 GB) behind. `down.sh` now deletes them.

## Cost

Estimates from Autopilot list prices ($0.0445 per vCPU hour, $0.0049225 per GiB hour, read on 29 December 2026, prices
can differ by region).

| Part | Size | Per hour | Measured time |
|---|---|---|---|
| prep pod | 12 vCPU, 20 GiB | $0.63 | about 10.5 min per side on GKE with a cold cache (install and build 3.5 to 5.5 min, the rest is clone, pack and upload). 80 s median on the PC with a warm cache. |
| test pod | 4 vCPU, 12 GiB | $0.24 | about 85 s per run on n8n: 60 s to unpack the tree, 23 s for the test file |
| cluster fee | one Autopilot cluster | $0.10 | covered by the free tier credit of $74.40 a month |

For 34 cases with 3 repeats per side this gives about $0.22 of prep (two sides) and $0.04 of test time per case, so about $9 for
all 34, plus small amounts for the NAT, disks and storage.

## What may go to the cloud

Only public code and the tests that the agents wrote for public PRs. Cases that touch enterprise files (`.ee.`) and
cases with a security finding stay on the PC. The held-back set 5 stays on the PC until its scored run.
