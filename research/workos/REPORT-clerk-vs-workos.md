# Clerk vs WorkOS AuthKit for a Reflex app, free plans: report

Date: 2026-12-17. Evidence and raw results: `COMPARISON-reflex-clerk-vs-workos.md`. How-to and traps: `AUTH-OVERLAYS-NOTES.md`.
Both providers were integrated as thin overlays on the `reflex-starter-template` submodule (`projects/reflex-clerk`, `projects/reflex-workos`)
and tested with real code: offline tests, live API probes, headless-browser flows, real GitHub and Google sign-ins by the owner, and preview deploys
on Vercel and RWX. Dev (Clerk) and staging (WorkOS) instances were used, which do not enforce paid-plan gates.

## Bottom line
- **Both work end to end** for sign-in (GitHub, Google, password), sign-out, organizations, roles, sessions, API keys, webhooks, and server-side
  session verification inside Reflex's websocket handshake.
- **Pick WorkOS AuthKit** if you want the server to own auth with no frontend dependency, the largest free allowance (1M MAU), and fast
  verification (identity travels in the sealed cookie). Expect to own four routes and the cookie/logout details.
- **Pick Clerk** if you want prebuilt sign-in, user-menu and organization-switcher UI and the fewest moving parts on the server. Expect to
  maintain a hand-wrapped React SDK across Clerk majors, a smaller free allowance (50k retained users), and a CDN script at runtime.
- **Not decided by this work:** real free-plan limits in production. No domain was available, so production-instance gates are untested.

## Free plan, per the pricing pages (not enforced on dev/staging)
| | Clerk Hobby | WorkOS AuthKit |
|---|---|---|
| Users | 50,000 monthly retained users | 1,000,000 MAU free |
| Organizations | included (100 monthly retained orgs; 20 members each per the page, dev instance showed a lower cap) | not on the pricing page; works in staging |
| SSO / Directory Sync | not included | paid, from $125 per connection |
| MFA | not included | AuthKit feature, no separate price listed |
| Custom domain | included | $99/month |
| Social providers | up to 3 | all enabled ones in staging |
| Branding removal | not included | not stated |
| Session length | fixed 7 days | configurable |
| Audit logs | 1 day of application logs | paid |

## What was measured
| | Clerk | WorkOS |
|---|---|---|
| Overlay Python (non-test) | 178 lines | 196 lines |
| Routes you own | 0 | 4 (`/auth/login`, `/auth/callback`, `/auth/logout`, `/logged-out`) |
| Client JS (gzip) | 207 KB plus clerk-js from Clerk's CDN | 174 KB |
| Verify a session server-side | 0.54 s (JWT check + `users.get` for email/name) | 0.05 to 0.13 s (sealed cookie) |
| Token lifetime | 60 s session JWT | 300 s access token + refresh token |
| Real GitHub sign-in | pass | pass (email came back unverified) |
| Real Google sign-in | pass | pass (email verified) |
| Org claim in session | present without extra steps | needs a session issued for the org |
| TOTP MFA | browser-only enrollment | enrolled and verified from the API |
| API keys | works once enabled in the dashboard | works |
| Custom roles | works in dev (pricing says Admin/Member only on Hobby) | works in staging |
| Brute-force limit via the API | not testable from the backend; config says lockout at 10 attempts | none observed in 15 attempts |
| Banned user | blocked at session creation | not probed |
| Impersonation | works (actor tokens) | off by default, not probed |
| Vercel preview deploy | pass | pass |

## Bugs the testing found (all fixed in the overlays)
1. **Clerk Core 2 vs Core 3:** the pinned `@clerk/clerk-react` was refused by new Clerk apps ("outdated version of Clerk"). Moved to `@clerk/react` 6.x and `<Show>`.
   Found by a real sign-in attempt; server-side tests had passed.
2. **WorkOS session user is a dict:** identity came back empty. Found by the first live test.
3. **WorkOS sign-out 404:** Reflex's client router swallows internal links; and clearing the cookie left the hosted AuthKit session alive.
4. **Vercel deploy:** the starter's `uv.lock` lacked the auth dependency; the compose script now re-locks.
5. **WorkOS SDK silent ignores:** a dict `role` and a string `password` are accepted and ignored.
6. **Test infrastructure:** RWX cached live-probe tasks and replayed stale results for three runs; fixed with `cache: false`.

## Ergonomics verdict
Both are about 180 to 200 lines of overlay and about 40 lines of patch to the starter. Clerk's cost is ongoing (a React wrapper that breaks on majors, an
extra 33 KB plus a CDN script); WorkOS's cost is up-front (routes, a Fernet cookie secret, hosted-session logout, registering redirect and logout
URIs per origin, https redirect URIs behind proxies). In this repo's setting a Reflex page cannot use a provider's React components for free, so
WorkOS's hosted-page model fits Reflex more naturally, and Clerk's UI advantage is partly spent on the wrapper.

## Not tested
- Production instances and the real free-plan gates (needs a verified domain).
- Identity linking across providers sharing an email (skipped by decision).
- Clerk M2M token verification (create works; verify returned `m2m_token_not_found`, cause unresolved).
- WorkOS magic auth (off by default), invitations on both (send real mail), SSO and Directory Sync (paid).
- Load and scale (out of scope by decision).

## Reproduce
```bash
git submodule update --init projects/reflex-starter-template
projects/reflex-starter-template-overlays.sh clerk   # or workos; composes projects/reflex-<v>/build
rwx run .rwx/reflex-auth-overlays.yml --wait         # offline tests for both
rwx run .rwx/reflex-auth-live.yml --wait             # live probes (needs the reflex-auth-tests vault)
rwx run .rwx/reflex-auth-preview.yml --wait          # private preview apps for browser sign-in
```

## Leftovers to clean up
WorkOS staging: the API key shared in chat, a probe role and permission, extra redirect/logout URIs, test users. Clerk: apps `bristol-ventures`,
`bristol-ventures-oauth` and the `probe` machine, plus the shared secrets. RWX: the `reflex-auth-tests` vault.
