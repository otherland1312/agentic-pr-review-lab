# Claude bridge: headless Claude Code on the Claude subscription, as an HTTP service for n8n.
# Internal to the compose network only (no published port).
FROM node:26.5.1-bookworm
RUN npm install -g @anthropic-ai/claude-code@2.1.289 && mkdir -p /work && chown node:node /work
USER node
WORKDIR /work
COPY server.mjs /app/server.mjs
CMD ["node", "/app/server.mjs"]
