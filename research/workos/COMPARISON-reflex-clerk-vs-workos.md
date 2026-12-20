# Clerk vs WorkOS AuthKit on the Reflex starter

Baseline: the `projects/reflex-starter-template` submodule. Variants (overlays composed by `projects/reflex-starter-template-overlays.sh`):
`projects/reflex-clerk` and `projects/reflex-workos`. Each adds a `/account` page, `web/auth.py`
and an offline test; everything else is identical. GitHub-only sign-in and Organizations are
configured in the Clerk dev instance (`linear-inbox`).

| | Clerk | WorkOS AuthKit |
|---|---|---|
| Reflex integration | None. Wrap `@clerk/clerk-react` by hand (`web/clerk_react.py`, ~40 lines) | None needed: hosted redirect flow, no frontend SDK |
| Sign-in UI | Clerk components (modal, `UserButton`, `OrganizationSwitcher`) rendered in the Reflex page | Hosted AuthKit page; the app only links to `/auth/login` |
| Python SDK | `clerk-backend-api`; `authenticate_request` takes any object with `.headers`, so a 3-line shim fits Reflex state | `workos`; `authenticate_with_code`, sealed-session cookie, `authenticate_with_session_cookie` |
| Session carrier | `__session` cookie set by clerk-js, read from websocket handshake headers | `wos-session` httpOnly cookie set by our callback route, read the same way |
| Extra server routes | None | `/auth/login`, `/auth/callback`, `/auth/logout` added to the Reflex ASGI app |
| Secrets | `CLERK_SECRET_KEY`, publishable key baked into the JS export | `WORKOS_API_KEY`, `WORKOS_CLIENT_ID`, `WORKOS_COOKIE_PASSWORD` |
| Email/name in session | Not in token; one extra `users.get` call | In the sealed session user object |

> Summary and recommendation: `REPORT-clerk-vs-workos.md`. How-to and traps: `AUTH-OVERLAYS-NOTES.md`. The sections below are the
> evidence, in the order it was gathered; later sections correct earlier ones (for example, the first table predates the sign-in and
> deploy tests).

## Live results (2026-12-17, free plans, dev/staging instances)

Run: compose the overlay (`reflex-starter-template-overlays.sh <v>`), export the keys, then
`uv run pytest tests/test_auth.py tests/test_live.py -s`. Live tests are skipped without keys, create
a throwaway user and organization, and delete them afterwards. Clerk app `bristol-ventures`
(b2b-saas template); WorkOS Staging environment.

| Check | Clerk | WorkOS |
|---|---|---|
| Real session verifies through `web/auth.py` | pass, 0.54 s (JWT verify + `users.get`) | pass, 0.05-0.13 s (sealed cookie, no extra call) |
| Tampered token/cookie rejected | pass | pass |
| Org id in session | pass: `org_id` present for a user who just created an org (creator is auto-active) | pass, but only when the session is issued for that org (`authenticate_with_refresh_token(organization_id=...)`) |
| Offline tests | 1 | 2 |
| Integration code | `auth.py` 53 + `clerk_react.py` 45 lines | `auth.py` 106 lines (3 routes) |

### What the live runs caught
- **WorkOS overlay bug (fixed):** `authenticate_with_session_cookie` returns `user` as a plain dict. The original `getattr(user, "id")` returned empty strings, so every signed-in user looked anonymous. Offline tests could not see this.
- **WorkOS cookie password:** must be a Fernet key, not "any 32+ chars" (the old docstring was wrong). Wrong value raises `Fernet key must be 32 url-safe base64-encoded bytes`.
- **WorkOS SDK:** `create_user(password=...)` needs `PasswordPlaintext(password=...)`; a bare string is silently ignored and sign-in then fails with `invalid_credentials`. Membership lives on `client.organization_membership.create_organization_membership`.
- **WorkOS staging:** users on `@example.com` hit `sso_required` (a seeded test SSO connection claims that domain). Use another domain in tests.
- **Clerk SDK:** `users.create` takes keyword args; `sessions.create`/`organizations.create` take `request=`. `sessions.create` + `create_token` mints a real signed `__session` JWT without a browser, which is what makes the Clerk live test possible.

### Free-plan gates
- **Clerk (dev instance):** a dry-run config patch enabling authenticator-app MFA, a 30-day session and hiding Clerk branding was accepted. Dev instances do not enforce Hobby limits; the pricing page says these are Pro features, so expect the gate at production. Not verified on a production instance.
- **WorkOS (staging):** MFA set to Optional and passkeys enabled were both accepted and applied (then reverted to Off/disabled). Staging does not gate them. Production gating unverified. Note: the WorkOS MCP `dry_run` flag does NOT prevent the write. Pricing page: SSO and Directory Sync from $125/connection, custom domain $99/month, audit logs paid.
- Hobby/AuthKit free tiers per the pricing pages: Clerk 50k retained users, no SSO/MFA/branding removal, 3 social providers, 7-day sessions; WorkOS 1M MAU free, SSO/dsync/custom domain/audit logs paid.

### Ergonomics read
- Clerk wins on prebuilt UI (modal, `UserButton`, `OrganizationSwitcher`) and org handling in the token; it costs a hand-wrapped React lib, a `users.get` round trip for email/name, and no Python-side sign-in.
- WorkOS wins on server-only simplicity (no frontend SDK, identity inside the sealed cookie, faster verify) and the 1M free MAU; it costs three routes to own, a Fernet cookie secret, and per-org session re-issue for org claims.

### Browser and websocket path (headless Chrome, real Reflex server)
- **WorkOS, hosted login, end to end: pass.** `/auth/login` 307s to the AuthKit page (`*-staging.authkit.app`); email then password; callback seals the cookie; `/account` shows the signed-in email, name and organization. Script: `overlay/scripts/e2e_hosted_login.py`.
- **WorkOS, injected sealed cookie: pass.** The Reflex websocket handshake carries `wos-session`; `/account` shows the user; a fresh anonymous context shows "Sign in". Script: `overlay/scripts/e2e_cookie.py`.
- **Clerk, injected `__session`: pass server-side.** The websocket handshake carried the cookie and the page rendered "Server verified: <email>". The "Sign in" control still shows because clerk-js has no browser-side session in this test; a real GitHub sign-in is the one thing still untested for Clerk. Script: `overlay/scripts/e2e_cookie.py`.
- **Gotcha:** the WorkOS `/auth/*` routes are mounted only in the Vercel entrypoint (`app.py`). Plain `reflex run` returns 404 for them. To test locally, export with `scripts/vercel_build.py`, then run the ASGI app with `REFLEX_WEB_WORKDIR=$PWD/.web REFLEX_LOCAL_SINGLE_PORT=1 REFLEX_API_URL=http://localhost:8000` set, via `uv run uvicorn app:app --port 8000`.
- **Sandbox:** Playwright needs `sudo dnf install libatomic`; use `executable_path=/usr/bin/google-chrome`.

### Vercel preview deploy (team `elviskahoro`, Hobby)
- **WorkOS: pass.** Preview `reflex-workos-erkwudu0t-elviskahoro47.vercel.app` built in 24 s; hosted AuthKit login end to end lands on `/account` signed in (headless Chrome, with the project's automation bypass because preview Deployment Protection is on by default).
- **First deploy failed, and the cause is a real overlay gotcha:** Vercel installs from `uv.lock`, and the starter's lockfile has no `workos`/`clerk-backend-api`, so the build died with `ModuleNotFoundError: workos`. `reflex-starter-template-overlays.sh` now runs `uv lock` after patching.
- **Clerk: pass.** Preview `reflex-clerk-4cezvuf99-elviskahoro47.vercel.app` ready in 25 s; a real `__session` token injected in headless Chrome rendered "Server verified: <email>" and the name via the Vercel Function websocket. Real GitHub sign-in through clerk-js still untested.
- **New-project gotcha (both):** the first `vercel deploy` of a freshly linked project targets Production, where the Preview-scoped env vars don't exist, so the build fails. Redeploy and it goes to Preview (or add the envs to Production first).
- Each preview URL needs its own redirect URI registered in WorkOS (`/auth/callback`). A stable alias or custom domain avoids that. Clerk needs no redirect registration for this flow.
- The Vercel envs are Preview-scoped secrets: `WORKOS_API_KEY`, `WORKOS_CLIENT_ID`, `WORKOS_COOKIE_PASSWORD`.

### Bug found by a real sign-in attempt: Clerk Core 2 vs Core 3
- The overlay pinned `@clerk/clerk-react@5.61.3` (Core 2). A Clerk app created now rejects it in the sign-in modal: "This app uses an outdated version of Clerk, so signing in isn't available right now."
- **Why the earlier tests missed it:** they injected a server-minted `__session` token and never opened the modal, so clerk-js was never asked to sign anyone in. Server-side verification was fine; the browser half was broken.
- **Fix:** Core 3 is `@clerk/react` (6.x), and `SignedIn`/`SignedOut` became `<Show when="signed-in|signed-out">`. `web/clerk_react.py` now wraps `@clerk/react@6.22.2`; the modal renders with GitHub, Google and email/password. Script: `overlay/scripts/e2e_signin_modal.py`.
- **Cost of the hand-wrapped React lib:** every Clerk major version is a manual port here, and nothing in Reflex tells you. WorkOS has no frontend SDK to go stale.
- Test gotcha: setting an `X-RWX-Access-Token` header on every request makes the browser's cross-origin script load of clerk-js fail CORS preflight. Use the cookie from `POST /.rwx/auth/session` instead.

### Real GitHub sign-in (done by the owner in a browser, on the RWX preview apps)
- **Clerk: pass.** One user created from GitHub: username, first/last name, avatar and email (`github@...`) filled in; email verified by the provider (`from_oauth_github`); no password; scopes `read:user user:email`.
- **WorkOS: pass.** One user created from GitHub with the same email, but `email_verified: false`. AuthKit's `isEmailVerificationRequired` is on in staging, so a follow-up verification step is expected for such users; Clerk trusts the provider's verified email. Worth knowing before gating features on a verified email.
- **Google sign-in, both pass.** Clerk: user created with first/last name, Google avatar, email verified via `from_oauth_google`, no username (GitHub supplied one), scopes `openid email profile`. WorkOS: user created with first/last name, `email_verified: true`, one identity `GoogleOAuth` keyed by the Google subject id. So WorkOS marks Google emails verified but marked the GitHub one unverified.
- **Identity linking: not tested.** The GitHub users were deleted before the Google runs (to reset a stuck session), so neither provider saw two providers sharing an email. Needs a second run if wanted.

### Bug found by the owner: sign-out 404 (WorkOS)
- **Symptom:** clicking "Sign out" showed Reflex's "404: Page not found" and left the user signed in.
- **Cause 1 (Reflex):** `rx.el.a(href="/auth/logout")` is intercepted by Reflex's client-side router, which has no such page, so the request never reaches the server route. Server routes need a full-page navigation: the buttons now call `window.location.assign(...)` via `rx.call_script`. (`rx.redirect(..., is_external=True)` did not navigate in this setup.) The "Sign in" link had the same bug.
- **Cause 2 (WorkOS):** clearing our `wos-session` cookie does not end the AuthKit hosted session, so the next `/auth/login` signs the user straight back in. `/auth/logout` now redirects to `get_logout_url(session_id, return_to=/logged-out)`; the return URL must be registered as a logout URI in WorkOS.
- **Verified in headless Chrome on the RWX preview:** sign in, click Sign out, land on `/logged-out` ("You are signed out"), then Sign in again shows the AuthKit email prompt. Script: `overlay/scripts/e2e_logout.py`.
- **Clerk:** gained an explicit `SignOutButton` (redirects to `/logged-out`) next to the user menu. Not yet verified: it needs a real clerk-js session.
- **Comparison point:** WorkOS makes you own logout correctness (cookie plus hosted session plus allowed return URL); Clerk's `UserButton`/`SignOutButton` handle it in the browser SDK.

### Feature matrix (live probes, free plan, dev/staging; RWX run `01a285362e98721c9bfaa0a01532bfbd`)
Probes: `overlay/tests/test_features.py` in each overlay; pipeline `.rwx/reflex-auth-live.yml`. Dev/staging instances do
not enforce plan gates, so PASS here means "the API works", not "free in production".

| Feature | Clerk | WorkOS |
|---|---|---|
| User update, public/private metadata | PASS (public + private metadata) | PASS (string metadata, external id) |
| Weak password rejected | PASS (min 15 characters in the new app) | PASS (strength policy, min 10) |
| Ban / unban | PASS | not probed (staging has user ban status via MCP) |
| Programmatic sign-in without a browser | PASS: backend `sessions.create` + `create_token`; also sign-in tokens (ticket + URL) | PASS: `authenticate_with_password` returns real tokens |
| Magic auth / email code | not probed (email code is Clerk's default factor) | FAIL: "Magic Auth is disabled" until enabled in settings (`authentication_method_not_allowed`) |
| TOTP MFA enroll + verify | not possible from the backend: enrollment is a browser flow | PASS end to end with `pyotp` (enroll, challenge, verify) |
| Organization, membership, role change | PASS (`org:member` to `org:admin`) | PASS (`member` to `admin`) |
| Custom roles | PASS in dev (pricing: Admin/Member only on Hobby without the Enhanced B2B add-on) | PASS: environment role + permission created and attached |
| Organization invitations | skipped, needs a real mailbox (`INVITE_EMAIL`) | skipped, same; bad domains are rejected with `email_domain_not_deliverable` |
| Sessions list + revoke | PASS | PASS |
| Access/session token lifetime | 60 s session JWT (refreshed by clerk-js); claims `exp fva iat iss nbf pla sid sts sub v` | 300 s access token + refresh token; claims `auth_time client_id exp iat iss jti sid sub` |
| Custom JWT claims | PASS: JWT templates create | not probed from Python (JWT template is MCP/dashboard) |
| API keys | PASS after enabling User and Organization API keys on the dashboard page `~/platform/api-keys/configure` (create + verify; before that: `feature_not_enabled` 403). Enabled on the Hobby plan, no upgrade prompt | PASS: organization API key create + validate |
| M2M tokens | create PASS with the machine's own `ak_` secret (the instance secret returns 401 `machine_secret_key_invalid`); verify FAILED with both the instance and machine keys (`m2m_token_not_found`), cause unresolved (wrong attribute or verification needs another call shape) | no equivalent probed |
| Allowlist | PASS | n/a (Radar lists, paid beyond 1,000 checks) |
| Webhooks | PASS: Svix app created (Clerk delivers through Svix) | PASS: endpoint create/delete, signing secret returned by the API |
| Events API | n/a | PASS: `events.list_events` |
| List/search users | PASS | PASS |

Silent-ignore traps in the WorkOS SDK: a plain dict for `role` and a plain string for `password` are accepted and
ignored with no error. Clerk's SDK raised `TypeError` for wrong argument shapes instead.

**Cleanup owed in WorkOS staging:** the custom-role probe leaves an environment role and permission behind (the
SDK has no delete for environment roles; delete them with the MCP `deleteRole` / `deletePermission` when it is
authorized, or in the dashboard). Slugs start with `r` / `p:r` plus 6 hex characters.

### Feature matrix, batch 2 (live probes, same RWX pipeline; `tests/test_features2.py`)
| Feature | Clerk | WorkOS |
|---|---|---|
| Import users with bcrypt hashes | PASS (`password_digest` + `password_hasher`; `verify_password` true) | PASS (`PasswordHashed`; signs in with the original password) |
| Change a user's password | `users.update(password=...)` accepted; the old password is then rejected (`verify_password` raises 422 "incorrect password" rather than returning false) | PASS; old password rejected |
| Email verification | verified by the provider for OAuth; email-code is the default factor | password users are created unverified and **sign-in is blocked** with `email_verification_required` (403) until verified |
| Offline JWT verification (JWKS) | PASS (`{iss}/.well-known/jwks.json`, RS256) | PASS (`get_jwks_url(client_id)`, RS256) |
| Custom claims in a token | JWT template create works, but the SDK's typed-dict `claims` were **silently dropped** (template claims sent: empty) so the minted token had no custom claims; REST path untested | JWT templates are dashboard/MCP only (not probed) |
| Blocklist | PASS | n/a |
| Organization metadata | PASS (public + private merge) | organization `metadata` on create/update (not probed beyond users) |
| Organization verified domains | FAIL `organization_domains_not_enabled` until enabled in instance settings | PASS (domain created in `pending` state) |
| Secret storage | n/a | PASS: Vault store, read back, delete |
| Audit logs | Admin Logs are Business-only | PASS: schema registered and event accepted (SDK needs its dataclasses, dicts raise `to_dict` errors) |
| Feature flags | n/a (Clerk Billing features instead) | PASS: API works (0 flags defined) |
| Admin portal (customer SSO setup link) | n/a | PASS: link generated |
| Groups | n/a | PASS: organization group created |
| SSO / Directory Sync listing | enterprise connections are Pro | PASS read-only (0 connections, 0 directories) |
| Billing product | PASS: plans listing works (Clerk Billing, a separate paid product) | n/a |
| Testing tokens (bypass bot protection in E2E tests) | PASS | n/a (no CAPTCHA by default) |
| Waitlist | PASS (entry `pending`) | `isWaitlistEnabled` flag exists (off); not probed |
| Redirect URL allowlist | PASS | redirect/logout URIs managed per application (MCP/CLI) |
| Second email + primary switch | PASS | not probed |
| Custom organization permission | PASS | PASS (earlier batch) |

### Security probes (live; Clerk instance config values are documented, behaviour only where stated)
| Probe | Clerk | WorkOS |
|---|---|---|
| Repeated wrong passwords | not probed behaviourally (the backend API cannot attempt a password sign-in). Config: lockout after 10 attempts for 60 minutes, enabled by default | 15 wrong attempts via the backend API all returned `invalid_credentials`, and the correct password still worked afterwards: **no lockout or rate limit on this path**. Radar (bot/fraud) is a separate setting; the browser path may differ |
| Account enumeration | config `enumeration_protection: bulk`; not probed behaviourally | Known and unknown emails return the same error code, `invalid_credentials` (the message echoes the submitted email, so it does not leak which one exists) |
| Banned user gets a session | blocked: 403 "User banned" | not probed (ban status is MCP/dashboard) |
| Impersonation | PASS: backend `actor_tokens.create` returns a sign-in URL | feature flag exists (`isImpersonationEnabled`, off in staging); not probed |
| Breached-password check | on by default (`enforce_hibp_on_sign_in`) | `isPasswordPwnedRequired` off by default |
| Bot protection | CAPTCHA off by default (config) | Radar, 1,000 free checks |

The WorkOS result matters if you rely on the provider for brute-force protection: a server-side caller using the API key sees no
throttling, so rate limit your own login route.

### Ergonomics, measured
| | Clerk | WorkOS |
|---|---|---|
| Overlay code (non-test Python) | 178 lines | 196 lines |
| Patch to starter files | 34 lines (dependency, route) | 49 lines (dependency, route, auth routes in `app.py`) |
| Test code (offline + live + feature probes) | 299 lines | 307 lines |
| Python SDK | `clerk-backend-api` 7.2.0 | `workos` 10.9.0 |
| Client JS shipped by the app (gzip, all chunks) | 207 KB, plus clerk-js loaded at runtime from Clerk's CDN (`clerk.browser.js`, a cross-origin request that must pass CSP/CORS) | 174 KB (no frontend SDK) |
| Routes you own | none | `/auth/login`, `/auth/callback`, `/auth/logout`, `/logged-out` |
| Sign-in UI you build | none (Clerk modal: email, GitHub, Google) | none (hosted AuthKit page on `*.authkit.app`) |
| Env vars | 2 (`CLERK_SECRET_KEY`, `CLERK_PUBLISHABLE_KEY`) | 3 (`WORKOS_API_KEY`, `WORKOS_CLIENT_ID`, `WORKOS_COOKIE_PASSWORD`) plus `WORKOS_REDIRECT_URI` behind proxies |
| Dashboard steps before it works | none for dev (instance auto-created, social on by default) | register redirect URI(s) and logout URI(s) per origin |
| Setup gotchas hit | Core 2 vs Core 3 package, `Show` rename, clerk-js CDN script vs header-based auth in tests | Fernet cookie secret, dict-shaped session user, hosted-session logout, https redirect URI behind proxies, router-swallowed links |
| Silent failures | none seen (SDK raises on wrong shapes) | dict role and string password accepted and ignored |

Rough verdict so far: similar amounts of code. Clerk spares you routes, hosted-page redirect URIs and logout correctness
but you carry a hand-wrapped React SDK that breaks on majors and ships 33 KB more JS plus a CDN dependency; WorkOS keeps
the frontend dependency-free and faster to verify (identity in the cookie) at the price of owning four routes and the
cookie/logout details.

### Still not verified
- Clerk browser sign-in through clerk-js (needs a GitHub login).
- Clerk production-instance gating; WorkOS MFA/SSO gates.

## Agent credentials batch (2026-12-18, RWX run 01a2868f528f78239764ba0141615f83)
Probes: `reflex-*/overlay/tests/test_agent.py`.

| Probe | Clerk (dev) | WorkOS (staging) |
|---|---|---|
| Machine-to-machine token | create OK (201); **verify 404 "M2M Token not found"** with machine key and instance key, `token`/`secret` body, opaque and JWT format. Still broken | **Works end to end.** M2M app + client secret, `client_credentials` at `https://<authkit-host>/oauth2/token`, JWT verified offline via JWKS; claims `aud client_id exp iat iss jti org_id scope sub`, scope and org_id as requested |
| Scoped user API key | create with scopes, verify returns scopes | org keys: permission slug `docs:read` rejected as invalid even after creating it as an environment permission (unresolved) |
| Revoke an API key | `revoke` returns 200 and `GET` shows `revoked=true`, but **`verify` still returns 200 with `revoked=false` for 10+ seconds** (security trap: an agent key stays usable after revoke) | delete works; re-validate after delete not captured (probe aborted before reaching it) |
| Org-owned API key | works (subject = org) | works (earlier batch) |
| Custom JWT claims | **work via REST** (`claims` returned); the SDK path drops them | not available via the SDK |
| Act on behalf of a user | actor tokens create + revoke OK | `client_api.create_token(org, user)` exists; not exercised |
| Be an OAuth provider | OAuth apps create; discovery metadata 200, PKCE S256, **no dynamic client registration** | AuthKit metadata paths 404 on api.workos.com (host is the AuthKit domain; not retried); 0 OAuth resources |
| Device-code flow | OAuth app has `device_authorization_grant_enabled` field | `/user_management/authorize/device` returns device_code, user_code, verification_uri |
| Agent blueprints (`client.agents`) | n/a | SDK has them; **API returns 404 on POST /agents/blueprints** (not live for this environment) |

Learnings: `um/authenticate` with `client_credentials` returns `invalid_client`; the M2M token endpoint is on the AuthKit domain, which can be derived from the device-flow `verification_uri`.

### Agent credentials batch 2 (WorkOS, 2026-12-18)
- **M2M negatives:** wrong client secret 401; requesting a scope the app lacks 400 `invalid_scope`; default scope 200, token lifetime 3600 s.
- **API key delete is immediate:** re-validation right after delete returns no `api_key` (0 s and 5 s). Contrast Clerk, where `verify` kept accepting a revoked key.
- **AuthKit-domain discovery** (`<name>.authkit.app`): `/.well-known/oauth-authorization-server` and `openid-configuration` return 200, PKCE S256, grants include `authorization_code`, `refresh_token`, device code, **token exchange (RFC 8693)**, and `client_credentials`. No `registration_endpoint` shown (dynamic client registration not enabled by default), no `oauth-protected-resource` metadata (404, the MCP resource server side is ours to serve).
- **`client_api.create_token(organization_id, user_id)`** succeeded for a member user; the probe's own field listing crashed afterwards (pydantic object has no `__dict__`), so the token's shape is unrecorded. Probe fixed, not rerun.
- Token exchange grant is the likely route for agents acting on behalf of a user in WorkOS; untested.

### Agent credentials batch 3 (WorkOS token exchange)
- `client_api.create_token(organization_id, user_id)` returns a JWT for a member user (server-minted, no password or browser). Useful as a scoped, org-bound credential an agent can hold for a user. Claims not decoded yet.
- RFC 8693 token exchange with an M2M app as the client: **400 `unauthorized_client`: "The token exchange grant requires a first-party client."** Using the environment client id without a secret: 401 `invalid_client`. So exchange is limited to first-party clients; the request shape that works is unconfirmed.
- Password login with the API key as client secret works (`/user_management/authenticate`, 200), the basis for headless user tokens.

### Agent credentials batch 4 (WorkOS)
- `client_api.create_token` JWT: `aud/iss=https://api.workos.com`, `sub=user_…`, `org_id`, `sid`, `permissions`, `jti`, 3600 s TTL; **verifies offline with the client JWKS**. A user-and-org-scoped agent credential with no browser; the `sid` ties it to a session.
- Org API key `permissions=[...]` is still rejected (422 invalid slug) for environment permissions with no resource type; resource types `organization_api_key` and `api_key` do not exist (404). Org-key permission scoping remains unresolved; keys work without permissions.

### Agent credentials batch 5: audit trail of agent actions
- **WorkOS audit logs work for agents:** an event with `actor.type="agent"`, a name and metadata (`on_behalf_of`, `scope`, `run_id`) is accepted, appears in an export about 6 s later (first attempt immediately after the write returned `no_audit_log_events_found`, so poll), and the CSV contains the actor type and the metadata. Registering a schema per action first is required.
- **Clerk:** no audit log API on Hobby (only 1 day of application logs); the same probe was not runnable.

### Agent credentials batch 6: events and webhooks as agent triggers
- **Clerk:** no endpoint management or event polling in the Backend API (`/events` and `/webhooks/endpoints` 404). Webhooks exist only through a Svix app (one per instance; the probe's `POST /webhooks/svix` returned "only one allowed" because an earlier probe's app existed, then `DELETE` returned 204). Endpoints are configured in the Svix portal, so an agent cannot self-register a webhook programmatically through Clerk's API.
- **WorkOS:** webhook endpoints are creatable and deletable via API and return a signing secret, so an agent can self-register a trigger. Events API polling did not return a fresh `user.created` within 30 s (inconclusive: either lag or filter; not retried). Signature verify probe failed only because my fake payload lacked `first_name` (harness error, not product).

### Agent credentials batch 7: rate limits and management coverage
- **Rate limits (120 sequential reads, ~8 req/s):** neither provider throttled (120 x 200). WorkOS returns `x-ratelimit-limit/remaining/reset` headers so an agent loop can pace itself; Clerk returned no rate-limit headers. Not a scale test; the real limits remain undiscovered.
- **WorkOS Events API polling:** `organization.created` was not seen in 120 s (and `user.created` earlier in 30 s). Treat polling as unreliable for triggers until explained; webhooks are the supported route.
- **Management coverage gaps found during this work (MCP, CLI, API):**
  - Clerk: no way to delete an application (MCP, CLI or API); dashboard only. Instance features (API keys, M2M) must be enabled in the dashboard first. SDK `jwt_templates.create` drops claims (REST works). Webhook endpoints not manageable by API.
  - WorkOS: MCP `dry_run` actually writes; MCP cannot delete environment secret keys (dashboard only); the MCP needed reauthorization mid-session; SDK silently ignores wrong-typed arguments (`role`, `password`); org API-key permissions and `agents` blueprints not usable in staging.
  - Both: live probes cache on RWX unless `cache: false`.
