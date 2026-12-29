#!/bin/bash
# Test the cloud jobs on a local kind cluster: build the image, run the demo case, remove the cluster.
#   cloud/kind/test-on-kind.sh [cases.json]     (default: the demo case)
# Needs docker, kind and kubectl. Costs nothing and needs no cloud account.
set -eu
D=$(cd "$(dirname "$0")" && pwd)
CASES=${1:-$D/demo-cases.json}
KEEP=${KEEP_CLUSTER:-0}
docker build -q -t lab-runner:dev "$D/../image" >/dev/null
kind get clusters 2>/dev/null | grep -qx lab || kind create cluster --config "$D/kind.yaml" --wait 120s
[ "$KEEP" = 1 ] || trap 'kind delete cluster --name lab' EXIT
kind load docker-image lab-runner:dev --name lab
kubectl config use-context kind-lab >/dev/null
python3 -I "$D/../runner/labcloud.py" --backend kind "$CASES" up
python3 -I "$D/../runner/labcloud.py" --backend kind --out "$D/../results" "$CASES" run
