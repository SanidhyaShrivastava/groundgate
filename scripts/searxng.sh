#!/usr/bin/env bash
# Start/stop the local SearxNG. Its secret lives OUTSIDE the repo (never commit secrets):
#   ~/.config/groundgate/searxng.env   containing   SEARXNG_SECRET=<random hex>   (created on first run, mode 600)
set -euo pipefail
cd "$(dirname "$0")/.."
ENV_FILE="${GROUNDGATE_SEARXNG_ENV:-$HOME/.config/groundgate/searxng.env}"
if [ ! -f "$ENV_FILE" ]; then
  mkdir -p "$(dirname "$ENV_FILE")"; ( umask 077; printf 'SEARXNG_SECRET=%s\n' "$(openssl rand -hex 32)" > "$ENV_FILE" )
fi
cmd=("${@:-up}")
[ "${cmd[0]}" = "up" ] && cmd+=(-d)
docker compose --env-file "$ENV_FILE" "${cmd[@]}"
