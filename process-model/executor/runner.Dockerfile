# Job runner image: mirrors n8n's CI toolchain (setup-nodejs default node 26.5.1, pnpm from packageManager).
FROM node:26.5.1-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends git python3 build-essential jq && rm -rf /var/lib/apt/lists/* \
 && npm install -g pnpm@12.4.2 --allow-scripts=pnpm && pnpm --version
ENV CI=true GITHUB_ACTIONS=true PNPM_HOME=/pnpm-home TURBO_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1
WORKDIR /w
