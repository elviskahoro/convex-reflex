"""End-to-end check of the service layer against a real Convex deployment (run via scripts/e2e.sh).

Covers every Reflex-facing call (list/add/toggle/remove/clear-completed) and the live watcher, then imports the
Reflex page module so syntax/import errors in the UI layer fail the run too.
"""
import asyncio
import importlib
import sys

from web.services import (
    tasks_add, tasks_clear_completed, tasks_counts, tasks_list, tasks_remove, tasks_toggle, watch_tasks, database,
)

bad = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        bad.append(msg)


async def texts():
    return [(d["text"], d["is_completed"]) for d in await tasks_list()]


async def settle(expect):
    """Wait until the watcher has delivered `expect` (the watcher keeps only the latest value, so rapid writes may skip intermediates)."""
    for _ in range(100):
        if await_seen() == expect:
            return
        await asyncio.sleep(0.1)


seen: list = []


def await_seen():
    return seen[-1] if seen else None


async def main():
    for d in await tasks_list():                 # clean slate
        await tasks_remove(d["_id"])
    seen.clear()
    ready = asyncio.Event()

    async def watcher():
        async for result in watch_tasks():
            seen.append([(d["text"], d["is_completed"]) for d in result["rows"]])
            ready.set()
            if len(seen) >= 6:
                return

    native = hasattr(database()._rpc, "amutation")
    print("INFO awaitable client calls (convex-py fork):", native)
    w = asyncio.create_task(watcher())
    await asyncio.wait_for(ready.wait(), 15)
    first_id = await tasks_add("first")
    check(isinstance(first_id, str) and len(first_id) > 8, "add returns the new id")
    await settle([("first", False)])
    await tasks_add("second")
    await settle([("second", False), ("first", False)])
    check(await texts() == [("second", False), ("first", False)], "list is newest first")
    docs = await tasks_list()
    new_state = await tasks_toggle(docs[1]["_id"])           # complete "first"
    check(new_state is True, "toggle returns the new value")
    await settle([("second", False), ("first", True)])
    check(await texts() == [("second", False), ("first", True)], "toggle flips is_completed")
    check(await tasks_counts() == (1, 1), f"maintained counts match (open, done) {await tasks_counts()}")
    err = None
    try:
        await tasks_add("")
    except Exception as e:  # noqa: BLE001
        err = str(e)
    check(err is not None and "empty_text" in err, "empty text is rejected server-side")
    err = None
    try:
        await tasks_add(123)  # type: ignore[arg-type]
    except Exception as e:  # noqa: BLE001
        err = str(e)
    check(err is not None and "ArgumentValidationError" in err, f"wrongly typed argument is rejected by the generated validator ({(err or '')[:60]!r})")
    await tasks_clear_completed()
    await settle([("second", False)])
    check(await texts() == [("second", False)], "clear_completed removes only completed tasks")
    await tasks_remove((await tasks_list())[0]["_id"])
    await settle([])
    check(await texts() == [], "remove deletes a task")
    await asyncio.wait_for(w, 15)
    check(seen[:3] == [[], [("first", False)], [("second", False), ("first", False)]],
          f"live watcher saw each distinct snapshot in order: {seen}")
    check(all(a != b for a, b in zip(seen, seen[1:])), f"no consecutive duplicate snapshots delivered to the watcher: {seen}")
    check(database().subscribe_calls == 1, "a single Convex subscription served the watcher")


asyncio.run(main())
for mod in ("web.pages.index.page", "web.web"):
    try:
        importlib.import_module(mod)
        check(True, f"{mod} imports")
    except Exception as e:  # noqa: BLE001
        check(False, f"{mod} imports ({type(e).__name__}: {e})")
print("\nE2E:", "ALL PASS" if not bad else f"{len(bad)} FAIL")
sys.exit(1 if bad else 0)
