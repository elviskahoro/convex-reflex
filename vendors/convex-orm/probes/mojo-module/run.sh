#!/usr/bin/env bash
# Build probe.mojo as a Python extension with Mojo nightly and import it. Run inside an RWX sandbox.
set -euo pipefail
cd "$(dirname "$0")"
command -v uv >/dev/null || { curl -LsSf https://astral.sh/uv/install.sh | sh; export PATH="$HOME/.local/bin:$PATH"; }
rm -rf .venv && uv venv -q && . .venv/bin/activate
uv pip install -q --prerelease=allow mojo --index-url https://whl.modular.com/nightly/simple/ --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match
mojo --version
mojo build probe.mojo --emit shared-lib -o probe.so
python -I -c "import sys; sys.path.insert(0,'.'); import probe; print('add_one(41) =', probe.add_one(41))"
