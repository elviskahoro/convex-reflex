# Agent Instructions

## Git workflow: ALWAYS commit and push directly to `main`

**Everything is merged directly to `main`. Always.**

- Commit on `main` and `git push origin main`. No feature branches for review.
- **Do NOT open pull requests.**
- **Do NOT run RoboRev.**
- **Do NOT run PullFrog.**
- No review bots, no PR checks, no approval gates. Just push to `main`.

If a workspace starts on another branch, merge or rebase it into `main` and push `main`.

Guidance for AI coding agents working in this repo. `CLAUDE.md` is a symlink to this file, and `.claude/skills` is a symlink to `.agents/skills`.

## What this is

Demo of [Reflex](https://reflex.dev) (Python UI) using [Convex](https://convex.dev) as the primary backend, with WorkOS AuthKit sign-in. See `README.md`, `ARCHITECTURE.md`, `DEPLOYMENT.md`, and `docs/convex-auth.md`.

## Core rule

Reflex state events never own data. **Reads are live Convex subscriptions opened by the browser directly** (`web/components/convex_live.py` + `assets/convex_live.jsx`, results held in `ClientStateVar`s): no Python process in the read path. Mutations still go through `web/services/convex_backend.py` (moving to browser-direct with auth in issue #6). All persistence, queries, and reactivity live in Convex.

## Performance rules (Convex Cloud + Reflex)

The browser-direct path is the baseline: reads and mutations go browser → Convex Cloud directly, with no Python process in between. Measured on Convex Cloud, a mutation costs ~30–45 ms p50 (network RTT + V8 execution); loopback against a local backend is ~5 ms. That RTT is the floor on Cloud — the levers below are about not adding anything on top of it.

### Keep function work minimal — one atomic transaction per operation

**Every Convex function does its whole job in a single transaction, server-side.** The generated TS already works this way: each program in `web/tasks_model.py` compiles to one Convex query/mutation, atomic in one transaction.

- **Never loop across round-trips from the client.** A client-side loop (e.g. `repeat_while` on batched deletes) pays one WAN RTT per batch for work the server could do in one transaction. Do the loop inside the mutation instead.
- The one exception: Convex caps work per function call. When a single call can't finish (e.g. deleting more completed tasks than one call may touch), the mutation processes up to its cap (`PAGE` in `web/tasks_model.py`) and returns `has_more`; only then may the client re-call. Batch as much as the cap allows per call — never one row per round-trip.
- Keep each function free of N+1 reads: fetch with an index, loop in the function, write in the same transaction. Never read back in a second call what the mutation already knows (callers get ids/results returned directly).

### Optimistic updates are the default for browser mutations

A confirmed mutation costs a full Cloud RTT (~30–45 ms) before the UI can react. **Browser mutations in `assets/convex_live.jsx` (`window.convexCall`) must pass an `optimisticUpdate`** that patches the subscribed queries' cached results locally, so the UI responds within a frame and Convex reconciles with the server result when it lands. If the server rejects the mutation, the optimistic patch rolls back automatically and the existing `convex-error` event surfaces it.

- Cover every mutation the UI fires (add/toggle/remove/clear) and every query it patches (the task list and the open/done counts).
- Optimistic rows are placeholders: a locally minted `_id` and `_creationTime: Date.now()` for inserts. The server result replaces them on confirmation — never treat the placeholder id as real (don't fire follow-up calls with it).
- Server-side callers (Python/Mojo paths) don't need optimistic updates; this is a browser-only concern.

### Subscription payloads: small by construction

Browser-direct subscriptions receive the **full query result on every change** — Convex controls that payload, not Reflex. Keep it small at the source:

- **Paginate/cap every list query.** No unbounded reads: every list program ends in `.limit(PAGE)`. `PAGE` documents per subscription payload is the budget; raise it only with a reason.
- **Project only needed fields.** Rows should carry only what the UI renders. The schema in `web/tasks_model.py` is the contract — don't add fields to a table that only some consumers need; `assets/convex_live.jsx` additionally strips row fields at the browser boundary as a guard.
- **Index by owner/predicate; never scan.** A query filtered by anything must go through an index on that predicate (e.g. `by_completed`, and `by_owner` when per-user tables arrive). Unindexed full-table reads grow linearly and re-push ever-larger payloads.
- **Exact totals come from maintained aggregates, not from counting list results** (`by_status` in `web/tasks_model.py`). Never derive a count client-side from a capped list. The aggregate is sharded (`shards=4`) against write contention; read totals via `status_counts` enumeration or `.get()`, check drift with `tasks_verify_counts()`, and repair with `tasks_rebuild_counts()` (a schema change to the aggregate shape makes old counter rows invisible until rebuilt).
- The Python-subscribed `/server-live` page sends row-level deltas (144 B vs 3,910 B for one changed row in 30) — that's the ceiling for delta encoding, but it only applies to that page's Python path. On the browser-direct path, payload discipline above is the only lever.

## Layout

- `web/`: Reflex app (`web.py`, `pages/`, `components/`, `services/`, `tasks_model.py`, `components/convex_live.py`; `convex_orm` is a git subtree at `vendors/convex-orm`, upstream `elviskahoro/convex-orm`; update with `git subtree pull --prefix=vendors/convex-orm https://github.com/elviskahoro/convex-orm.git main`, push changes back with `git subtree push`).
- `convex/`: Convex functions. `generated.ts` and `schema.ts` are GENERATED from `web/tasks_model.py`. Don't hand-edit them. Regenerate with `scripts/codegen.sh`.
- `tests/`: `uv run pytest tests/test_auth.py` is the offline check. `tests/e2e_services.py` and `scripts/e2e.sh` are end-to-end.
- `research/`: exploration notes and probes (WorkOS).
- `hackathon.md`: running log of work. Add entries for notable changes.

## Skills

Agent skills live in `.agents/skills/` (Convex skills: `convex`, `convex-auth`, `convex-design`, `convex-docs`, etc.). Use them for any work touching `convex/`. Add new skills to `.agents/skills/`, not `.claude/skills/`.

## Setup

Copy `.env.local.example` to `.env.local` and set the `WORKOS_*` values. Python is managed with `uv` (`pyproject.toml`); Convex uses `package.json` (`npm run dev`).

## Secrets: already injected, or in Infisical — check before assuming missing

**Most tokens you need are already injected into the environment, and the rest live in Infisical. Check both before declaring a credential missing or asking the user for one.** This applies to every service in this repo (Convex, WorkOS, Railway, Sentry, RWX).

- **Already in the environment** (names only; never print values): `RAILWAY_API_KEY`, `GH_TOKEN`, `RWX_ACCESS_TOKEN_ELVISKAHORO`, `RWX_ACCESS_TOKEN_SANHEDRINTECH`, `INFISICAL_TOKEN_AI`, `INFISICAL_PROJECT_ID_AI`, plus Conductor's own `CONDUCTOR_API_KEY` / `CONDUCTOR_API_TOKEN`. List what's there with `env | cut -d= -f1` — if a name you need is present, use it directly.
- **In Infisical** (project `INFISICAL_PROJECT_ID_AI`, machine token `INFISICAL_TOKEN_AI`, both injected): fetch with
  `infisical run --token "$INFISICAL_TOKEN_AI" --projectId "$INFISICAL_PROJECT_ID_AI" --path /convex-reflex-bridge --env dev -- <command>`
  (bare `infisical run` without `--token`/`--projectId` drops into an interactive login prompt — always pass both flags).
  - `/convex-reflex-bridge` (env `dev`): `CONVEX_URL`, `CONVEX_SITE_URL`, `CONVEX_DEPLOY_KEY`, `CONVEX_PERSONAL_API_TOKEN`, `CONVEX_PREVIEW_DEPLOY_KEY`, `WORKOS_API_KEY`, `WORKOS_CLIENT_ID`. Yes — the WorkOS keys live here, not under `/convex-reflex`.
  - `/convex-reflex` (envs `dev`/`prod`): `SENTRY_DSN`, `SENTRY_ENVIRONMENT`.
- **Caveat:** an injected token existing doesn't mean every tool accepts it in every mode. Example: `RAILWAY_API_KEY` works against Railway's GraphQL API (`Authorization: Bearer …` on `https://backboard.railway.app/graphql/v2`), but the `railway` CLI rejects it (`RAILWAY_TOKEN=… railway …` → "Invalid RAILWAY_TOKEN") and wants an interactive `railway login`. The `web` service has no GitHub repo source connected, so `serviceInstanceDeploy` redeploys the previous image; a real rebuild needs `railway up` after CLI login. Check the tool's actual auth path before concluding a deploy worked — verify the live bundle changed.

## RWX access tokens

RWX tokens are already injected into the environment; always use them, never ask for one and never print them.

- `RWX_ACCESS_TOKEN_ELVISKAHORO` — org `elviskahoro` (this repo's owner; use this one).
- `RWX_ACCESS_TOKEN_SANHEDRINTECH` — org `sanhedrintech`.

The `rwx` CLI reads `RWX_ACCESS_TOKEN`, so select one per command, e.g.
`RWX_ACCESS_TOKEN="$RWX_ACCESS_TOKEN_ELVISKAHORO" rwx lint .rwx/tests.yml`.
On not-found/unauthorized, try the other token.
