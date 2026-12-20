# Convex auth overview

Source: https://docs.convex.dev/auth/overview

## Model
- Convex deployment endpoints are public, so client identity claims must be verified.
- Convex authenticates WebSocket connections and RPCs with OpenID Connect ID tokens (JWTs).
- Any service implementing the OAuth/OIDC endpoints can issue them, including your own Convex backend.

## Options
| Option | Notes |
| --- | --- |
| Convex Auth | First-party, configured in code, type-safe, transactional with the app. Best starting point; fewer features than third parties. Guide: `/auth/convex-auth/` |
| Clerk | Third-party; strong Next.js and React Native support. `/auth/clerk` |
| WorkOS AuthKit | Third-party; built for B2B; free up to 1M users. `/auth/authkit/` |
| Auth0 | Third-party; established, more built-in features. `/auth/auth0` |
| Custom | Any OIDC-compatible provider. `/auth/advanced/custom-auth` |

Third-party platforms add passkeys, 2FA, spam protection, etc.

## Service auth
External servers often have no user JWT. Expose public functions that check a shared secret (for example from an env var) before doing anything else.

## Authorization
Convex has no built-in framework (no RLS). Check in code at the start of each public function that the caller is logged in and allowed to act (for example `getAuthUserId(ctx)`, then patch only the caller's own records).

## Related pages
`/auth/functions-auth` (auth info in functions), `/auth/database-auth` (storing user info), `/auth/debug` (troubleshooting), `/llms.txt` (docs index). Base: https://docs.convex.dev

## In this repo
- WorkOS fits the AuthKit option; see `research/workos`.
- Installed skills for this work: `convex-auth`, `convex-authz`, `convex-verify`.
