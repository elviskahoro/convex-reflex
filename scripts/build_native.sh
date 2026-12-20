#!/usr/bin/env bash
# Build the Mojo engine's Python extension: native/convexnative.so (needs the Mojo venv from scripts/codegen.sh).
set -euo pipefail
cd "$(dirname "$0")/../native"
. ../vendors/convex-orm/core/.venv/bin/activate
mojo build -I . pybridge.mojo --emit shared-lib -o convexnative.so
