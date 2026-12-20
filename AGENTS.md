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

## RWX access tokens

RWX tokens are already injected into the environment; always use them, never ask for one and never print them.

- `RWX_ACCESS_TOKEN_ELVISKAHORO` — org `elviskahoro` (this repo's owner; use this one).
- `RWX_ACCESS_TOKEN_SANHEDRINTECH` — org `sanhedrintech`.

The `rwx` CLI reads `RWX_ACCESS_TOKEN`, so select one per command, e.g.
`RWX_ACCESS_TOKEN="$RWX_ACCESS_TOKEN_ELVISKAHORO" rwx lint .rwx/tests.yml`.
On not-found/unauthorized, try the other token.
