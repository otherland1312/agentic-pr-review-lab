#!/bin/bash
# The web page: the start page and the pictures that it shows. Usage: docs/site/build.sh FOLDER
set -euo pipefail
cd "$(dirname "$0")/../.."; out=$(realpath -m "$1")
mkdir -p "$out/img"; cp docs/site/index.html "$out/"; cp docs/img/* "$out/img/"
for l in $(grep -oE "(src|srcset|href)=\"[^\"#]+\"" "$out/index.html" | cut -d"\"" -f2 | grep -v "^https:"); do      # every file that it points to exists
  [ -e "$out/$l" ] || { echo "docs/site/index.html: $l does not exist"; exit 1; }
done
echo "$out/index.html"
