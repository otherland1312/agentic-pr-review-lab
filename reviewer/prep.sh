#!/bin/bash
# Prepare the execution sandbox for one PR (network ON, separate container; agents never run here).
#   prep.sh <pr> <merge-sha>
# Result: $W/<pr>/repo = merge-commit tree, $W/<pr>/base = parent tree (git archive: no .git, no history),
# each with dependencies installed and the changed packages (+ their dependencies) built.
set -u
PR=$1; SHA=$2
G=$PROJECT_ROOT/bench-work/n8n-history; C=$PROJECT_ROOT/ci-work; W=$C/mx   # PROJECT_ROOT: root of the original project layout (see README)
OUT=$W/$PR; mkdir -p $OUT
# changed workspace packages -> turbo filters
PKGS=$(git -C $G show --name-only --format= $SHA | while read f; do d=$(dirname "$f")
  while [ "$d" != "." ] && ! git -C $G cat-file -e "$SHA:$d/package.json" 2>/dev/null; do d=$(dirname "$d"); done
  [ "$d" != "." ] && git -C $G show "$SHA:$d/package.json" | node -p 'JSON.parse(require("fs").readFileSync(0)).name'
done | sort -u)
# DB/entity/migration changes: their runnable tests live in packages/cli -> also build cli and its deps
if git -C $G show --name-only --format= $SHA | grep -qE '^packages/@n8n/db/|/migrations/|/entities/'; then PKGS=$(printf "%s\nn8n" "$PKGS" | sort -u); fi
echo "$PKGS" > $OUT/packages.txt
for side in repo base; do
  rev=$SHA; [ $side = base ] && rev=$SHA^
  T=$OUT/$side; s=$(date +%s)
  if [ ! -f $T/.prep-ok ]; then
    rm -rf $T; mkdir -p $T; git -C $G archive $rev | tar -x -C $T
    F=$(for p in $PKGS; do printf -- "--filter=%s... " "$p"; done)
    docker run --rm --user $(id -u):$(id -g) -e HOME=/tmp -e CI=true -e TURBO_TELEMETRY_DISABLED=1 \
      -v $C:$C -e npm_config_store_dir=$C/pnpm-store \
      -w $T --cpus 12 --memory 20g n8n-ci-runner:26.5.1 bash -c "
        V=\$(node -p 'require(\"./package.json\").packageManager.split(\"@\")[1]'); P=\"npx -y pnpm@\$V\"
        timeout 1500 \$P install --frozen-lockfile --ignore-scripts >/tmp/i.log 2>&1; echo install_rc=\$?; tail -3 /tmp/i.log
        timeout 600 \$P rebuild >/dev/null 2>&1; node scripts/prepare.mjs >/dev/null 2>&1
        for m in vite vitest; do [ -e node_modules/\$m ] || [ ! -e node_modules/.pnpm/node_modules/\$m ] || ln -s .pnpm/node_modules/\$m node_modules/\$m; done
        for d in node_modules/.pnpm/sqlite3@*/node_modules/sqlite3; do (cd \$d && npx -y node-gyp@11 rebuild --build-from-source >/tmp/g.log 2>&1; echo sqlite_rc=\$?); done
        timeout 2400 \$P turbo build $F --cache-dir=$C/turbo-cache --continue >/tmp/b.log 2>&1; echo build_rc=\$?; tail -15 /tmp/b.log; find . -path ./node_modules -prune -o -type l -lname '/*' -print | head -5 | sed 's/^/abs_symlink: /'" > $OUT/prep-$side.log 2>&1
    grep -q 'install_rc=0' $OUT/prep-$side.log && touch $T/.prep-ok
  fi
  echo "$PR $side $(grep -o 'install_rc=[0-9]*\|sqlite_rc=[0-9]*\|build_rc=[0-9]*\|Failed:.*' $OUT/prep-$side.log | tr '\n' ' ') $(( $(date +%s)-s ))s"
done
