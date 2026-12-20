# End-to-end reactivity from IR: a generated read-only program (a Convex query) used as a live subscription.
import os, sys, asyncio
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../python")); sys.path.insert(1, os.path.join(HERE, "../../golden"))
from convex import ConvexClient

c = ConvexClient(os.environ["CONVEX_URL"])
c.mutation("diff:reset", {})
bad = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: bad.append(msg)

def add(owner, text): c.mutation("generated:add_task_for", {"owner": owner, "text": text})

async def main():
    sub = c.subscribe("generated:my_tasks", {"owner": "me"})
    it = sub.__aiter__()
    first = await asyncio.wait_for(it.__anext__(), 10)
    check(first["rows"] == [] and first["hasMore"] is False, "initial result is empty")
    await asyncio.to_thread(add, "me", "one")
    second = await asyncio.wait_for(it.__anext__(), 10)
    check([r["text"] for r in second["rows"]] == ["one"], "write inside the read range pushes an update")
    await asyncio.to_thread(add, "other", "not mine")
    # NB: probe6 shows the Python client yields an identical value after ANY write, even to an unrelated table,
    # so "no push" cannot be asserted; what must hold is that an out-of-range write never changes the value.
    try:
        extra = await asyncio.wait_for(it.__anext__(), 2.5)
        check(extra == second, "out-of-range write: any push is an unchanged duplicate (client must dedupe)")
    except asyncio.TimeoutError:
        check(True, "out-of-range write: no push")
    await asyncio.to_thread(add, "me", "two")
    third = await asyncio.wait_for(it.__anext__(), 10)
    while third == second:   # skip duplicates
        third = await asyncio.wait_for(it.__anext__(), 10)
    check([r["text"] for r in third["rows"]] == ["one", "two"], "next in-range write pushes the new snapshot")
    err = None
    try: c.mutation("generated:my_tasks", {"owner": "x"})   # a read-only program is a query, not a mutation
    except Exception as e: err = str(e)
    check(err is not None, "a read-only program is not callable as a mutation")
asyncio.run(main())
print("\nLIVE:", "ALL PASS" if not bad else f"{len(bad)} FAIL")
sys.exit(1 if bad else 0)
