#!/usr/bin/env bash
# Mojo engine tests (#15): JSON codec unit tests, then the websocket sync spike against a real local backend
# (scratch project from scripts/bench, so the app's auth-gated functions are untouched).
#   rwx sandbox exec -- bash scripts/native_sync.sh
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
if ! command -v node >/dev/null; then curl -fsSL https://nodejs.org/dist/v22.11.0/node-v22.11.0-linux-x64.tar.xz | tar -xJ -C "$HOME/.local" --strip-components=1; fi
CORE=vendors/convex-orm/core
[ -d $CORE/.venv ] || { uv venv -q $CORE/.venv && . $CORE/.venv/bin/activate && uv pip install -q --prerelease=allow mojo --index-url https://whl.modular.com/nightly/simple/ --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match; }
. $CORE/.venv/bin/activate
( cd native && mojo run -I . test_json.mojo && mojo build -I . sync_spike.mojo -o /tmp/sync_spike ) && bash scripts/build_native.sh
W=/tmp/convexsync; rm -rf $W; mkdir -p $W/convex; cd $W
printf '{"name":"s","private":true,"dependencies":{"convex":"^1.17.0"}}' > package.json
npm install --silent 2>&1 | tail -1
cp $ROOT/scripts/bench/bench.ts $ROOT/scripts/bench/schema.ts convex/
pkill -f "[c]onvex dev" || true; pkill -f "[c]onvex-local-backend" || true; sleep 2
export CONVEX_AGENT_MODE=anonymous CI=1
rm -f dev.log; nohup npx convex dev > dev.log 2>&1 &
for i in $(seq 1 60); do grep -q "functions ready\|✖" dev.log && break; sleep 2; done
grep -q "functions ready" dev.log || { tail -10 dev.log; exit 2; }
URL=$(grep -h '^CONVEX_URL' .env.local | head -1 | cut -d= -f2- | tr -d '"'); HP=${URL#http://}
/tmp/sync_spike "${HP%%:*}" "${HP##*:}"
PYTHONPATH=$ROOT/vendors/convex-orm/python CONVEX_URL="$URL" python3 $ROOT/native/test_client.py
pkill -f "[c]onvex dev" || true; pkill -f "[c]onvex-local-backend" || true
