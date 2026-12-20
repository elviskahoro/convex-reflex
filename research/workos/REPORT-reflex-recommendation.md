# Which is better for Reflex: Clerk or WorkOS AuthKit? Current analysis

Date: 2026-12-17. Builds on `REPORT-clerk-vs-workos.md` (measurements) and `COMPARISON-reflex-clerk-vs-workos.md` (evidence).
Status: updated 2026-12-18 after the first agent-credential batch (see the end of `COMPARISON-reflex-clerk-vs-workos.md`). Free UI is not a criterion (owner decision).

## Recommendation
**WorkOS AuthKit is the better default for Reflex**, now with higher confidence. The agent-credential batch widened the gap.

## Why WorkOS fits Reflex
1. **Reflex is server-driven.** State and events run in Python over a websocket; the browser is a thin client. WorkOS auth is also server-owned: a hosted
   login page, a sealed session cookie, and Python verification. No React wrapper is needed. Clerk needs a hand-written Reflex-to-React wrapper
   (`clerk_react.py`) that already broke once across a major (Core 2 to Core 3) and will again.
2. **Fewer runtime dependencies.** Clerk loads clerk-js from its CDN and adds about 33 KB gzip of client JS. WorkOS adds nothing to the client.
3. **Faster, simpler verification.** Identity travels in the sealed cookie: 0.05 to 0.13 s versus Clerk's 0.54 s (JWT check plus `users.get`). Clerk's 60 s JWT
   also means more refresh handling at the websocket handshake; WorkOS access tokens last 300 s with a refresh token.
4. **Headroom.** 1M MAU free versus 50k retained users; configurable session length; MFA, audit logs, Vault, feature flags, groups and an admin portal
   all worked in staging. Enterprise SSO and SCIM are the upsell path, and that is WorkOS's core business.
5. **Backend-testable.** TOTP, password, org, role and session flows ran entirely from the API with no browser. Clerk's TOTP enrollment was browser-only.

## Where Clerk is better
- Prebuilt sign-in modal, user menu and org switcher: least UI work for a first demo.
- Zero routes to own; no cookie secret or logout URI to register.
- Included custom domain on Hobby (WorkOS charges $99/month).
- Banned-user and impersonation (actor token) flows worked and were easy to probe.
- Org claims appear in the session without extra steps.

## Where WorkOS costs more
- You own four routes (`/auth/login`, `/auth/callback`, `/auth/logout`, `/logged-out`), and plain `reflex run` returns 404 for them (only the Vercel entrypoint serves them).
- Reflex's client router swallows `<a href="/auth/...">`; sign-in and sign-out need `window.location.assign`.
- Logout must end the hosted session (`get_logout_url`) and the logout URI must be registered, or the user stays signed in.
- Silent-failure traps in the SDK (dict `role`, string `password` ignored); GitHub sign-in returns an unverified email.
- No brute-force lockout observed through the API in 15 attempts (the hosted flow may differ; untested).

## Risks and unknowns
- Production-instance plan gates were not tested for either (no domain). Pricing-page limits are unverified.
- Clerk M2M verify failed in every attempt, and the Clerk JWT-template claim via the Python SDK was dropped. Both matter for agents.
- WorkOS impersonation, ban and JWT templates are untested (MCP needs reauthorization).

## What would change this recommendation
- If agent credentials (M2M, scoped API keys, OAuth for MCP) work better on Clerk, reconsider; this is the next test batch.
- If the team will not own auth routes and wants drop-in UI, choose Clerk.
- If a custom domain on the free plan is required, Clerk.

## Agent-credential results (decisive so far)
- WorkOS machine-to-machine works end to end: client credentials, scoped JWT with `org_id`, verified offline.
- Clerk M2M tokens can be created but never verified (404 in every variant tried).
- Clerk API key revocation is not reflected by `verify` (still 200, `revoked=false` after 10 s) although `GET` shows it revoked. Treat Clerk agent keys as non-revocable until fixed.
- Clerk wins on custom JWT claims (REST works), OAuth provider apps with documented PKCE, and actor tokens. WorkOS org API-key permissions and the `agents` API did not work in staging.
- Batch 2: WorkOS M2M rejects wrong secrets and over-scoped requests; API key deletion takes effect immediately; AuthKit publishes OAuth discovery with PKCE, device code, client credentials and RFC 8693 token exchange (good for agents acting for users). Dynamic client registration is not advertised, so MCP clients that require it need extra setup.
- Batch 3-5: WorkOS `client_api.create_token` gives a user- and org-scoped JWT (3600 s, verifies offline) for agents; token exchange needs a first-party client; org-key permission scoping unresolved. WorkOS audit logs record agent actors with on-behalf-of metadata (exportable after ~6 s); Clerk has no audit log API on Hobby.
- Batch 6-7: only WorkOS lets an agent self-register webhook endpoints by API and exposes rate-limit headers; neither throttled 120 sequential reads. Management gaps for agents (no Clerk app delete, MCP `dry_run` writing on WorkOS, secret keys undeletable via MCP) are listed in the comparison doc.

## Outcome
- WorkOS AuthKit was upstreamed into `elviskahoro/reflex-starter-template` as PR #148 (`AUTH.md` has setup, traps and agent credentials).
- Open items: WorkOS org-key permission slugs, Events API polling, Clerk M2M verify and API-key revoke (likely Clerk-side bugs), production-instance plan gates (needs a domain), passkeys, email code and magic link, invitations.
