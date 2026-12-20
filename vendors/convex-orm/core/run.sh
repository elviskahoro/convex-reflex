#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
rm -rf .venv && uv venv -q && . .venv/bin/activate
uv pip install -q --prerelease=allow mojo --index-url https://whl.modular.com/nightly/simple/ --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match
mojo --version
mojo run -I . test_value.mojo
mojo run -I . test_store.mojo
mojo run -I . test_eval.mojo
