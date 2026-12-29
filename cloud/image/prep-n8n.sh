#!/bin/bash
# Prepare one n8n tree for the tests: the same steps as reviewer/prep.sh, but in a cloud job.
#   prep-n8n.sh <sha> <out.tar.zst>
# Runs only n8n's own install and build. No code from an AI runs here.
# Packs the tree (no .git) to <out.tar.zst>. Exit code 0 only when the install worked.
set -u
SHA=$1; OUT=$2
SRC=/work/n8n; T=/work/tree
git clone --quiet --filter=blob:none --no-checkout https://github.com/n8n-io/n8n.git "$SRC" || exit 3
# changed workspace packages of the merge commit -> turbo filters (same rule as reviewer/prep.sh)
MERGE=${PREP_MERGE_SHA:-$SHA}
PKGS=$(git -C "$SRC" show --name-only --format= "$MERGE" | while read -r f; do d=$(dirname "$f")
  while [ "$d" != "." ] && ! git -C "$SRC" cat-file -e "$MERGE:$d/package.json" 2>/dev/null; do d=$(dirname "$d"); done
  [ "$d" != "." ] && git -C "$SRC" show "$MERGE:$d/package.json" | node -p 'JSON.parse(require("fs").readFileSync(0)).name'
done | sort -u)
if git -C "$SRC" show --name-only --format= "$MERGE" | grep -qE '^packages/@n8n/db/|/migrations/|/entities/'; then PKGS=$(printf "%s\nn8n" "$PKGS" | sort -u); fi
mkdir -p "$T"; git -C "$SRC" archive "$SHA" | tar -x -C "$T" || exit 3
rm -rf "$SRC"
cd "$T" || exit 3
V=$(node -p 'require("./package.json").packageManager.split("@")[1]'); P="npx -y pnpm@$V"
s=$(date +%s)
timeout 1500 $P install --frozen-lockfile --ignore-scripts >/tmp/i.log 2>&1; irc=$?; echo "install_rc=$irc"; tail -3 /tmp/i.log
timeout 600 $P rebuild >/dev/null 2>&1; node scripts/prepare.mjs >/dev/null 2>&1
for m in vite vitest; do [ -e node_modules/$m ] || [ ! -e node_modules/.pnpm/node_modules/$m ] || ln -s .pnpm/node_modules/$m node_modules/$m; done
for d in node_modules/.pnpm/sqlite3@*/node_modules/sqlite3; do [ -d "$d" ] && (cd "$d" && npx -y node-gyp@11 rebuild --build-from-source >/tmp/g.log 2>&1; echo "sqlite_rc=$?"); done
F=$(for p in $PKGS; do printf -- "--filter=%s... " "$p"; done)
timeout 2400 $P turbo build $F --continue >/tmp/b.log 2>&1; echo "build_rc=$?"; tail -15 /tmp/b.log
echo "prep_secs=$(( $(date +%s) - s ))"
[ "$irc" = 0 ] || exit 4
s=$(date +%s)
(cd "$T" && find . -mindepth 1 -maxdepth 1 -printf '%P\0' | tar -cf - --null -T -) | zstd -q -T0 -3 -o "$OUT" || exit 5   # no entry for the root folder
echo "pack_secs=$(( $(date +%s) - s )) pack_bytes=$(stat -c %s "$OUT")"
