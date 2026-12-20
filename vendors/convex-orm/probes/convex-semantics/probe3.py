# Differential scenarios: the same programs as core/test_eval.mojo, run on real Convex.
import os, sys
from convex import ConvexClient
c = ConvexClient(os.environ["CONVEX_URL"])
bad = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: bad.append(msg)
def throws(f):
    try: f(); return None
    except Exception as e: return str(e)

c.mutation("diff:reset", {})
item = c.mutation("diff:mk", {"table": "items", "doc": {"stock": 5}})
check(c.mutation("diff:decrement", {"id": item, "qty": 2}) == 3, "decrement 5 -> 3")
err = throws(lambda: c.mutation("diff:decrement", {"id": item, "qty": 10}))
check(err is not None and "require:out_of_stock" in err, "guard fails with typed error")
check(c.query("diff:dump", {})["items"] == [3], "failed program changed nothing")

a = c.mutation("diff:mk", {"table": "accts", "doc": {"bal": 100}})
b = c.mutation("diff:mk", {"table": "accts", "doc": {"bal": 0}})
c.mutation("diff:transfer", {"from": a, "to": b, "amt": 30})
check(c.query("diff:dump", {})["accts"] == [70, 30], "transfer ok")
err = throws(lambda: c.mutation("diff:transfer", {"from": a, "to": b, "amt": 500}))
check(err is not None and "require:overdraft" in err, "overdraft detected after both patches")
check(c.query("diff:dump", {})["accts"] == [70, 30], "overdraft rolled back both patches")

task = c.mutation("diff:mk", {"table": "tasks", "doc": {"text": "x"}})
check(c.mutation("diff:toggle", {"id": task}) is True, "toggle absent -> true")
check(c.mutation("diff:toggle", {"id": task}) is False, "toggle true -> false")
check(c.query("diff:dump", {})["notDone"] == 1, "index follows patches")
before = len(c.query("diff:dump", {})["tasks"])
err = throws(lambda: c.mutation("diff:insertThenFail", {}))
check(err is not None and "require:boom" in err and len(c.query("diff:dump", {})["tasks"]) == before, "insert rolled back after failure")

for owner in ("me", "me", "other", "me"):
    c.mutation("diff:mk", {"table": "tasks", "doc": {"owner": owner}})
c.mutation("diff:rankAll", {"owner": "me"})
ranks = [t["rank"] for t in c.query("diff:dump", {})["tasks"] if t.get("owner") == "me"]
check(ranks == [0, 1, 2], "foreach assigns loop index in index order")
check(all(t.get("rank") is None for t in c.query("diff:dump", {})["tasks"] if t.get("owner") == "other"), "other owner untouched")
err = throws(lambda: c.mutation("diff:rankAll", {"owner": "me", "failAt": 2}))
ranks = [t["rank"] for t in c.query("diff:dump", {})["tasks"] if t.get("owner") == "me"]
check(err is not None and ranks == [0, 1, 2], "failing loop rolls back earlier iterations")

check(c.mutation("diff:snapshotAfterPatch", {"id": item}) == 3 and c.query("diff:dump", {})["items"] == [1000], "get returns a snapshot; write visible only after")
print("\nDIFFERENTIAL:", "ALL MATCH" if not bad else f"{len(bad)} MISMATCH: {bad}")
sys.exit(1 if bad else 0)
