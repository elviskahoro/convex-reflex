# Database/broker behaviour on a real deployment: shared subscription, dedupe, refcounted teardown.
import os, sys, asyncio
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../python")); sys.path.insert(1, os.path.join(HERE, "../../golden"))
from convex_orm import Program
from convex_orm.runtime import Database
from programs import PROGRAMS

mine = Program("my_tasks", PROGRAMS["my_tasks"])
add = Program("add_task_for", PROGRAMS["add_task_for"])
db = Database(os.environ["CONVEX_URL"])
bad = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: bad.append(msg)

async def collect(n_events: int, out: list, ready: asyncio.Event):
    async for r in db.watch(mine, owner="me"):
        out.append([x["text"] for x in r["rows"]])
        if len(out) == 1: ready.set()
        if len(out) >= n_events: return

async def main():
    await asyncio.to_thread(db._rpc.mutation, "diff:reset", {})
    a, b = [], []; ra, rb = asyncio.Event(), asyncio.Event()
    ta = asyncio.create_task(collect(3, a, ra)); tb = asyncio.create_task(collect(3, b, rb))
    await asyncio.wait_for(ra.wait(), 10); await asyncio.wait_for(rb.wait(), 10)
    check(db.subscribe_calls == 1, "two watchers of the same program+args share one Convex subscription")
    await db.mutate(add, owner="me", text="one")
    await db.mutate(add, owner="other", text="ignored")   # triggers a duplicate push; must be deduped
    await db.mutate(add, owner="me", text="two")
    await asyncio.wait_for(asyncio.gather(ta, tb), 15)
    check(a == b == [[], ["one"], ["one", "two"]], f"both watchers saw exactly the distinct snapshots: {a}")
    ch_count = len(db._channels)
    check(ch_count == 0, "last watcher leaving tears the subscription down")
    r = await db.query(mine, owner="me")
    check([x["text"] for x in r["rows"]] == ["one", "two"], "one-shot query agrees")
asyncio.run(main())
print("\nRUNTIME:", "ALL PASS" if not bad else f"{len(bad)} FAIL")
sys.exit(1 if bad else 0)
