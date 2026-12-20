#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
command -v uv >/dev/null || { curl -LsSf https://astral.sh/uv/install.sh | sh; export PATH="$HOME/.local/bin:$PATH"; }
rm -rf .venv && uv venv -q && . .venv/bin/activate
uv pip install -q --prerelease=allow mojo --index-url https://whl.modular.com/nightly/simple/ --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match
mojo --version
mojo build opt.mojo --emit shared-lib -o opt.so
python -I -c "
import sys; sys.path.insert(0,'.'); import opt
print(opt.mojo_optionals())
d = {'a': None, 'b': 0, 'c': ''}
for k in 'abcz': print(k, '->', opt.classify(d, k))
"
