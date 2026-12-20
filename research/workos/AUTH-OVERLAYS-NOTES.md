# Notes for future agents: Clerk and WorkOS overlays on the Reflex starter

Hard-won facts from building and testing `reflex-clerk` and `reflex-workos` (December 2026).
Results live in `COMPARISON-reflex-clerk-vs-workos.md`; this file is the how-to and the traps.
Facts are measured unless marked "docs" or "untested".

## Layout and workflow
- Each variant is an overlay on the `reflex-starter-template` submodule: `overlay/` (new files) plus
  `patches/auth.patch` (edits to starter files). Compose with
  `projects/reflex-starter-template-overlays.sh <clerk|workos> [outdir]`; it runs `uv lock` because the
  patch adds a dependency and Vercel installs from the lockfile.
- Regenerate a patch by copying the starter files to `a/` and `b/`, editing `b/`, and `diff -ruN a b`.
  Never copy starter files into the variant folder.
- Offline tests: `tests/test_auth.py`. Live tests: `tests/test_live.py` (skip without keys, create and
  delete their own users/orgs). Browser scripts: `overlay/scripts/e2e_*.py` (Playwright, system Chrome).
- Commit after every finding. Record failures too: they are the most useful part of the write-up.

## Traps that cost time
- **Offline tests hide browser bugs.** Server-side token checks passed while the Clerk modal was broken
  (Core 2 SDK) and the WorkOS sign-out 404'd. Always click through the real UI at least once.
- **Reflex swallows internal links.** `rx.el.a(href="/auth/...")` is handled by the client router and 404s.
  Server routes need `rx.call_script("window.location.assign('/auth/...')")`. `rx.redirect(is_external=True)`
  did not navigate here.
- **Clerk Core 3:** package is `@clerk/react` (6.x), `SignedIn/SignedOut` became `<Show when=...>`. Apps created
  after Core 3 refuse Core 2 clients with "This app uses an outdated version of Clerk".
- **WorkOS session user is a dict**, not an object. Cookie password must be a Fernet key. `create_user`
  needs `PasswordPlaintext(...)`. Logout must end the hosted session via `get_logout_url` and the return URL
  must be a registered logout URI.
- **WorkOS staging claims `@example.com`** for a seeded SSO test connection: password sign-in returns
  `sso_required`. Use another domain.
- **Proxies hide https.** Behind RWX/Vercel the app builds `http://` redirect URIs; set `WORKOS_REDIRECT_URI`.
- **Vercel:** first deploy of a new project targets Production (Preview-scoped env vars missing) and the
  build fails; redeploy. Preview Deployment Protection returns 302 to Vercel SSO.
- **Reflex local run:** `reflex run` does not mount the WorkOS `/auth/*` routes (they live in the Vercel
  `app.py` entrypoint). Use `uvicorn app:app` with `REFLEX_WEB_WORKDIR=$PWD/.web REFLEX_LOCAL_SINGLE_PORT=1`
  after `scripts/vercel_build.py`.

## Provider and tool quirks
- **Clerk MCP:** `dry_run` is a true preview. `create_application` can return the secret key encrypted to an RSA
  public key you supply (RSA-OAEP SHA-256); decrypt locally, never print. No tool deletes applications or users;
  delete users via the Backend API (`DELETE /v1/users/{id}`) with the secret key, e.g. from an RWX task.
  `sessions.create` + `create_token` mints a real `__session` JWT without a browser. Dev instances accept
  paid-plan config (MFA, session length, branding) in dry runs.
- **WorkOS MCP:** `dry_run` is NOT a preview, it writes. Verify with a read afterwards and revert. Variable
  names differ per operation (`userlandUserId`, `apiKeyId`, `applicationCredentialId`); a wrong name returns
  the expected list. Deletes need a `confirmation_token` from a first call. It cannot delete environment secret
  keys (`key_...`); that is dashboard-only. Its auth lapses mid-session; reconnect in settings.
- **WorkOS CLI:** `workos auth login` prints a device URL and code; the process must stay alive
  (`setsid nohup ... &`). Its token lasts minutes and refreshes. API keys live in the OS keyring, unreadable
  from a sandbox. `workos config redirect add` works; there is no list.
- **Clerk CLI:** `clerk auth login` uses a localhost callback; paste the redirected URL to the sandbox with curl.
- **Secrets:** pass them via an RWX vault (`rwx vaults secrets set --file`) or a gitignored `.context/tmp`
  env file mode 600; shred afterwards. Keys pasted into chat stay in chat history: revoke them.
- **RWX preview apps** (`app:` task) give stable private URLs `https://<endpoint>--<org>.rwx.run`, so redirect
  URIs can be registered ahead of time. Private by default; automation uses `POST /.rwx/auth/session` for a
  cookie. Do NOT send the `X-RWX-Access-Token` header on every browser request: it breaks cross-origin script
  loads (clerk-js) via CORS preflight. A friendly-URL app restarts on demand after the idle timeout.
- **Playwright in the sandbox:** `sudo dnf install libatomic`; use `executable_path=/usr/bin/google-chrome`,
  `--no-sandbox`.
- **Shell hygiene:** `pkill -f` / `pgrep -f` patterns that appear in your own command line kill your own shell
  (exit 144). Kill by port or pid file.

## Feature probes (added later)
- `tests/test_features.py` records `FEATURE|name|PASS/FAIL|detail` lines and never fails the suite. Run via
  `.rwx/reflex-auth-live.yml`; read the lines with `rwx logs <run> --task clerk-live|workos-live --output dir`.
  `grep -o 'FEATURE|.*'` (not `^FEATURE`): pytest's progress dots share the line.
- Clerk API keys need enabling in the dashboard (`feature_not_enabled` until then; works on Hobby once enabled); M2M tokens need a separate Machine Secret
  Key. Clerk cannot enroll TOTP from the backend. WorkOS magic auth is off by default in staging.
- **RWX caches tasks.** A rerun with unchanged inputs replays the old logs, so a live probe after a dashboard change looked still-broken for three runs. Live tasks now set `cache: false`. Check the task's cache status before trusting a rerun.
- Clerk's `~/api-keys` page is the instance credentials page; the API keys *feature* toggle is `~/platform/api-keys/configure`.
- Clerk M2M: create a machine at Dashboard > M2M authentication (`/~/machines/configure`), then "View machine secret" (`ak_...`); that secret, not the instance key, authenticates `m2m.create_token`. Verify returned `m2m_token_not_found` with both keys: unresolved. Clerk API keys: enable on the API keys page.
- WorkOS has no SDK delete for environment roles: probes leave a role and permission behind.
- Invitations send real email; probes skip unless `INVITE_EMAIL` is set.

## Batch 2 learnings
- **WorkOS sign-in is blocked for unverified password users** (`email_verification_required`). Create test users with `email_verified=True`.
- **Clerk SDK silently drops dict `claims`** on `jwt_templates.create(request={...})`: the typed model has no fields, so the template is created with empty claims. Check what the template actually stores before trusting it.
- **WorkOS audit log SDK needs dataclasses** (`AuditLogEvent`, `AuditLogSchemaTargetInput`); dicts raise `'dict' object has no attribute 'to_dict'`.
- Clerk `verify_password` raises 422 for a wrong password instead of returning `verified=False`.
- Clerk organization domains are off by default (`organization_domains_not_enabled`).

## Verified so far (see the comparison doc for numbers)
Token verification, tampered-token rejection, org claims, hosted login (WorkOS), real GitHub and Google
sign-in on both, sign-out on WorkOS, deploy as Vercel preview and RWX preview app.
Untested: Clerk sign-out button with a real session, identity linking across providers, production-instance
plan gates, MFA/sessions/roles/API keys/webhooks (in progress).

## Agent-credential learnings (2026-12-18)
Probes: `reflex-*/overlay/tests/test_agent.py`, run with `rwx run .rwx/reflex-auth-live.yml --wait`. Results: end of `COMPARISON-reflex-clerk-vs-workos.md`.

**WorkOS**
- M2M: `connect.create_m2m_application(name, organization_id, scopes)` + `create_application_client_secret(app.id)`; scopes must exist first as environment permissions (`authorization.create_permission`). Get the token with `client_credentials` at `https://<authkit-host>/oauth2/token` (NOT `/user_management/authenticate`, NOT `api.workos.com/oauth2/token`). Derive `<authkit-host>` from `verification_uri` in `POST /user_management/authorize/device`. Token verifies offline against `https://api.workos.com/sso/jwks/<client_id>`; lifetime 3600 s. Wrong secret 401, unknown scope 400.
- `client_api.create_token(organization_id=, user_id=)` mints a user+org JWT (`org_id`, `sid`, `permissions`), offline-verifiable, 3600 s.
- Token exchange (RFC 8693) requires a first-party client; M2M app clients get `unauthorized_client`.
- API key delete is immediate. Org key `permissions=[...]` rejected as invalid slug even for created permissions; unresolved.
- Audit: register the action schema, write the event (`actor.type="agent"`, metadata ok), exports need polling (event not visible for a few seconds).
- Webhook endpoints are creatable by API (returns secret). Events API polling did not surface fresh events; use webhooks.
- `agents` blueprint API returns 404 in staging. Rate-limit headers `x-ratelimit-*` are returned.
- SDK objects are pydantic (no `__dict__`; use `model_dump()`). `PasswordPlaintext` lives in `workos.user_management`.

**Clerk**
- M2M: create works only with the machine's `ak_` secret; `verify` returns 404 "M2M Token not found" in every variant (opaque/JWT, `token`/`secret`, machine/instance key). Unresolved, likely a Clerk-side bug or hidden prerequisite.
- API keys: `revoke` returns 200 and `GET` shows `revoked=true`, but `POST /api_keys/verify` keeps returning 200 with `revoked=false` for 10+ s. Do not rely on revoke for agent keys.
- JWT template claims work through REST (`POST /v1/jwt_templates`), not through the SDK `request=`.
- Actor tokens create and revoke fine. OAuth apps expose PKCE S256 but no DCR in metadata.
- No audit log, event polling, or webhook endpoint API on Hobby; one Svix app per instance.
- No rate-limit headers; 120 sequential reads were not throttled.

**Process**
- Run all probes on RWX with `cache: false`; fetch results with `rwx logs <run> --task clerk-live|workos-live --output <dir>` then `grep -rhoE 'FEATURE\|agent.*'`.
- A probe that raises after the product call succeeded hides the success: print inside the try, and keep probes tolerant of SDK object shapes.
- Probes create and delete their own users, orgs, apps, permissions; a failed run can leave `ag-*` orgs or `docs:read` permissions behind (check during cleanup).

## Upstreaming to reflex-starter-template (PR #148, 2026-12-18)
- The overlay layout does not drop into the starter as-is. The starter enforces `ruff` (`select = ["ALL"]`, 88 cols, docstrings), `tach` (modules, interfaces, layers) and trunk. Auth moved to `web/components/auth/` (components layer, external `workos` + `starlette`) and `web/pages/account/` (pages layer, depends on `web.components.auth`); `tach.toml` needs a module and an interface entry for each, `web.web` must list the new page in `depends_on`, and `tests` must list the component.
- `app.py` is excluded from tach, so the route registration there needs no tach entry.
- Lint traps in the starter's trunk CI: (1) `vale` is scoped to `docs/**` but the repo has no `.vale.ini`, so ANY markdown under `docs/` fails with `E100 .vale.ini not found`: put new docs elsewhere (root `AUTH.md`); (2) `markdownlint` MD022 needs a blank line after every heading; (3) `ruff format` and `add-trailing-comma` can disagree: run `ruff format`, then `add-trailing-comma`, then `ruff format --check`; (4) `prettier` reformats unrelated README tables, so do not run it over files you only append to; (5) `pyrefly` has 11 pre-existing errors on main in `web/pages/bombadil`.
- Local checks that mirror CI: `uvx ruff check .`, `uvx ruff format --check .`, `uv run tach check`, `uv run tach check-external`, `uv run pytest`. Trunk-only checks (vale, markdownlint, add-trailing-comma) need CI or the trunk CLI.
- The starter's upstream moved while the submodule stayed pinned (`c4119a8`); the patch still applied cleanly to the newer `main`. After the PR merges: bump the submodule, shrink `projects/reflex-workos` to tests and scripts, rebase `projects/reflex-clerk`.
- Never link a private repo from a public starter PR.
- The PR code was not re-run live after the restructure (CI has no WorkOS secrets); do one live sign-in and sign-out on a preview.

## Cleanup log (2026-12-18)
Done: Vercel projects `reflex-clerk`/`reflex-workos` deleted; RWX vault `reflex-auth-tests` and its six secrets deleted (so `.rwx/reflex-auth-live.yml`, `reflex-auth-preview.yml` and `reflex-auth-cleanup.yml` fail until a vault of that name is recreated with `CLERK_SECRET_KEY`, `CLERK_PUBLISHABLE_KEY`, `CLERK_MACHINE_SECRET_KEY`, `WORKOS_API_KEY`, `WORKOS_CLIENT_ID`, `WORKOS_COOKIE_PASSWORD`); 27 leftover WorkOS probe environment roles removed with `projects/cleanup_auth_test_data.py` (run via `.rwx/reflex-auth-cleanup.yml`). The same sweep found no leftover probe users, orgs, apps, permissions, webhook endpoints, JWT templates or OAuth apps in either instance: probes clean up after themselves.
Left for the dashboard (no API/MCP can do it): WorkOS staging API key `key_01MA23G2JGENPY4E0XJ3GQ5M48`, extra redirect URIs (`https://reflex-workos-auth--isabelmay.rwx.run/auth/callback`, localhost callback) and logout URIs (`.../logged-out`), Clerk apps `bristol-ventures` and `bristol-ventures-oauth` and the `probe` machine. Left on purpose: the two sign-in users for the owner's own accounts (one in each instance; they disappear with the Clerk apps / can be removed in the WorkOS dashboard).
Keys that were pasted into chat (WorkOS staging API key, Clerk secret key and machine secret) should be treated as exposed: revoke them in the dashboards.

## Provider choice in the starter (PR #149, 2026-12-18)
- Stacked on #148 (base `add-workos-authkit`). `AUTH_PROVIDER=workos|clerk` selects the backend at import in `web/components/auth/__init__.py`; the Clerk frontend is baked into the export, so set it before `reflex export`. Shared `Identity` lives in `identity.py`; `workos.py` was `session.py`.
- Starter CI (lint, pytest, tach, trunk) only runs for PRs targeting `main`: on a stacked PR only the preview and Railway checks ran. Retarget #149 to `main` after #148 merges, then confirm lint (watch the vale, markdownlint and ruff-format vs add-trailing-comma traps listed above) before merging.
- Local checks run for #149: ruff check/format, tach check/check-external, pytest 110 passed, both providers import. Not run live.
