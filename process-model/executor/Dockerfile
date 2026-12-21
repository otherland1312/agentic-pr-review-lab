# Executor: prepares PR checkouts and runs job plans in throwaway runner containers.
FROM node:24-alpine
RUN apk add --no-cache git docker-cli
WORKDIR /app
CMD ["node", "executor/server.mjs"]
