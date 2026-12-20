# WorkOS exploration (Build Break week one)

Copied from the bristol-ventures monorepo (`projects/reflex-workos/` and the reports beside it) so the evidence in `hackathon.md` is checkable here. Dates are 2026-12-16 to 2026-12-18.

- `overlay/`, `patches/`: the WorkOS AuthKit overlay on the Reflex starter, its tests, live feature and agent-credential probes (`overlay/tests/`), and browser e2e scripts (`overlay/scripts/`). The runnable version of the sign-in is in `web/components/auth/`.
- `REPORT-reflex-recommendation.md`: WorkOS AuthKit as the default for Reflex, and why.
- `REPORT-clerk-vs-workos.md`, `COMPARISON-reflex-clerk-vs-workos.md`: measured comparison against another provider, kept as research only.
- `AUTH-OVERLAYS-NOTES.md`: traps and learnings.
- `cleanup_auth_test_data.py`: one-off cleanup of probe data in staging.

The probes need real WorkOS credentials (`WORKOS_API_KEY`, `WORKOS_CLIENT_ID`) and are not run in CI here. Test users use throwaway `bristol-live-test.dev` addresses generated per run.
