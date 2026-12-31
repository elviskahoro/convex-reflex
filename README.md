# convex-reflex

A full-stack app written **entirely in Python** — UI, backend logic, and database schema — running on [Convex](https://convex.dev) as its backend. Built with [Reflex](https://reflex.dev) (based on [reflex-starter-template](https://github.com/elviskahoro/reflex-starter-template)).

## The idea: Python all the way down

Write a Reflex app the natural Python way: components and event handlers in Python, no JavaScript framework of your own. Normally the backend then forces a language switch — a second codebase in TypeScript just to define your Convex schema, queries, and mutations.

This repo removes that switch, using [**convex-orm**](https://github.com/elviskahoro/convex-orm), a Python-to-Convex compiler library:

- You declare your tables, indexes, and maintained aggregates, and write your query/mutation programs, **in Python** (`web/tasks_model.py` here).
- convex-orm traces those Python programs into an intermediate representation and **generates the Convex TypeScript** (`convex/schema.ts`, `convex/generated.ts`) — the generated files are committed and deployed to Convex Cloud with `npx convex deploy`, exactly like hand-written functions.
- At runtime, Python code calls those generated functions through convex-orm's `Database` (`query` / `mutate` / `watch`), so Reflex event handlers and Convex functions are two views of one Python program.

There is **no hand-written Convex TypeScript for this app's data logic** — edit the Python model, regenerate, redeploy. The rule the repo demonstrates: **Reflex state events never own data — they call Convex.** Persistence, queries, and reactivity live in Convex; Reflex is the UI layer plus a thin Python service gateway (`web/services/convex_backend.py`).

## WorkOS sign-in

`web/` is the Reflex starter (components, design style, `globals.css`) with WorkOS AuthKit:
`web/components/auth/` verifies the sealed session cookie in Python, `/auth/login`,
`/auth/callback`, `/auth/logout` are server routes, and `/account` and `/logged-out` are the pages.
Copy `.env.local.example` and set `WORKOS_API_KEY`, `WORKOS_CLIENT_ID`, `WORKOS_COOKIE_PASSWORD`.
Offline check: `uv run pytest tests/test_auth.py`.

## Architecture

```
Browser ⟷ Reflex (websocket)
              │
              │  rx.State events (add/toggle/remove/clear)
              ▼
web/services/convex_backend.py     ← the ONLY place that talks to data
              │  convex-orm Database: mutate / query / watch   (web/convex_orm, vendored)
              ▼
Convex deployment
   convex/generated.ts  GENERATED from web/tasks_model.py (one Convex function per program)
   convex/schema.ts     GENERATED from web/tasks_model.py
```

There is **no hand-written Convex TypeScript** for the app's data logic. `web/tasks_model.py` declares the `tasks` table and its programs (`list_tasks`, `open_count`/`done_count`/`status_counts`, `add_task`, `toggle_task`, `remove_task`, `clear_completed`, plus the aggregate-maintenance pair `verify_status` and `rebuild_status_reset`/`rebuild_status_apply`) in Python; the `by_status` counter aggregate is sharded (`shards=4`), so deploying a schema change to it over existing data requires one `tasks_rebuild_counts()` pass (see `web/services/convex_backend.py`); they are traced to an IR and compiled to Convex functions in `convex/generated.ts` (read-only programs become queries, the rest mutations, each atomic in one Convex transaction). Generated files are committed; regenerate with `scripts/codegen.sh` (needs Mojo nightly, e.g. in an RWX sandbox). See the public [convex-orm repo](https://github.com/elviskahoro/convex-orm) for how the compiler works (vendored here at `vendors/convex-orm`); its API is still a draft.

Three integration patterns shown:

1. **Query** — `IndexState.load` runs the `list_tasks` program on page load.
2. **Mutation** — every button/checkbox event runs a program (`add_task`, `toggle_task`, `remove_task`, `clear_completed`).
3. **Subscription** — a Reflex background task (`watch_tasks`) consumes `Database.watch(list_tasks)` through a process-wide broker, so changes made from the Convex dashboard, another tab, or the CLI push into the UI instantly (badge turns green). Duplicate pushes are dropped.

Each program is its own Convex function (`generated:<name>`), so only the modeled operations are callable, not arbitrary reads and writes. Arguments are validated by Convex from the Python annotations (`def add_task(text: str)` becomes `v.string()`), so a wrongly typed call is rejected server-side. Mutations carry `auth=True`: they require a signed-in identity (WorkOS session above), verified server-side in the generated function.

### Live queries on a multi-user server (the conventions that matter)

Two naive `subscribe()` usages break a deployed Reflex app:

1. **Never iterate a subscription synchronously.** In `convex==0.7.0`, the sync `next()` holds the GIL while it waits, freezing every session in the process (verified empirically). The fix is already in the client: `QuerySubscription` implements `__anext__` backed by a Rust future that suspends on the event loop — always `async for`, never `for`.
2. **Don't open one subscription per session.** N tabs would mean N server-side query subscriptions for identical data. `web/convex_orm/runtime.py` (`Database.watch`) implements a `LiveQueryBroker`-style fan-out (adapted from this project's earlier `convex_live.py`), now with duplicate-push suppression: one dedicated `ConvexClient` per process, one subscription per distinct `(function, args)`, fanned out to each session through a latest-value queue (slow consumers skip to the newest result instead of replaying stale ones). Refcounted: first watcher opens the Convex subscription, last one out closes it.

This was verified end-to-end against a real running server: a simulated browser session over the Reflex websocket received the state delta for a task added via `npx convex run` — no polling anywhere.

Deployment notes for this pattern:
- Each Reflex worker process gets its own broker/client — that's correct and cheap (Convex dedupes per connection; you get one websocket per worker, not per user).
- Background watch tasks end when the subscription errors; sessions flip `live=False` and mutations still work (events fall back to explicit refresh).
- The Rust `_convex` binding ships manylinux/macos wheels, so the existing Docker/Railway build needs nothing extra beyond `CONVEX_URL`.

## Setup

```bash
# 1. Python deps
uv sync

# 2. Convex backend (creates a dev deployment, writes CONVEX_URL to .env.local)
npm install
npx convex dev          # first run: prompts login + project creation; leave running

# 3. Optional: seed sample data (in another terminal)
npx convex import --table tasks sampleData.jsonl

# 5. Run the Reflex app
uv run reflex init      # one-time
uv run reflex run       # http://localhost:3000
```

`npx convex dev` stays running during development — it live-syncs `convex/*.ts` to your dev deployment. After changing `web/tasks_model.py`'s table, regenerate the schema: `PYTHONPATH=. python -m web.tasks_model > convex/schema.ts`.

Automated check (RWX sandbox): `rwx sandbox exec -- bash projects/convex-reflex/scripts/e2e.sh` starts an anonymous local backend and exercises every service call, the live watcher, and the page imports.

## Sentry (optional)

Set `SENTRY_DSN` (see `.env.local.example`) to report errors from the Python backend, Reflex event handlers and the browser. Unset, it does nothing. Wiring lives in `web/sentry.py`; tests in `tests/test_sentry.py`.

## Try the live sync

With the app open, run:

```bash
npx convex run generated:add_task '{"text": "from the CLI"}'   # or use the dashboard's data editor to add a row
```

The task appears in the browser without a refresh — that's the Convex subscription feeding the Reflex background task.

## Key files

| File | Role |
|---|---|
| `web/tasks_model.py` | `Task` table + its programs (incl. sharded aggregate, verify/rebuild) |
| `convex/generated.ts`, `convex/schema.ts`, `convex/_rt.ts` | generated by `scripts/codegen.sh` (`--check` fails if stale); `_rt.ts` is the small runtime the generated code imports |
| `web/convex_orm/` | vendored copy of `../convex-orm/python/convex_orm` (monorepo projects are self-contained; re-copy to update) |
| `web/services/convex_backend.py` | Python gateway: async wrappers over the programs |
| `web/pages/index/page.py` | `IndexState` (events → programs) + UI |
| `tests/e2e_services.py`, `scripts/e2e.sh` | end-to-end check against a local Convex backend |

## Adding a new data feature

1. Add the table to `web/tasks_model.py` (or a new module) and run `scripts/codegen.sh`.
2. Add a `@mutation` program (a program that never writes is emitted as a query).
3. Add an async wrapper in `web/services/convex_backend.py` and call it from `rx.State` events. Never query a database or external API from Reflex state directly.

## Production notes

- Set `CONVEX_URL` to your **prod** deployment URL (`npx convex deploy` creates it) in the runtime environment; run `npx convex deploy` after regenerating.
- The starter's Railway/Docker/Caddy deploy setup is retained (`Dockerfile`, `railway.toml`, `entrypoint.sh`); add `CONVEX_URL` as a Railway variable.
- The Python client is pre-1.0 (`convex>=0.7.0`); minor bumps may break — pin before deploying.

## Findings (learned the hard way while building this)

Everything below was verified empirically against a running local Convex deployment and a running Reflex server on 2026-07-21 with `convex==0.7.0` and `reflex==0.8.28.post1`.

### The GIL trap: sync subscription iteration freezes the whole process

`for value in client.subscribe(...)` calls the Rust binding's blocking `next()`, which **holds the GIL while waiting for the next push**. Proven with a heartbeat thread: once the main thread blocked in `next()`, a daemon thread printing once per second went silent — the entire interpreter was frozen, not just the calling thread. Consequences:

- In a standalone script (the pattern in Convex's own Python quickstart) it looks fine, because nothing else needs to run.
- In a multi-user Reflex server it deadlocks everything: even a mutation issued from a *different* `ConvexClient` instance in the same process hangs.
- Cross-process is unaffected — a mutation from another process (CLI, dashboard) is received by the blocked subscriber normally.

### The fix already ships in the client, just undocumented

`QuerySubscription` implements **both** iterator protocols. `__next__` blocks and holds the GIL; `__anext__` awaits a Rust future (`inner.anext()`) that suspends on the asyncio event loop. `async for` over the same subscription object coexists with concurrent coroutines — verified by awaiting `__anext__` while issuing an in-process mutation, which the sync path could not survive. `QuerySetSubscription` (from `client.watch_all()`) has the same dual API. Rule: **on a server, only ever `async for`.**

### Other convex==0.7.0 client behaviors worth knowing

- `query` / `mutation` / `action` are sync-only (no async variants); wrap them in `asyncio.to_thread` on a server (`web/services/convex_backend.py` does this).
- All numbers come back as **floats** (Convex stores JS-style Float64): counts and numeric fields come back as `4.0`. Cast with `int(...)` at the boundary; use `ConvexInt64` when you genuinely need int64.
- `QuerySubscription.unsubscribe()` goes through `safe_inner_sub()`, which **re-subscribes** if the Rust-side handle was already dropped (logging `Retarting subscription dropped during possible ctrl-c`) just to close it again. Check `subscription.inner.exists()` before calling `unsubscribe()` to avoid the churn (see `LiveQueryBroker._teardown`).
- The client auto-recreates dropped subscriptions on next access (the ctrl-c safeguard) — useful in scripts, surprising in servers; the broker owns lifecycle explicitly instead.
- Document IDs arrive as plain strings (`_id`), timestamps as `_creationTime` floats — mapping them into a pydantic model at the boundary (`Task` in `page.py`) keeps Convex naming (`is_completed`) out of the UI layer.

### Convex CLI / dev-deployment findings

- Cloud vs self-hosted: see `docs/native-build.md`.
- **No login needed for local dev**: `npx convex deployment select local` + `npx convex dev` runs an anonymous local backend on `:3210` and writes `CONVEX_DEPLOYMENT`, `CONVEX_URL`, and `CONVEX_SITE_URL` into `.env.local`. The whole demo was built and tested without a Convex account.
- `--local` as a flag is deprecated; deployment selection is the replacement.
- `npx convex codegen` requires a configured deployment — it cannot typecheck `convex/*.ts` offline. Deploying via `npx convex dev` is what validates functions and creates schema indexes.
- `npx convex import --table tasks sampleData.jsonl` and the dashboard data editor are the fastest ways to exercise the live-update path from outside the app.

### Reflex integration findings

- Blocking Convex calls belong in `@rx.event(background=True)` tasks or behind `asyncio.to_thread`; state writes from a background task must happen inside `async with self`.
- `rx.Base` is deprecated in reflex 0.8.15+ (removed in 0.9) — subclass `pydantic.BaseModel` directly for row models.
- Reflex's websocket (for anyone driving it headlessly, e.g. integration tests): socket.io namespace `/_event` with `socketio_path="/_event"`, the session token goes in the **connection query string** (`?token=...`), an allowed `Origin` header is required, and event payloads must be emitted as dicts, not JSON strings. Event names are fully qualified: `<State.get_full_name()>.<handler>`.
- This websocket route is how the end-to-end proof ran: simulated session connects → fires `IndexState.load` → an external write (CLI or dashboard) → the new task arrives in the session's state delta, pushed by the subscription with no polling.

### What we tried and rejected

- **Polling loop** (query every 2s, diff, write state): works and is safe, but it's strictly worse than `async for` on a real subscription — higher latency, wasted queries, and it abandons Convex's core feature. Replaced by the broker.
- **Blocking `subscribe` in `asyncio.to_thread`**: does not help — the GIL is held inside the Rust call, so the worker thread starves the loop anyway.
