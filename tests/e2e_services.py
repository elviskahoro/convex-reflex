"""End-to-end check of the service layer against a real Convex deployment (run via scripts/e2e.sh).

Checks that reads are public and anonymous mutations are rejected (toggle/remove need a real id, so they are not covered), plus the live watcher, then imports the
Reflex page module so syntax/import errors in the UI layer fail the run too.
"""
import asyncio
import importlib
import sys

from web.services import (
    tasks_add, tasks_clear_completed, tasks_counts, tasks_list, tasks_rebuild_counts,
    tasks_verify_counts, watch_tasks,
)

bad = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        bad.append(msg)


async def texts():
    return [(d["text"], d["is_completed"]) for d in await tasks_list()]


async def rejected(coro):
    try:
        await coro
    except Exception as e:  # noqa: BLE001
        return "unauthenticated" in str(e)
    return False


async def main():
    """Mutations require a signed-in WorkOS user (auth=True), so anonymous callers must be rejected; reads stay public."""
    check(await texts() == [], "list is readable anonymously (and empty on a fresh backend)")
    check(await tasks_counts() == (0, 0), "counts are readable anonymously")
    check(await rejected(tasks_add("x")), "anonymous add is rejected")
    check(await rejected(tasks_clear_completed()), "anonymous clear_completed is rejected")
    check(await tasks_verify_counts() == [], "verify reports no drift on a fresh backend (GH73)")
    check(await rejected(tasks_rebuild_counts()), "anonymous rebuild is rejected (GH74)")
    check(await texts() == [], "rejected mutations wrote nothing")
    async for result in watch_tasks():
        check(result["rows"] == [], "live watcher delivers the (empty) list anonymously")
        break


asyncio.run(main())
for mod in ("web.pages.index.page", "web.web"):
    try:
        importlib.import_module(mod)
        check(True, f"{mod} imports")
    except Exception as e:  # noqa: BLE001
        check(False, f"{mod} imports ({type(e).__name__}: {e})")
print("\nE2E:", "ALL PASS" if not bad else f"{len(bad)} FAIL")
sys.exit(1 if bad else 0)
