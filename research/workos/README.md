# reflex-workos

An auth overlay on the `../reflex-starter-template` submodule: WorkOS AuthKit (`workos`; adds `/auth/login`, `/auth/callback`, `/auth/logout` routes in `app.py`). Needs `WORKOS_API_KEY`, `WORKOS_CLIENT_ID`, `WORKOS_COOKIE_PASSWORD`; see `overlay/.env.example`.

This folder holds only the delta. The app itself (Vercel/Modal deploy, state, CI, guidelines in the
submodule's `AGENTS.md` and `deploy/vercel/README.md`) comes from the submodule.

- `overlay/`: new files copied over the starter (`web/auth.py`, `web/pages/account/`, `tests/test_auth.py`, `.env.example`).
- `patches/auth.patch`: edits to existing starter files (`pyproject.toml` dependency, `web/web.py` `/account` route, `app.py` auth routes).

## Use

```bash
git submodule update --init projects/reflex-starter-template
projects/reflex-starter-template-overlays.sh workos     # composes ./build (gitignored)
cd projects/reflex-workos/build && uv run pytest tests/test_auth.py
```

## Rules for changing this overlay

- Never edit the submodule from here. Starter changes go upstream in `elviskahoro/reflex-starter-template`; then bump the submodule pointer.
- Keep the patch minimal. If the patch stops applying after a bump, regenerate it against the new starter, not by copying starter files into this folder.
- Run the compose script and the auth test after every bump or overlay change.

Comparison: `../COMPARISON-reflex-clerk-vs-workos.md`.
