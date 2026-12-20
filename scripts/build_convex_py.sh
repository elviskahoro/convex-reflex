#!/usr/bin/env bash
# Build the forked convex-py (vendors/convex-py + vendors/convex-rs) into a wheel at /tmp/wheels.
# Run in an RWX sandbox: rwx sandbox exec -- bash scripts/build_convex_py.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
if ! command -v cargo >/dev/null; then curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain none >/dev/null; . "$HOME/.cargo/env"; fi
command -v maturin >/dev/null || uv tool install maturin
sudo apt-get install -y -qq build-essential pkg-config libssl-dev perl >/dev/null 2>&1 || true
( cd vendors/convex-py && maturin build --release -o /tmp/wheels 2>&1 | tail -3 )
ls /tmp/wheels
