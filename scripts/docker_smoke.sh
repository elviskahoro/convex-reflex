#!/usr/bin/env bash
# Run the built image (scripts/docker_check.sh builds it) with the real entrypoint and probe it over HTTP.
set -euo pipefail
CONVEX_URL="${CONVEX_URL:-https://confident-hippopotamus-920.convex.cloud}"
sudo docker rm -f cr-smoke >/dev/null 2>&1 || true
sudo docker run -d --name cr-smoke -p 3000:3000 -e PORT=3000 -e CONVEX_URL="$CONVEX_URL" \
  -e WORKOS_API_KEY=x -e WORKOS_CLIENT_ID=client_x -e WORKOS_COOKIE_PASSWORD="$(python3 -c 'import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())')" convex-reflex:check >/dev/null
for i in $(seq 1 40); do curl -sf localhost:3000/ping >/dev/null && break; sleep 2; done
echo "ping: $(curl -s -o /dev/null -w '%{http_code}' localhost:3000/ping)  /: $(curl -s -o /dev/null -w '%{http_code}' localhost:3000/)  /server-live: $(curl -s -o /dev/null -w '%{http_code}' localhost:3000/server-live)"
sudo docker exec cr-smoke .venv/bin/python -c "
import asyncio, sys; sys.path.insert(0,'native')
from convex_native import NativeClient
async def m():
    c = await NativeClient.connect('$CONVEX_URL'); print('native query in container:', await c.query('generated:list_tasks')); c.close()
asyncio.run(m())"
sudo docker logs cr-smoke 2>&1 | tail -15
sudo docker rm -f cr-smoke >/dev/null
