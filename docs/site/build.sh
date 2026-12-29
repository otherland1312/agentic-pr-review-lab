#!/bin/bash
# The web page: the start page and the pictures that it shows. Usage: docs/site/build.sh FOLDER
# Fails when a local file that the page points to (src, srcset, href, og:image) is missing.
set -euo pipefail
[ -n "${1:-}" ] || { echo "usage: docs/site/build.sh FOLDER"; exit 2; }
cd "$(dirname "$0")/../.."; out=$(realpath -m "$1")
[ "$out" != "/" ] || { echo "docs/site/build.sh: will not use / as the output folder"; exit 2; }
repo=$(pwd -P)
# Refuse folders whose deletion would hit the repo, the home folder or a parent. Inside the repo only _site/ is allowed.
case "$repo/" in "$out"/*) echo "docs/site/build.sh: $out holds the repo, refused"; exit 2;; esac
[ "$out" != "$(realpath -m "$HOME")" ] || { echo "docs/site/build.sh: will not use the home folder"; exit 2; }
case "$out/" in "$repo"/*) case "$out/" in "$repo/_site/"*) ;; *) echo "docs/site/build.sh: inside the repo only _site/ is allowed"; exit 2;; esac;; esac
rm -rf "$out"; mkdir -p "$out/img"; cp docs/site/index.html "$out/"; cp docs/img/* "$out/img/"
page_url="https://otherland1312.github.io/agentic-pr-review-lab/"
{ grep -oE '(src|srcset|href)="[^"]+"' "$out/index.html"; grep -oE 'property="og:image" content="[^"]+"' "$out/index.html" | sed 's/.*content=//'; } \
  | sed -E 's/^[a-z]+=//' | tr -d '"' | while read -r link; do
  link=${link#"$page_url"}                       # the page's own address points into this folder
  case "$link" in ""|"#"*|*:*) continue ;; esac  # anchors, and links with a scheme (https:, mailto:)
  file=${link%%#*}
  [ -e "$out/$file" ] || { echo "docs/site/index.html: $file does not exist"; exit 1; }
done
echo "$out/index.html"
