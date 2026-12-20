# CI

`ci/run.sh <subcommand> [-- args]` is the single entry point.

| Subcommand | Local | RWX |
| --- | --- | --- |
| `test` | Dagger container (needs Docker and `uv`; no Dagger CLI, the SDK provisions the engine) | native: execs `scripts/run_pytest.py` from the cached `deps` venv (`VENV_DIR`) |

Both modes run `scripts/run_pytest.py`. Force Dagger on RWX: `RWX_RUN_ID= ci/run.sh test`.
Skip Docker locally: set `RWX_RUN_ID=1 VENV_DIR=<venv>`.

Pins: `dagger-io` in `ci/pyproject.toml`; the SDK pins its own engine version; uv in `ci/main.py` and `.rwx/tests.yml`.
Dagger cannot run in Conductor cloud sandboxes (no Docker).

Status: scaffolded, **not yet executed** (no Docker or RWX token available when written).
