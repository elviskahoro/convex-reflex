#!/usr/bin/env bash
# Benchmark cloud vs local/self-hosted backends with the same code (#14).
#   Local backend (RWX sandbox): rwx sandbox exec -- bash scripts/bench/bench.sh
#   Any deployment:              CONVEX_URL=https://x.convex.cloud CONVEX_DEPLOY_KEY=... bash scripts/bench/bench.sh --remote
set -euo pipefail
cd "$(dirname "$0")/../.."
SRC=$PWD/scripts/bench
export PATH="$HOME/.local/bin:$PATH"
if ! command -v node >/dev/null; then curl -fsSL https://nodejs.org/dist/v22.11.0/node-v22.11.0-linux-x64.tar.xz | tar -xJ -C "$HOME/.local" --strip-components=1; fi
W=/tmp/convexbench; rm -rf $W; mkdir -p $W/convex; cd $W
printf '{"name":"bench","private":true,"type":"module","dependencies":{"convex":"^1.17.0"}}' > package.json
npm install --silent 2>&1 | tail -1
cp $SRC/bench.ts $SRC/schema.ts convex/; cp $SRC/run.mjs .
if [ "${1:-}" = "--remote" ]; then
  npx convex deploy -y >/dev/null; CONVEX_URL=$CONVEX_URL node run.mjs; exit
fi
pkill -f "[c]onvex dev" || true; pkill -f "[c]onvex-local-backend" || true; sleep 2
export CONVEX_AGENT_MODE=anonymous CI=1
rm -f dev.log; nohup npx convex dev > dev.log 2>&1 &
for i in $(seq 1 120); do grep -q "functions ready\|✖" dev.log && break; sleep 2; done
grep -q "functions ready" dev.log || { tail -20 dev.log; exit 2; }
export CONVEX_URL=$(grep -h '^CONVEX_URL' .env.local | head -1 | cut -d= -f2- | tr -d '"')
node run.mjs
pkill -f "[c]onvex dev" || true; pkill -f "[c]onvex-local-backend" || true
