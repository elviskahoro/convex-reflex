# Probe: per-transaction write/read ceilings on the local backend.
import os, time
from convex import ConvexClient
c = ConvexClient(os.environ["CONVEX_URL"])

def drain():
    while True:
        k = c.mutation("probe:deleteBig", {"n": 4000})
        if k == 0: return

def attempt(label, f):
    t = time.time()
    try:
        r = f(); print(f"{label}: ok ({time.time()-t:.1f}s) {r if r is not None else ''}")
        return True
    except Exception as e:
        print(f"{label}: REJECTED ({time.time()-t:.1f}s) {str(e).replace(chr(10), ' ')[:200]}")
        return False

drain()
print("== writes in one mutation (documents inserted)")
base = 0
for n in (8192, 8193, 16000, 16385, 32000, 64000):
    ok = attempt(f"insert {n}", lambda n=n: c.mutation("probe:insertBig", {"from": base, "count": n}))
    base += n
    drain()
    if not ok and n >= 16385: break
print("== reads in one query (documents scanned)")
for chunk in range(0, 40000, 4000):
    c.mutation("probe:insertBig", {"from": chunk, "count": 4000})
for n in (8192, 16384, 16385, 32000, 32001, 36000, 40000):
    attempt(f"read {n}", lambda n=n: c.query("probe:readBigN", {"n": n}))
drain()
