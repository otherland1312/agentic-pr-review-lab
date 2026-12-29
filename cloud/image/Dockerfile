# Test runner image for the cloud jobs. Same toolchain as process-model/executor/runner.Dockerfile
# (n8n CI: node 26.5.1, pnpm from packageManager), plus curl and zstd to move the prepared trees.
FROM node:26.5.1-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends git python3 build-essential jq curl zstd ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g pnpm@12.4.2 --allow-scripts=pnpm && pnpm --version
ENV CI=true GITHUB_ACTIONS=true PNPM_HOME=/pnpm-home TURBO_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1 HOME=/tmp
COPY prep-n8n.sh run-case.sh /usr/local/bin/
USER 1000:1000
WORKDIR /work
