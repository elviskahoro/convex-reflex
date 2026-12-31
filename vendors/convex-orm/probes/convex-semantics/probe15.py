# GH77 D2 live-socket test: LiveQuery resubscribes when an argument changes (old subscription
# torn down, no stale snapshots) and cleans up when the session ends (aclose -> channel gone).
# Runs over a real websocket against a real Convex backend (local deployment via run_diff.sh,
# or any CONVEX_URL incl. a Cloud dev deployment: CONVEX_URL=... python probe15.py).
import os, sys, asyncio
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../python")); sys.path.insert(1, os.path.join(HERE, "../../golden"))
from convex_orm import Program
from convex_orm.runtime import Database
from convex_orm.live import LiveQuery, UNSET
from programs import PROGRAMS

mine = Program("my_tasks", PROGRAMS["my_tasks"])
add = Program("add_task_for", PROGRAMS["add_task_for"])
db = Database(os.environ["CONVEX_URL"])
bad = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: bad.append(msg)

async def wait_value(q, pred, timeout=10):
    async def poll():
        while not pred(q.value):
            await asyncio.sleep(0.05)
    await asyncio.wait_for(poll(), timeout)

def texts(v):
    return [x["text"] for x in v["rows"]] if isinstance(v, dict) else None

async def main():
    await asyncio.to_thread(db._rpc.mutation, "diff:reset", {})
    await db.mutate(add, owner="me", text="one")
    await db.mutate(add, owner="you", text="yours")

    q = LiveQuery(db, mine, owner="me")
    await q.start()
    await wait_value(q, lambda v: texts(v) == ["one"])
    check(True, "initial subscription delivers current rows over the socket")
    check(db.subscribe_calls == 1, "one Convex subscription opened")

    await db.mutate(add, owner="me", text="two")
    await wait_value(q, lambda v: texts(v) == ["one", "two"])
    check(True, "live push after a write updates the value")

    changed = await q.set_args(owner="you")
    check(changed is True, "set_args reports the resubscribe")
    check(q.value is UNSET, "value cleared on resubscribe (no stale snapshot observable)")
    await wait_value(q, lambda v: texts(v) == ["yours"])
    check(True, "new subscription delivers the new owner's rows")
    check(db.subscribe_calls == 2, "second Convex subscription opened for new args")
    check(len(db._channels) == 1, "old channel torn down (only the new one remains)")

    await db.mutate(add, owner="me", text="three")
    await asyncio.sleep(0.5)
    check(texts(q.value) == ["yours"], "writes to the old args no longer reach this query")

    check(await q.set_args(owner="you") is False, "unchanged args do not resubscribe")

    await q.aclose()
    check(len(db._channels) == 0, "aclose ends the subscription (session cleanup)")
    await q.aclose()
    check(len(db._channels) == 0, "second aclose is a no-op")
    await db.mutate(add, owner="you", text="later")
    check(texts(q.value) == ["yours"], "no pushes after close")

asyncio.run(main())
print("\nLIVE SOCKET (GH77):", "ALL PASS" if not bad else f"{len(bad)} FAIL")
sys.exit(1 if bad else 0)
