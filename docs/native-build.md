# Two builds, one codebase

The Python model (`web/tasks_model.py`), the generated Convex functions and the Reflex UI are shared. Only the backend differs.

| | Cloud build | Native build |
|---|---|---|
| Backend | Convex cloud | Self-hosted Convex backend (`deploy/docker-compose.native.yml`, or the fork in `vendors/convex-backend`) |
| `CONVEX_URL` | `https://<name>.convex.cloud` | `http://127.0.0.1:3210` (or your host) |
| Deploy functions | `npx convex deploy` | `npx convex deploy` with `CONVEX_SELF_HOSTED_URL` + `CONVEX_SELF_HOSTED_ADMIN_KEY` |
| Env template | `.env.local.example` | `.env.native.example` |
| Engine (goal) | Browser-direct JS client + Rust client | Mojo engine talking to the backend directly (#15) |

Switching is configuration only: the app reads `CONVEX_URL` (Python and browser) and nothing else about the backend.

## Run the native build
1. `docker compose -f deploy/docker-compose.native.yml up -d`
2. Generate the admin key (command in the compose file header) and put it in `.env.local` from `.env.native.example`.
3. `npx convex env set WORKOS_CLIENT_ID <id>` then `npx convex deploy`.
4. `uv run reflex run`.

Status: the compose file and env template are untested (no Docker in the authoring sandbox). `scripts/e2e.sh` covers the same code path against the anonymous local backend and is the CI check for it.
