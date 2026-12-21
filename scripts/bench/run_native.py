"""Same measurements as run.mjs through the Mojo engine (native/convex_native.py)."""
import asyncio, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "native"))
from convex_native import NativeClient

URL, N = os.environ["CONVEX_URL"], int(os.environ.get("N", 200))
ADD, TOGGLE, REMOVE, LIST = (os.environ.get("FN_ADD", "bench:add"), os.environ.get("FN_TOGGLE", "bench:toggle"),
                             os.environ.get("FN_REMOVE", ""), os.environ.get("FN_LIST", "bench:list"))


def pct(a, p):
    return "%.1f" % sorted(a)[int((len(a) - 1) * p)]


async def main():
    key = os.environ.get("ADMIN_KEY")
    c = await NativeClient.connect(URL, admin_key=key, act_as={"subject": "bench", "issuer": "https://bench", "tokenIdentifier": "https://bench|bench"} if key else None)
    updates: asyncio.Queue = asyncio.Queue()

    async def pump():
        async for v in c.watch(LIST):
            updates.put_nowait(v)

    task = asyncio.create_task(pump())
    await updates.get()
    ids, mut, sub = [], [], []
    for _ in range(10):
        ids.append(await c.mutation(ADD, {"text": "warm"}))
    for i in range(N):
        t0 = time.perf_counter()
        i_d = await c.mutation(ADD, {"text": f"x{i}"})
        mut.append((time.perf_counter() - t0) * 1000)
        ids.append(i_d)
        while not updates.empty():
            updates.get_nowait()
        t1 = time.perf_counter()
        await c.mutation(TOGGLE, {"id": i_d})
        await updates.get()
        sub.append((time.perf_counter() - t1) * 1000)
    for name, a in (("mutation round trip", mut), ("mutation + sub update", sub)):
        print(f"{'mojo ' + name:<30} p50={pct(a, .5)}ms p95={pct(a, .95)}ms n={len(a)}")
    if REMOVE:
        for i_d in ids:
            await c.mutation(REMOVE, {"id": i_d})
    task.cancel()
    c.close()


asyncio.run(main())
