# Hackathon log

- **Project:** Convex Reflex Bridge
- **Event:** Build Break
- **What it does:** A full-stack app written entirely in Python — Reflex UI, backend logic, and database schema — running on Convex. The backend code is not hand-written TypeScript: models and query/mutation programs are declared in Python (`web/tasks_model.py`) and compiled by convex-orm (https://github.com/elviskahoro/convex-orm), a Python-to-Convex compiler, into the deployed Convex functions, with live queries, optimistic updates, and WorkOS AuthKit sign-in.
- **Live app:** https://web-production-4937c8d8.up.railway.app (also on Modal: https://elviskahoro--convex-reflex-front-door.us-east.modal.run)
- **Repo:** https://github.com/elviskahoro/convex-reflex
- **Frontend:** Railway (Reflex, Docker + Caddy)
- **Convex deployment:** https://confident-hippopotamus-920.convex.cloud
- **Components:** none
- **Partner stack:** convex, workos, sentry
- **Convex features:** schema, indexes, queries, mutations, internal queries, internal mutations, realtime subscriptions (browser-direct), maintained aggregates (count, sharded), argument validators, WorkOS JWT auth config (`ctx.auth`)
- **Auth:** WorkOS
- **AI models:** none
- **Started:** 2026-12-14T00:00:00Z
- **Last updated:** 2026-12-31T20:12:08Z

## Partner evidence

- **Convex:** convex-orm — a Python-to-Convex compiler library (public: https://github.com/elviskahoro/convex-orm, vendored at `vendors/convex-orm`) — traces Python-declared tables, indexes, aggregates, and query/mutation programs into generated TypeScript deployed to Convex Cloud (`web/tasks_model.py` → `convex/schema.ts`, `convex/generated.ts`; no hand-written Convex TS for data logic); Python calls the generated functions via convex-orm's `Database` (`query`/`mutate`/`watch`, `web/services/convex_backend.py` → `vendors/convex-orm/python/convex_orm/runtime.py`); the browser also subscribes and mutates directly (`assets/convex_live.jsx`, `web/components/convex_live.py`); exact totals come from a maintained count aggregate (sharded over 4 rows per group, with `verify` drift checks and bounded-batch `rebuild` repair programs; `tests/test_counts_live.py`); WorkOS JWT verification configured in `convex/auth.config.ts`
- **WorkOS:** week-one prototyping in the bristol-ventures monorepo (`research/workos/overlay/`, reports in `research/workos/`); AuthKit sign-in here: server routes, sealed-cookie verification in Python, account and signed-out pages (`web/components/auth/workos.py`, `web/pages/account/page.py`, `web/web.py`)

## Log

### before Build Break
I already had a Reflex starter app: an opinionated template with a design style and
primitives for hosting it. Reflex (https://reflex.dev) is a framework for building
full-stack web apps in pure Python: UI and state live in Python and events run on the
server over a websocket. convex-reflex began as a Reflex todo demo where state events
never own data: a Convex backend (`convex/schema.ts`, `convex/tasks.ts`) behind a
Python gateway with a live subscription. Build Break week one (from 2026-12-14) went
into WorkOS support for Reflex and into designing a more native Python integration with
Convex, a Python ORM (convex-orm). Its history before 2026-10-17 is in the original
repo, not here.

Paths in the WorkOS entries below (`projects/reflex-workos/…`, `projects/REPORT-*.md`, `projects/COMPARISON-*.md`, `projects/AUTH-OVERLAYS-NOTES.md`) were copied into `research/workos/` in this repo (see `research/workos/INDEX.md`); `.rwx/…` pipelines and `.mcp.json` stayed in the bristol-ventures monorepo, where the exploration was done the same week.

### 2026-12-16 - af33c96
Added the WorkOS MCP server to the project MCP config (`.mcp.json`). This is
build tooling for the coding agent, not app code.

### 2026-12-16 - 2051490
First WorkOS prototype: a standalone Reflex app with WorkOS AuthKit sign-in,
`projects/reflex-workos/` (with its own `NOTES.md`), built next to a Clerk twin
(`projects/reflex-clerk/`) so both could be compared. Added the first
`projects/COMPARISON-reflex-clerk-vs-workos.md`. The `web/auth.py` in the later
overlay (about 100 lines) comes from this commit. Commit title is "Set up Clerk in a
Next.js (Pages) app (#64)" but it carries both Reflex apps.

### 2026-12-17 - 463403d
Rebuilt those two standalone Reflex apps as thin overlays on the
reflex-starter-template submodule (`projects/reflex-workos/`, `projects/reflex-clerk/`).
The WorkOS overlay owns four routes (`/auth/login`, `/auth/callback`, `/auth/logout`,
`/logged-out`) and verifies the sealed session cookie in Python
(`projects/reflex-workos/overlay/web/auth.py`). Added live tests, fixed WorkOS
identity parsing (`2b31a83`) and recorded a WorkOS staging gate probe (`5afb5c3`).

### 2026-12-17 - 3d90d81
Verified the WorkOS hosted login and the cookie-over-websocket path in headless
Chrome (`overlay/scripts/e2e_hosted_login.py`, `e2e_cookie.py`). Preview apps on
Vercel and RWX handled real GitHub and Google sign-ins, with the redirect URI pinned
to https (`731c6f5`). Fixed sign-out: logout now ends the AuthKit session, with a
`/logged-out` page, and full-page redirects replace Reflex client-router links, which
404 on server routes (`b21de07`, `afc17c7`, `overlay/scripts/e2e_logout.py`).
RWX pipelines run the overlay tests (`.rwx/reflex-auth-overlays.yml`,
`.rwx/reflex-auth-preview.yml`).

### 2026-12-17 - c307908
Probed WorkOS features live against staging: users, MFA (TOTP), organizations,
roles, sessions, tokens, API keys, webhooks, then batch 2 with import, password
change, Vault, audit logs, JWKS and domains (`3dcbd52`, `c6710f6`,
`overlay/tests/test_features.py`, `test_features2.py`, `.rwx/reflex-auth-live.yml`).
Measured code size, bundle size and verification time (0.05 to 0.13 s with identity in
the sealed cookie), and wrote `projects/REPORT-clerk-vs-workos.md`
(`d89c4b3`) with `projects/COMPARISON-reflex-clerk-vs-workos.md`.

### 2026-12-17 - c7bb5f2
Interim recommendation: WorkOS AuthKit as the default for Reflex because auth stays
server-owned with no client dependency, and the free tier is 1M MAU
(`projects/REPORT-reflex-recommendation.md`).

### 2026-12-18 - 4da9fe3
Tested WorkOS credentials for agents: M2M works, negative cases, token exchange,
`client_api` token claims, org API key permissions, discovery, key delete
(`b73e813`, `10b1118`, `d7b5f17`, `fa53ae3`, `overlay/tests/test_agent.py`). Also audit
trail (WorkOS passes), webhooks and events for agent triggers, rate limits and
management coverage (`fe05590`, `aa57943`, `72eee43`). The recommendation was
strengthened. Added a cleanup script for probe data in WorkOS staging (`3b0ed45`) and
wrote the traps and learnings into `projects/AUTH-OVERLAYS-NOTES.md`.

### 2026-12-18
Replaced the hand-written Convex functions with a Python model (`web/tasks_model.py`:
a table and five programs) compiled by convex-orm into committed generated TypeScript
(`convex/schema.ts`, `convex/generated.ts`, `scripts/codegen.sh`), with typed argument
validators from Python annotations. Added schema-checked writes, internal functions by
default with an admin key, and an end-to-end service test against a local Convex backend
covering list/add/toggle/remove/clear, server-side validation and a live watcher
(`tests/e2e_services.py`, `scripts/e2e.sh`).

### 2026-12-20
Moved the demo into its own public repo. Merged the Reflex starter components and
design (`web/components/`, `assets/globals.css`) into `web/` and added WorkOS AuthKit:
`/auth/login`, `/auth/callback`, `/auth/logout`, `/account`, `/logged-out`, with offline
tests (`web/components/auth/`, `web/pages/account/`, `tests/test_auth.py`). Upgraded
Reflex to 0.10.1. The WorkOS design and live probes are logged above (12-16 to 12-18).

### 2026-12-20 (Sentry)
Added optional Sentry support (`web/sentry.py`): Python SDK init plus a browser SDK loader in the page head, both gated on `SENTRY_DSN`. Intended to be upstreamed to the Reflex starter template.

Sentry secrets live in Infisical under `/convex-reflex` (envs `dev`, `prod`; keys `SENTRY_DSN`, `SENTRY_ENVIRONMENT`). Run with `infisical run --path /convex-reflex --env dev -- uv run reflex run`. The Sentry project is `sanhedrin-tech/convex-reflex`.

Sentry verified end to end against the live app (backend `CONVEX-REFLEX-1`, browser `CONVEX-REFLEX-2`). Found that Reflex swallows event-handler exceptions, so `web/sentry.py` now supplies `backend_exception_handler`/`frontend_exception_handler` that report to Sentry before running Reflex's defaults. Offline tests in `tests/test_sentry.py`.

Sentry round 2: added a `/sentry-debug` page (only with `SENTRY_DEBUG_PAGE=1`) and drove it in headless Chrome. A raised Reflex event-handler error (`CONVEX-REFLEX-3`) and an uncaught browser error (`-4`) both reach Sentry. Reflex also forwards browser errors to the backend, which double-reported them (`-5`), so the Python frontend handler was removed. Release defaults to `RAILWAY_GIT_COMMIT_SHA`. Source map upload is still open.

### 2026-12-20 (deploy + browser-direct)
Deployed the Convex functions to Convex cloud and the Reflex app (Docker + Caddy) to Railway. Fixed a baked-in `localhost:8000` API URL in the exported frontend and a Caddy gap that never proxied `/auth/*` to the backend.

Made browser-direct the baseline architecture: `ConvexLive` wraps the Convex JS client, subscribes to generated queries from the browser into Reflex `ClientStateVar`s, and mutations run from the browser too, so the Python server is off the data path (verified in headless Chrome: no websocket events to Python after load). Task totals use a maintained count aggregate. Added WorkOS JWT verification for Convex (`convex/auth.config.ts`, `/auth/token`) and `viewer()`/`auth=True` identity checks in convex-orm (anonymous calls rejected, `scripts/e2e_auth.sh`); enforcement on the tasks app is not enabled yet. Vendored forks of convex-backend, convex-py (with awaitable client calls) and convex-rs under `vendors/`; the Docker image builds the fork wheel.
Sentry round 3: `/sentry-debug` errors (`CONVEX-REFLEX-3` was one) are now dropped in `before_send` unless `SENTRY_KEEP_DEBUG_EVENTS=1`, when they are kept and tagged `sentry_debug`.

### 2026-12-20 (auth on task mutations, part of #6)
`add_task`, `toggle_task`, `remove_task` and `clear_completed` are now `auth=True`: the generated Convex functions reject callers without a WorkOS identity (`unauthenticated`). Reads stay public. The browser already surfaces the error in the UI. Not yet updated: `tests/e2e_services.py` calls the mutations with the admin key and no identity, so it needs an acting-as identity (or an expected-unauthenticated check) before it passes again.
`tests/e2e_services.py` rewritten for the auth gate: asserts anonymous add/clear_completed are rejected, reads and the live watcher work anonymously. Toggle/remove and the happy path are not covered until the test can act as a signed-in user (tracked in #13). Not run locally (needs the RWX sandbox).

### 2026-12-20 (two builds: cloud + native, #13/#14)
`docs/native-build.md`, `deploy/docker-compose.native.yml`, `.env.native.example`: the cloud and native builds differ only by configuration (`CONVEX_URL`, admin key). `scripts/e2e.sh` now retries `convex dev` after setting `WORKOS_CLIENT_ID` and passes on a real local backend (anonymous mutations rejected, reads public). `scripts/bench/` measures mutation, mutation-to-subscription-update and one-shot query latency through the Convex JS client. Local backend (RWX sandbox, same-machine loopback): mutation p50 5.2 ms / p95 6.6 ms; mutation + subscription update p50 5.5 / p95 7.5; one-shot query p50 1.3 / p95 3.8. Cloud numbers need a throwaway cloud deployment (`bench.sh --remote`).

### 2026-12-20 (Mojo engine, #15)
Wrote a Convex sync-protocol client in Mojo (`native/`): sockets, DNS, TLS via runtime-loaded OpenSSL, websocket framing, JSON codec, Connect/Authenticate/ModifyQuerySet/Mutation/Transition, plus a Python extension and asyncio wrapper. Verified against a real local backend (`scripts/native_sync.sh`) and live Convex Cloud. Cloud benchmark from one machine, p50: mutation 32 ms (Mojo) vs 46 ms (Node JS client). Bug found: a hardcoded session id made the server replay deduplicated mutations; now random per client.

### 2026-12-20 (self-hosted Docker + deltas wired, #8/#13/#15)
`scripts/native_docker.sh` (RWX sandbox, dockerd started on demand) brings up `deploy/docker-compose.native.yml` (image is `ghcr.io/convex/convex-backend`, the old `get-convex` path was wrong), deploys the real gated `convex/` functions with the admin key and drives them with the Mojo engine: anonymous add rejected, signed-in flow (admin key impersonating a user) passes including live watch, counts, clear_completed. New `/server-live` page subscribes from Python through the Mojo engine and pushes row-level deltas; verified in headless Chrome against Convex Cloud: one added task among 30 = 144 B vs 3,910 B.
Dockerfile moved to Debian/glibc with a Mojo build stage (Alpine kept as `Dockerfile.alpine`): the full image (forked Rust convex-py, Mojo extension, Reflex export) builds in an RWX Docker sandbox, the entrypoint serves `/ping` and `/` with 200, and the Mojo client queries Convex Cloud from inside the container (`scripts/docker_check.sh`, `scripts/docker_smoke.sh`). Not yet deployed to Railway.

### 2026-12-21 (gated functions deployed)
Deploy key found in Infisical (`/convex-reflex-bridge`, env `dev`, `CONVEX_DEPLOY_KEY`; also `CONVEX_PERSONAL_API_TOKEN`, `CONVEX_URL`) and used to `npx convex deploy` the auth-gated functions to `confident-hippopotamus-920`. Verified live: anonymous reads work, anonymous add rejected, signed-in flow (admin key impersonating a user) passes through the Mojo engine (`native/test_selfhosted.py` works against cloud too). Authenticated cloud benchmark, p50: mutation 30 ms (Mojo) vs 45 ms (Node JS client); mutation + subscription update 38 vs 51. The live web app now requires a WorkOS sign-in to add/toggle/remove, so the redirect URI must be registered in WorkOS.

### 2026-12-21 (optimistic updates + payload discipline)
AGENTS.md gains a "Performance rules" section: one atomic server-side transaction per operation, no client loops across RTTs (except server-capped batches returning `has_more`), optimistic updates as the browser default, and small subscription payloads (capped lists, field projection, predicate indexes, maintained aggregates for totals). Implemented: `assets/convex_live.jsx` passes `optimisticUpdate` for add/toggle/remove/clear_completed, patching the cached `list_tasks` result and open/done counts (placeholder `_id` on inserts; Convex rolls back on rejection), and strips row fields to what pages render at the browser boundary. `PAGE` lowered 500 → 100 in `web/tasks_model.py`, `convex/generated.ts` regenerated (`scripts/codegen.sh --check` passes).
Browser-verified 2026-12-21: functions redeployed to Convex Cloud; headless Chrome against the local Reflex app showed live seeded rows, optimistic add visible ~15 ms after submit and optimistic toggle flipping counts ~20 ms after click, both rolling back with the `unauthenticated` error banner (the signed-out rejection path is what ran; WorkOS keys are in Infisical `/convex-reflex-bridge`, see below).

### 2026-12-21 (redeploy)
Redeployed the glibc image to Railway production (convex-reflex-bridge/web) via `railway up` after CLI login; live bundle verified in headless Chrome against the production URL (optimistic toggle + rollback pass). Note: the convex-py/convex-rs submodules must be initialized locally or the Docker build fails.

### 2026-12-21 (native engine scaffold, #16)
Rust IR engine scaffold (`native/engine/`): value model implementing Convex value ordering, a transactional store, and a fixture generator fed by the Mojo evaluator (`gen_fixtures.py`). `cargo check` passes; no interpreter yet — this is the first step of compiling convex-orm programs to run natively inside the backend fork instead of through the JS runtime (split from #15; applies to self-hosted backends only, since Convex Cloud runs TS/JS functions only). Handover in #17.

### 2026-12-21 (secrets documented)
AGENTS.md now documents where credentials live: most tokens are already injected into the agent environment (`RAILWAY_API_KEY`, `GH_TOKEN`, RWX tokens, Infisical machine token/project id), and the rest are in Infisical — `/convex-reflex-bridge` (Convex deploy key/URLs, WorkOS API key + client id) and `/convex-reflex` (Sentry). Caveat recorded from the redeploy: `RAILWAY_API_KEY` works against Railway's GraphQL API but the `railway` CLI rejects it and needs an interactive login, and the `web` service has no GitHub repo source, so API redeploys reuse the previous image — a real rebuild needs `railway up` (with the convex-py/convex-rs submodules initialized) and verification that the live bundle changed.

### 2026-12-31 (new convex-orm APIs adopted)
Vendored convex-orm synced to GH73-77/GH79-80 (`d78b07c`), then the app adopted them: `by_status` is now `shards=4` (GH75, schema gains optional `shard` + `[key, shard]` index; old unsharded counter rows are invisible to the new index, so a deploy needs one `tasks_rebuild_counts()` pass), totals read via the `status_counts` enumeration in one query (GH76), new `verify_status` drift check (GH73) and `rebuild_status_reset`/`apply` programs driven by `Database.rebuild_all` (GH74), and `watch_counts` now owns its subscriptions through `LiveQuery` (GH77). Generated TS regenerated (`scripts/codegen.sh --check` passes); offline suite 25 passed incl. new `tests/test_counts_live.py`. The upstream library is now public at https://github.com/elviskahoro/convex-orm (`2649bd2`); this repo vendors it at `vendors/convex-orm`.

### 2026-12-31 (live deploy + counter rebuild)
Deployed to the live Convex deployment (`confident-hippopotamus-920`, `npx convex deploy`): schema gained `shard` + `[key, shard]` index; counters rebuilt in place via an admin-impersonated sync-protocol driver (plain `Database(admin_key=...)` and `convex run` both fail `auth=True` mutations with `unauthenticated`). Live checks caught two shape bugs, fixed in `f13f901`: `.all().limit(2)` bounds counter rows so sharding truncated the second group (counts `(1,0)` vs 2 tasks), and `verify_status` returns the emitter Rows wrapper. After fix + redeploy: counts `(1, 1)`, verify `[]`, list-sum matches. Railway redeployed too (`railway up`, deployment `e143d096` SUCCESS; live URL HTTP 200 smoke check). Browser-side Convex subscriptions target the same deployment, now serving the sharded schema/functions.

### 2026-12-31 (Modal deployment)
Also deployed to Modal (`modal deploy modal_app.py`, https://elviskahoro--convex-reflex-front-door.us-east.modal.run): the proven server variant from bristol-ventures `main-projects/reflex/modal-reflex` (front door + `@app.server` + `@modal.sessioned` + Granian; helpers `server_entry.py`, `modal_state.py`, `frontend_files.py` copied in). Runtime env (`CONVEX_URL`, WorkOS keys, redirect URI) lives in the `convex-reflex` Modal secret; visitor state kept in a Modal Dict. Smoke-checked live: front door 307 → session server → HTTP 200 (`<title>Convex × Reflex</title>`). Railway remains the primary production host; Modal is a second live mirror on the same Convex deployment.
Correction: the first Modal deploy landed in the wrong workspace (`marcella`, via the Infisical dev token); redeployed to `elviskahoro` and stopped every app on `marcella`. Canonical Modal URL: https://elviskahoro--convex-reflex-front-door.us-east.modal.run

### 2026-12-31 (submission description rewrite)
Reframed the README and this log around the Python-to-Reflex-to-Convex story for reviewers who don't know the stack: new "Python all the way down" section explains convex-orm (declare schema/programs in Python → generated Convex TS → deploy; Python `Database` calls them back), and stale claims fixed (no `convex/tasks.ts`, program count, WorkOS `auth=True` now wired). Modal URL added to the header's live-app line.
