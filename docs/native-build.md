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

Status: `scripts/native_docker.sh` brings this compose file up in Docker, deploys the real `convex/` functions with the admin key and drives them with the Mojo engine (anonymous rejected, signed-in flow passes). It uses `ghcr.io/convex/convex-backend`.

## Native engine (#15)
`native/` is a Mojo client for Convex's sync protocol. It speaks to both Convex Cloud (TLS through OpenSSL loaded at runtime, DNS via libc) and a self-hosted backend (plain `ws://`).

| File | What |
|---|---|
| `net.mojo`, `conn.mojo` | libc sockets, DNS, optional TLS with certificate and hostname verification |
| `ws.mojo` | RFC 6455 client: handshake, masked frames, ping/pong, fragmentation |
| `json.mojo` | JSON parser/writer (`test_json.mojo`) |
| `sync.mojo` | `Connect`, `Authenticate` (JWT), `ModifyQuerySet`, `Mutation`, `Transition` handling; random session id per client |
| `pybridge.mojo` + `convex_native.py` | Python extension `convexnative` and an asyncio client (`watch`, `query`, `mutation`) that registers the socket fd with the event loop |

Build and test: `scripts/build_native.sh`; `rwx sandbox exec -- bash scripts/native_sync.sh` runs the JSON tests, a websocket spike, and `native/test_client.py` against a real local backend.

Measured against Convex Cloud from the same machine (`scripts/bench/`, 100 iterations, p50): mutation round trip 32 ms through the Mojo client vs 46 ms through the Node JS client; mutation + subscription update 39 ms vs 54 ms. The JS numbers are Node, not a browser.

Gotcha found on the way: Convex deduplicates mutations per (session id, request id), so a client that reuses a session id gets old results replayed.

Still open: wiring `NativeClient` in as the transport for `convex_orm`'s `Database` (Reflex's Python side), mutations as a signed-in user against the deployed app (needs the gated functions deployed), row-level deltas (#8), and the self-host compose file, which is untested.

## Row-level deltas (#8)
`native/deltas.py`: `diff_rows`/`apply_delta` (keyed by `_id`, order sent only when it changed) and `DeltaStream`, which wraps any `watch()` stream, drops identical re-pushes and yields `(value, delta)`. Unit-tested offline in `tests/test_deltas.py` (incl. a 300-step randomized round trip; a one-row edit in a 1000-row list yields a one-row delta). Not yet wired into Reflex state.
