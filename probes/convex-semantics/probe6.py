# Control experiment: does Convex push identical values when an unrelated or out-of-range write happens?
import os, asyncio
from convex import ConvexClient
c = ConvexClient(os.environ["CONVEX_URL"])
c.mutation("diff:reset", {})

async def pushes_after(fn_name, args, write_table, write_doc, label):
    sub = c.subscribe(fn_name, args); it = sub.__aiter__()
    await asyncio.wait_for(it.__anext__(), 10)
    await asyncio.to_thread(c.mutation, "diff:mk", {"table": write_table, "doc": write_doc})
    try:
        v = await asyncio.wait_for(it.__anext__(), 2.5)
        print(f"PUSHED   {label}: {v}")
    except asyncio.TimeoutError:
        print(f"NO PUSH  {label}")

async def main():
    await pushes_after("diff:myTasksNative", {"owner": "me"}, "tasks", {"owner": "other", "text": "x"}, "native query, out-of-range write (same table, other owner)")
    await pushes_after("diff:myTasksNative", {"owner": "me"}, "tasks", {"owner": "me", "text": "in range"}, "native query, in-range write")
    await pushes_after("diff:countItems", {}, "tasks", {"owner": "z"}, "native query on items, write to tasks (unrelated table)")
asyncio.run(main())
