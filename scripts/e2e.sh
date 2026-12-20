#!/usr/bin/env bash
# Run the service-layer end-to-end test against an anonymous local Convex backend. Use inside an RWX sandbox:
#   RWX_ACCESS_TOKEN=... rwx sandbox exec -- bash projects/convex-reflex/scripts/e2e.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
if ! command -v node >/dev/null; then curl -fsSL https://nodejs.org/dist/v22.11.0/node-v22.11.0-linux-x64.tar.xz | tar -xJ -C "$HOME/.local" --strip-components=1; fi
npm install --silent 2>&1 | tail -2
uv sync -q --python 3.12
pkill -f "[c]onvex dev" || true; pkill -f "[c]onvex-local-backend" || true; sleep 3
export CONVEX_AGENT_MODE=anonymous CI=1
# convex/auth.config.ts reads WORKOS_CLIENT_ID; a placeholder is enough for the local backend.
npx convex env set WORKOS_CLIENT_ID e2e-placeholder >/dev/null 2>&1 || true
start_dev() {
  rm -f dev.log; nohup npx convex dev > dev.log 2>&1 &
  for i in $(seq 1 120); do grep -q "functions ready\|✖" dev.log && break; sleep 2; done
}
start_dev
if grep -q "WORKOS_CLIENT_ID was not set\|WORKOS_CLIENT_ID is used in auth config" dev.log; then
  # First push on a fresh local deployment: the deployment exists now, so the env var can be set; retry.
  pkill -f "[c]onvex dev" || true; sleep 2
  npx convex env set WORKOS_CLIENT_ID e2e-placeholder
  start_dev
fi
tail -8 dev.log
grep -q "functions ready" dev.log || { echo "convex dev did not become ready"; exit 2; }
export CONVEX_URL=$(grep -h '^CONVEX_URL' .env.local | head -1 | cut -d= -f2- | tr -d '"')
# Use the forked convex-py when scripts/build_convex_py.sh has produced a wheel (awaitable client calls).
if ls /tmp/wheels/convex-*.whl >/dev/null 2>&1; then uv pip install -q --reinstall --no-deps /tmp/wheels/convex-*.whl; fi
PYTHONPATH=. uv run --no-sync python tests/e2e_services.py
