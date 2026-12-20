#!/usr/bin/env bash
# Prove generated auth checks: a program using `viewer()` must reject anonymous callers on a real local Convex backend.
# Runs in an RWX sandbox (needs Mojo for codegen): rwx sandbox exec -- bash scripts/e2e_auth.sh
# Uses a scratch project under /tmp so the repo's convex/ is never touched.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
if ! command -v node >/dev/null; then curl -fsSL https://nodejs.org/dist/v22.11.0/node-v22.11.0-linux-x64.tar.xz | tar -xJ -C "$HOME/.local" --strip-components=1; fi
CORE=vendors/convex-orm/core
[ -d $CORE/.venv ] || bash scripts/codegen.sh --check >/dev/null 2>&1 || true   # builds the Mojo venv + bridge
. $CORE/.venv/bin/activate; uv pip install -q "pydantic>=2" convex
W=/tmp/authtest; rm -rf $W; mkdir -p $W/convex; cd $W
printf '{"name":"authtest","private":true,"dependencies":{"convex":"^1.17.0"}}' > package.json
npm install --silent 2>&1 | tail -1
cp $ROOT/vendors/convex-orm/python/test_auth_flag.py $W/auth_model.py
PYTHONPATH=$ROOT/vendors/convex-orm/python:$W python -m convex_orm.codegen --module auth_model --out convex --bridge $ROOT/$CORE
grep -q "unauthenticated" convex/generated.ts || { echo "FAIL generated code has no identity check"; exit 1; }
rm -f dev.log; CONVEX_AGENT_MODE=anonymous CI=1 nohup npx convex dev > dev.log 2>&1 &
for i in $(seq 1 120); do grep -q "functions ready\|✖" dev.log && break; sleep 2; done
grep -q "functions ready" dev.log || { tail -20 dev.log; echo "FAIL convex dev not ready"; exit 2; }
set +e
out=$(npx convex run generated:mine 2>&1); echo "$out" | grep -q "unauthenticated" && echo "PASS anonymous query rejected" || { echo "FAIL anonymous query not rejected: $out"; bad=1; }
out=$(npx convex run generated:add '{"text":"x"}' 2>&1); echo "$out" | grep -q "unauthenticated" && echo "PASS anonymous mutation rejected" || { echo "FAIL anonymous mutation not rejected: $out"; bad=1; }
out=$(npx convex run generated:anyone 2>&1); echo "$out" | grep -q "unauthenticated" && { echo "FAIL unauthenticated function was gated"; bad=1; } || echo "PASS function without viewer() stays open"
pkill -f "[c]onvex dev"; pkill -f "[c]onvex-local-backend"
[ -z "${bad:-}" ] && echo "AUTH E2E: ALL PASS" || { echo "AUTH E2E: FAIL"; exit 1; }
