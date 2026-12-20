#!/usr/bin/env bash
# ci/run.sh <subcommand> [args...] — native on RWX when deps were prepared, else Dagger.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Native fast path: RWX `deps` task exported VENV_DIR. Same runner Dagger execs.
# Force Dagger on RWX for debugging: `RWX_RUN_ID= ci/run.sh test`.
if [[ ${1:-} == test && -n ${RWX_RUN_ID:-} && -d ${VENV_DIR:-/nonexistent} ]]; then
  shift; [[ ${1:-} == -- ]] && shift
  cd "${root}"
  exec "${VENV_DIR}/bin/python" scripts/run_pytest.py "$@"
fi
if [[ -n ${CI_PYTHON:-} ]]; then
  exec "${CI_PYTHON}" "${root}/ci/main.py" "$@"
fi
exec uv run --project "${root}/ci" --frozen python "${root}/ci/main.py" "$@"
