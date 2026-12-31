#!/usr/bin/env bash
# Mojo evaluator vs real Convex over generated TS. Run inside an RWX sandbox from the repo root.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
if ! command -v node >/dev/null; then curl -fsSL https://nodejs.org/dist/v22.11.0/node-v22.11.0-linux-x64.tar.xz | tar -xJ -C "$HOME/.local" --strip-components=1; fi
CORE=../../core
# 1. build the Mojo bridge (value model + evaluator + TS emitter)
[ -d $CORE/.venv ] || { uv venv -q $CORE/.venv && . $CORE/.venv/bin/activate && uv pip install -q --prerelease=allow mojo --index-url https://whl.modular.com/nightly/simple/ --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match; }
( . $CORE/.venv/bin/activate && cd $CORE && mojo build bridge.mojo --emit shared-lib -I . -o convexcore.so )
# 2. generate TS for every golden program
uv venv -q --clear .venv-py && . .venv-py/bin/activate && uv pip install -q convex pydantic
python - <<PY
import sys; sys.path.insert(0, "$CORE"); sys.path.insert(1, "../../golden")
import convexcore; from programs import PROGRAMS, SCHEMA
from fuzz import build; PROGRAMS.update(build(seed=int(__import__("os").environ.get("FUZZ_SEED", 7)), n=int(__import__("os").environ.get("FUZZ_N", 60)))[0])
sys.path.insert(2, "."); from model_live import MODEL_PROGRAMS; PROGRAMS.update(MODEL_PROGRAMS)
_x = convexcore.expand(PROGRAMS, SCHEMA)
open("convex/generated.ts", "w").write(convexcore.emit_module(_x["programs"], _x["schema"]))
import shutil; shutil.copyfile("../../python/convex_orm/rt.ts", "convex/_rt.ts")
PY
# 3. start a local Convex backend with the generated functions
npm install --silent 2>&1 | tail -2
pkill -f "[c]onvex dev" || true; pkill -f "[c]onvex-local-backend" || true; sleep 3
export CONVEX_AGENT_MODE=anonymous CI=1
rm -f dev.log; nohup npx convex dev > dev.log 2>&1 &
for i in $(seq 1 120); do grep -q "functions ready\|✖\|rror" dev.log && break; sleep 2; done
tail -20 dev.log
grep -q "functions ready" dev.log || { echo "convex dev did not become ready"; exit 2; }
URL=$(grep -h CONVEX_URL .env.local | head -1 | cut -d= -f2- | tr -d '"')
CONVEX_URL="$URL" python harness.py
CONVEX_URL="$URL" python probe9.py || true
CONVEX_URL="$URL" python probe5.py || true
CONVEX_URL="$URL" python probe6.py
CONVEX_URL="$URL" python probe10.py || true
CONVEX_URL="$URL" python probe11.py || true
CONVEX_URL="$URL" python probe12.py || true
CONVEX_URL="$URL" python probe13.py || true
CONVEX_URL="$URL" python probe14.py
CONVEX_URL="$URL" python probe7.py
CONVEX_URL="$URL" python probe8.py
CONVEX_URL="$URL" python probe15.py
