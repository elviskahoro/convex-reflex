#!/usr/bin/env bash
# Self-hosted check (#13/#15): start deploy/docker-compose.native.yml, deploy the app's real convex/ functions with the
# admin key, then drive them with the Mojo engine (anonymous rejected, signed-in via admin impersonation works).
#   rwx sandbox exec -- bash scripts/native_docker.sh      (needs Docker; starts dockerd if it is not running)
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
if ! command -v node >/dev/null; then curl -fsSL https://nodejs.org/dist/v22.11.0/node-v22.11.0-linux-x64.tar.xz | tar -xJ -C "$HOME/.local" --strip-components=1; fi
CORE=vendors/convex-orm/core
[ -d $CORE/.venv ] || { uv venv -q $CORE/.venv && . $CORE/.venv/bin/activate && uv pip install -q --prerelease=allow mojo --index-url https://whl.modular.com/nightly/simple/ --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match; }
bash scripts/build_native.sh
sudo docker info >/dev/null 2>&1 || { (sudo nohup dockerd > /tmp/dockerd.log 2>&1 &); for i in $(seq 1 30); do sudo docker info >/dev/null 2>&1 && break; sleep 1; done; }
COMPOSE="sudo docker compose -f deploy/docker-compose.native.yml"
$COMPOSE down -v >/dev/null 2>&1 || true
$COMPOSE up -d
for i in $(seq 1 60); do curl -sf http://127.0.0.1:3210/version >/dev/null && break; sleep 2; done
curl -sf http://127.0.0.1:3210/version && echo
KEY=$($COMPOSE exec -T backend ./generate_admin_key.sh | grep -v '^Admin key' | tail -1 | tr -d '\r')
export CONVEX_SELF_HOSTED_URL=http://127.0.0.1:3210 CONVEX_SELF_HOSTED_ADMIN_KEY="$KEY"
npm install --silent 2>&1 | tail -1
mv .env.local /tmp/env.local.bak 2>/dev/null || true
npx convex env set WORKOS_CLIENT_ID e2e-placeholder
npx convex deploy -y 2>&1 | tail -3
CONVEX_URL=http://127.0.0.1:3210 ADMIN_KEY="$KEY" python3 native/test_selfhosted.py
$COMPOSE down -v >/dev/null 2>&1
