#!/usr/bin/env bash
# Build the production image and check the Mojo engine loads inside it (RWX sandbox; starts dockerd if needed).
#   rwx sandbox exec -- bash scripts/docker_check.sh
set -euo pipefail
cd "$(dirname "$0")/.."
sudo docker info >/dev/null 2>&1 || { (sudo nohup dockerd > /tmp/dockerd.log 2>&1 &); for i in $(seq 1 30); do sudo docker info >/dev/null 2>&1 && break; sleep 1; done; }
sudo docker build -t convex-reflex:check . 2>&1 | tail -${TAIL:-15}
sudo docker run --rm convex-reflex:check .venv/bin/python -c "
import sys; sys.path.insert(0, 'native')
import convexnative, convex_native, convex
print('mojo extension + forked convex client import OK; native available:', __import__('web.services.native_feed', fromlist=['x']).available())"
