#!/usr/bin/env bash
# Build the Python-importable bridge and run the golden programs through it. Run inside an RWX sandbox.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
[ -d .venv ] || { uv venv -q .venv && . .venv/bin/activate && uv pip install -q --prerelease=allow mojo --index-url https://whl.modular.com/nightly/simple/ --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match; }
. .venv/bin/activate
mojo build bridge.mojo --emit shared-lib -I . -o convexcore.so
python -I ../golden/run_golden.py "$PWD"
uv pip install -q pydantic
python ../python/test_model_codegen.py "$PWD" 
