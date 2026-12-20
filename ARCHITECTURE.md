# Convex architecture and the Reflex fit

Sources: `get-convex/convex-backend` (read at a shallow clone on 2026-12-16), the Convex docs, and this project's README. Open-source license: **FSL-1.1-Apache-2.0** (source-available, converts to Apache 2.0 after two years; no competing hosted service).

## What Convex is

A reactive document database with the server logic inside it. You write queries, mutations and actions in TypeScript. Convex runs them next to the data and pushes live results to clients over a WebSocket.

| Function | Can do | Cannot do |
|---|---|---|
| query | read, subscribe | write, network |
| mutation | read + write, one ACID transaction | network, non-determinism |
| action | network, LLM and email calls; calls queries and mutations | direct DB access |

Mutations are serializable under optimistic concurrency control (OCC) and are retried automatically on conflict. Determinism is what makes the retry safe. All subscribed queries on a client reflect the same database timestamp, so the UI never shows mismatched values.

## How reactivity works (where to read in the OSS repo)

1. A query runs in a V8 isolate (`crates/isolate`, JS side in `npm-packages/udf-runtime`) inside a transaction. The database records its **read set** (`crates/database/src/reads.rs`, `transaction.rs`).
2. A client subscribes over a WebSocket (`crates/sync`, `worker.rs`) and is registered with the `SubscriptionManager` (`crates/database/src/subscription.rs`) together with that read set.
3. A committed mutation (`committer.rs`) lands in the write log (`write_log.rs`). The manager checks the write log against every subscription's read set. Overlap invalidates the subscription.
4. The sync worker re-runs the invalidated query and pushes the new result to the client.

The 'rerun and diff' step is the core of the design. It is also why queries must be deterministic and read-only.

Other crates worth knowing:
- `local_backend`: the single-binary server.
- `application`: function running and deploys.
- `indexing`, `search`, `vector`: indexes, full-text and vector search.
- `sqlite`, `postgres`, `mysql`: pluggable persistence.

## What makes it different

- **Versus Postgres or Supabase:** reactivity, caching and transactions come from the platform. You don't build a cache-invalidation layer, a pub/sub layer or a websocket layer. DB and server logic live in one typed TS codebase, with no SQL or ORM.
- **Versus Firebase:** real serializable transactions and relational-style document references. The backend can be self-hosted.
- **Cost:** server functions must be TS/JS. Python is client-only (no Python functions). The query model is Convex's own, not SQL.

## Baseline: browser-direct reads

Live data flows Convex → browser with no Python hop. `ConvexLive` (`web/components/convex_live.py`, `assets/convex_live.jsx`) wraps the Convex JS client: it subscribes to a generated query from the browser and writes each result into a Reflex `ClientStateVar`, which Reflex components render. Reflex state keeps only session/UI concerns and (for now) mutations. The Python `Database.watch` path remains for server-side consumers. The sections below describe the earlier Python-subscription design.

## Reflex fit (original design, Python-subscribed)

```
Browser ⟷ Reflex (websocket) ⟷ rx.State events
                                   │
                    web/services/convex_backend.py   (only data access)
                                   │  ConvexClient: query / mutation / subscribe
                                   ▼
                    Convex deployment (convex/schema.ts, convex/generated.ts — both generated from web/tasks_model.py)
```

- Reflex owns the UI and session state. Convex owns the data, transactions and reactivity.
- Reflex already has its own websocket. Convex's subscription feeds it through a Reflex background task, so there are two hops: Convex → Python process → browser.
- `web/convex_orm/runtime.py` (`Database.watch`) runs one subscription per `(function, args)` per process and fans it out to sessions. This avoids N subscriptions for N tabs.
- Python client rules (`convex==0.7.0`):
  - Use `async for` on subscriptions. The sync `next()` holds the GIL and freezes the server.
  - Wrap `query` and `mutation` in `asyncio.to_thread`.
  - Numbers arrive as floats.
  - The client is pre-1.0, so pin it.

## Convex or a Reflex-native DB?

Choose Convex when you need live multi-user data (collaboration, dashboards, feeds), strong transactions without writing them yourself, or an AI-agent-friendly typed backend. Stay with Reflex's SQLModel/Postgres when the app is a mostly single-user CRUD tool, you want the whole stack in Python, or the FSL license or a second runtime (Node for `convex dev`) is a blocker.

## Run it

```bash
uv sync && npm install
npx convex deployment select local && npx convex dev   # no account needed
uv run reflex run
# add a row in the Convex dashboard: it appears live in the browser
```

Not re-run in this pass: the demo itself, so the README's 2026-07-21 verification is the latest proof.
