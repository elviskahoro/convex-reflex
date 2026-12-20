#!/usr/bin/env bash
# Regenerate convex/schema.ts, convex/generated.ts and convex/_rt.ts from web/tasks_model.py.
# The TS emitter is in the Mojo core of ../convex-orm, so run this where Mojo nightly is available
# (an RWX sandbox):  rwx sandbox exec -- bash projects/convex-reflex/scripts/codegen.sh
# `--check` generates into a temp dir and fails if the committed files differ (no git needed).
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
CORE=vendors/convex-orm/core
[ -d $CORE/.venv ] || { uv venv -q $CORE/.venv && . $CORE/.venv/bin/activate && uv pip install -q --prerelease=allow mojo --index-url https://whl.modular.com/nightly/simple/ --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match; }
( . $CORE/.venv/bin/activate && cd $CORE && mojo build bridge.mojo --emit shared-lib -I . -o convexcore.so )
. $CORE/.venv/bin/activate
uv pip install -q "pydantic>=2"  # convex_orm.model needs pydantic
if [ "${1:-}" = "--check" ]; then
  tmp=$(mktemp -d)
  PYTHONPATH=vendors/convex-orm/python python -m convex_orm.codegen --module web.tasks_model --out "$tmp" --bridge $CORE
  for f in schema.ts generated.ts _rt.ts; do
    diff -u "convex/$f" "$tmp/$f" || { echo "convex/$f is stale: run scripts/codegen.sh and commit"; exit 1; }
  done
  echo "generated files are up to date"
else
  PYTHONPATH=vendors/convex-orm/python python -m convex_orm.codegen --module web.tasks_model --out convex --bridge $CORE
fi
