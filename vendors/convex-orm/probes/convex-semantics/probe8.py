# Contention benchmark: N concurrent increments of ONE document through three execution paths.
# Correctness: the final value must equal N (no lost updates = serializable OCC). Performance: wall time and latency.
import os, sys, time, asyncio, statistics
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(1, os.path.join(HERE, "../../golden"))
from convex import ConvexClient
from programs import PROGRAMS, SCHEMA

N, CONC = int(os.environ.get("BENCH_N", 300)), int(os.environ.get("BENCH_CONC", 16))
url = os.environ["CONVEX_URL"]
clients = [ConvexClient(url) for _ in range(CONC)]
setup = ClientSetup = ConvexClient(url)

def one(client, mode, doc_id):
    t = time.perf_counter()
    if mode == "native": client.mutation("diff:bumpNative", {"id": doc_id})
    elif mode == "generated": client.mutation("generated:bump", {"id": doc_id})

    return time.perf_counter() - t

async def bench(mode):
    setup.mutation("diff:reset", {})
    doc_id = setup.mutation("diff:mk", {"table": "items", "doc": {"stock": 0}})
    sem = asyncio.Semaphore(CONC); free = list(clients); lats = []
    async def task():
        async with sem:
            c = free.pop()
            try: lats.append(await asyncio.to_thread(one, c, mode, doc_id))
            finally: free.append(c)
    t0 = time.perf_counter()
    await asyncio.gather(*[task() for _ in range(N)])
    wall = time.perf_counter() - t0
    final = setup.query("diff:dump", {})["items"][0]
    lats.sort()
    print(f"{mode:10s} n={N} conc={CONC}  final={final:.0f} ({'OK' if final == N else 'LOST UPDATES'})  wall={wall:.2f}s  {N / wall:.0f} ops/s  p50={lats[len(lats)//2]*1000:.0f}ms  p99={lats[int(len(lats)*.99)]*1000:.0f}ms")
    return final == N

async def main():
    ok = True
    for mode in ("native", "generated", "native"):   # native twice: first run warms up
        ok &= await bench(mode)
    sys.exit(0 if ok else 1)
asyncio.run(main())
