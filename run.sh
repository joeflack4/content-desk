#!/bin/bash
# Starts Content Desk: installs what's missing, builds the interface if it changed, then serves it.
# The app reads what's new on GitHub and on disk by itself, at the start and every 30 minutes.
# run.sh demo shows it with example content. autostart.sh makes macOS run this at login.
set -e
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"   # at login, macOS gives a short one
command -v uv >/dev/null || { echo "Install uv first: https://docs.astral.sh/uv/"; exit 1; }
command -v npm >/dev/null || { echo "Install Node.js first: https://nodejs.org/"; exit 1; }

build() {
  cd web
  if [ ! -d node_modules ] || [ package-lock.json -nt node_modules/.package-lock.json ]; then npm ci --silent; fi
  npm run build --silent
}

# Without a network, what's already installed is good enough.
uv sync -q --no-dev || [ -x .venv/bin/desk ]
if [ ! -f web/dist/index.html ] || [ -n "$(find web/src web/index.html web/package-lock.json web/vite.config.ts -newer web/dist/index.html)" ]; then
  (build) || { [ -f web/dist/index.html ] && echo "The interface couldn't be built. Using the last one"; }
fi
if [ "$1" = demo ]; then exec .venv/bin/desk "$@"; fi
exec .venv/bin/desk serve "$@"
