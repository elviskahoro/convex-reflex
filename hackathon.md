# Hackathon log

- **Project:** Convex Reflex Bridge
- **Event:** Build Break
- **What it does:** A Reflex app that uses Convex as its backend, with the Convex functions generated from Python models (convex-orm), live queries, and WorkOS AuthKit sign-in.
- **Live app:** not deployed
- **Repo:** https://github.com/elviskahoro/convex-reflex
- **Frontend:** not deployed
- **Convex deployment:** not deployed
- **Components:** none
- **Partner stack:** convex, workos
- **Convex features:** schema, indexes, queries, mutations, internal queries, internal mutations, realtime subscriptions
- **Auth:** WorkOS
- **AI models:** none
- **Started:** 2026-12-14T00:00:00Z
- **Last updated:** 2026-12-20T00:00:00Z

## Partner evidence

- **Convex:** tasks table and functions generated from a Python model, called from Reflex events, with a live subscription (`convex/schema.ts`, `convex/generated.ts`, `web/tasks_model.py`, `web/services/convex_backend.py`)
- **WorkOS:** AuthKit sign-in: server routes, sealed-cookie verification in Python, account and signed-out pages (`web/components/auth/workos.py`, `web/pages/account/page.py`, `web/web.py`)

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
Reflex to 0.10.1. The WorkOS design and live probes (MFA, organizations, API keys, agent
credentials, a Clerk comparison) were done earlier in the bristol-ventures monorepo.
