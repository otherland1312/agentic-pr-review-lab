# attr-service: our frozen bug attribution v3 as an HTTP service for the n8n workflow "Bug attribution".
# Claude Code on the Claude subscription (CLAUDE_CODE_OAUTH_TOKEN), same CLI version as the host. Python 3 and git come with the base image.
# Internal to the compose network only (no published port).
FROM node:26.5.1-bookworm
RUN npm install -g @anthropic-ai/claude-code@2.1.300
USER node
# PROJECT_ROOT comes from docker-compose.yml (same path as on the host).
CMD ["sh", "-c", "exec python3 \"$PROJECT_ROOT/n8n/attr-service/attr_service.py\" --host 0.0.0.0"]
