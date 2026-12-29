#!/bin/bash
# One command for a cloud run: build, run the cases, remove the cluster parts again (also on error or Ctrl-C).
#   cloud/run.sh CASES.json [--spot]
set -eu
D=$(cd "$(dirname "$0")" && pwd)
trap '"$D/down.sh"' EXIT
"$D/up.sh"
python3 -I "$D/runner/labcloud.py" --backend gke "$1" up
python3 -I "$D/runner/labcloud.py" --backend gke ${2:-} --out "$D/results" "$1" run
