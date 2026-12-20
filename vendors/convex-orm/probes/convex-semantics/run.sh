#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
if ! command -v node >/dev/null; then
  curl -fsSL https://nodejs.org/dist/v22.11.0/node-v22.11.0-linux-x64.tar.xz | tar -xJ -C "$HOME/.local" --strip-components=1
fi
node --version
npm install --silent 2>&1 | tail -2
pkill -f "[c]onvex dev" || true; pkill -f "[c]onvex-local-backend" || true; sleep 3
export CONVEX_AGENT_MODE=anonymous CI=1
rm -f dev.log; nohup npx convex dev > dev.log 2>&1 &
for i in $(seq 1 90); do grep -q "functions ready" dev.log && break; sleep 2; done
tail -15 dev.log
URL=$(grep -h CONVEX_URL .env.local | head -1 | cut -d= -f2- | tr -d '"')
echo "CONVEX_URL=$URL"
uv venv -q --clear .venv-py && . .venv-py/bin/activate && uv pip install -q convex
CONVEX_URL="$URL" python "${PROBE:-probe.py}"
