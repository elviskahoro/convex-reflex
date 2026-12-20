#!/usr/bin/env bash
# Run the Mojo query spike (native/) against an anonymous local Convex backend (#15).
#   rwx sandbox exec -- bash scripts/native_spike.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
if ! command -v node >/dev/null; then curl -fsSL https://nodejs.org/dist/v22.11.0/node-v22.11.0-linux-x64.tar.xz | tar -xJ -C "$HOME/.local" --strip-components=1; fi
CORE=vendors/convex-orm/core
[ -d $CORE/.venv ] || { uv venv -q $CORE/.venv && . $CORE/.venv/bin/activate && uv pip install -q --prerelease=allow mojo --index-url https://whl.modular.com/nightly/simple/ --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match; }
. $CORE/.venv/bin/activate
( cd native && mojo build -I . query_spike.mojo -o /tmp/query_spike )
npm install --silent 2>&1 | tail -1
export CONVEX_AGENT_MODE=anonymous CI=1
pkill -f "[c]onvex dev" || true; pkill -f "[c]onvex-local-backend" || true; sleep 2
rm -f dev.log; nohup npx convex dev > dev.log 2>&1 &
for i in $(seq 1 60); do grep -q "functions ready\|✖" dev.log && break; sleep 2; done
if grep -q "WORKOS_CLIENT_ID" dev.log && ! grep -q "functions ready" dev.log; then
  pkill -f "[c]onvex dev" || true; sleep 2; npx convex env set WORKOS_CLIENT_ID e2e-placeholder
  rm -f dev.log; nohup npx convex dev > dev.log 2>&1 &
  for i in $(seq 1 60); do grep -q "functions ready\|✖" dev.log && break; sleep 2; done
fi
grep -q "functions ready" dev.log || { tail -10 dev.log; exit 2; }
URL=$(grep -h '^CONVEX_URL' .env.local | head -1 | cut -d= -f2- | tr -d '"')
HP=${URL#http://}
out=$(/tmp/query_spike "${HP%%:*}" "${HP##*:}" generated:list_tasks)
echo "mojo -> convex: $out"
echo "$out" | grep -q '"status":"success"' && echo "SPIKE PASS" || { echo "SPIKE FAIL"; exit 1; }
pkill -f "[c]onvex dev" || true; pkill -f "[c]onvex-local-backend" || true
