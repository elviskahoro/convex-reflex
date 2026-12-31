import sys, json
sys.path.insert(0, sys.argv[1])           # core/ for convexcore.so
sys.path.insert(1, sys.argv[1] + "/../golden")
import convexcore
from programs import PROGRAMS, SCHEMA

def call(name, **args): return {"program": PROGRAMS[name], "args": args}
bad = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: bad.append(msg)

r = convexcore.run_case({"schema": SCHEMA, "docs": [{"table": "items", "ref": "$item", "fields": {"stock": 5}}],
    "calls": [call("decrement", id="$item", qty=2), call("decrement", id="$item", qty=10), call("snapshot_after_patch", id="$item")]})
check(r["calls"][0] == {"ok": 3.0}, "decrement 5 -> 3")
check(r["calls"][1].get("error") == "require:out_of_stock", "guard fails with typed error")
check(r["calls"][2] == {"ok": 3.0} and r["state"][0]["fields"]["stock"] == 1000.0, "snapshot semantics")

r = convexcore.run_case({"schema": SCHEMA, "docs": [
    {"table": "accts", "ref": "$a", "fields": {"bal": 100}}, {"table": "accts", "ref": "$b", "fields": {"bal": 0}}],
    "calls": [call("transfer", **{"from": "$a", "to": "$b", "amt": 30}), call("transfer", **{"from": "$a", "to": "$b", "amt": 500})]})
check(r["calls"][1].get("error") == "require:overdraft" and [d["fields"]["bal"] for d in r["state"]] == [70.0, 30.0], "transfer + overdraft rollback")

r = convexcore.run_case({"schema": SCHEMA, "docs": [{"table": "tasks", "ref": "$t", "fields": {"text": "x"}}],
    "calls": [call("toggle", id="$t"), call("toggle", id="$t"), call("insert_then_fail")]})
check(r["calls"][0] == {"ok": True} and r["calls"][1] == {"ok": False}, "toggle absent->true->false")
check(r["calls"][2].get("error") == "require:boom" and len(r["state"]) == 1, "insert rolled back")

docs = [{"table": "tasks", "fields": {"owner": o}} for o in ("me", "me", "other", "me")]
r = convexcore.run_case({"schema": SCHEMA, "docs": docs, "calls": [call("rank_all", owner="me"), call("rank_all_fail", owner="me")]})
ranks = [d["fields"].get("rank") for d in r["state"]]
check(ranks == [0.0, 1.0, None, 2.0] and r["calls"][1].get("error") == "require:too_many", "foreach ranks, failing loop rolls back")

r = convexcore.run_case({"schema": SCHEMA, "docs": [], "calls": [call("upsert_user", email="a@x", visits=1), call("upsert_user", email="a@x", visits=2), call("get_or_insert_user", email="a@x"), call("get_or_insert_user", email="b@x")]})
check([(d["fields"]["email"], d["fields"]["visits"]) for d in r["state"]] == [("a@x", 2.0), ("b@x", 0.0)], "upsert / get_or_insert")
r = convexcore.run_case({"schema": SCHEMA, "docs": [{"table": "tasks", "fields": {"owner": "me"}} for _ in range(3)], "calls": [call("has_more", owner="me", take=2)]})
check(r["calls"][0] == {"ok": True}, "has_more")
# GH73-76 aggregates e2e on the Mojo evaluator (expanded hand-IR programs)
_x = convexcore.expand(PROGRAMS, SCHEMA)
def callx(name, **args): return {"program": _x["programs"][name], "args": args}
def runx(calls, docs=[]):
    return convexcore.run_case({"schema": _x["schema"], "docs": docs, "calls": calls})
notes = [callx("add_note", owner="a", done=False, points=5), callx("add_note", owner="a", done=True, points=7),
         callx("add_note", owner="b", done=False, points=1), callx("add_note", owner="b", done=False, points=2),
         callx("add_note", owner="a", done=False, points=1)]
r = runx(notes + [callx("verify_open"), callx("recount_open"), callx("all_open")])
check(r["calls"][-3] == {"ok": {"rows": [], "hasMore": False}}, "GH73 verify clean after writes")
check(r["calls"][-2] == {"ok": {"rows": [{"key": "a", "value": 2.0}, {"key": "b", "value": 2.0}], "hasMore": False}}, "GH73 recount fold")
check(r["calls"][-1] == {"ok": {"rows": [{"key": "a", "value": 2.0}, {"key": "b", "value": 2.0}], "hasMore": False}}, "GH76 .all().limit enumerate")
r = runx(notes + [callx("corrupt_agg", owner="a", n=99), callx("verify_open"), callx("delete_agg", owner="b"), callx("verify_open")])
check(r["calls"][-3] == {"ok": {"rows": [{"key": "a", "maintained": 99.0, "recount": 2.0}], "hasMore": False}}, "GH73 verify reports corrupted counter")
check(r["calls"][-1] == {"ok": {"rows": [{"key": "a", "maintained": 99.0, "recount": 2.0}, {"key": "b", "maintained": 0.0, "recount": 2.0}], "hasMore": False}}, "GH73 verify reports deleted counter")
# GH74 multi-batch rebuild (take=2 in reset_agg/apply_agg): fixed cursors = creation-counter
# values of the batch-boundary docs (notes are created interleaved with agg rows; see state dump in git history).
r = runx(notes + [callx("corrupt_agg", owner="a", n=99), callx("delete_agg", owner="b"),
                  callx("reset_agg", cursor=None), callx("reset_agg", cursor=2.0),
                  callx("apply_agg", cursor=None), callx("apply_agg", cursor=5.0), callx("apply_agg", cursor=10.0),
                  callx("verify_open"), callx("open_count_n", owner="a"), callx("open_count_n", owner="b")])
check(r["calls"][-3] == {"ok": {"rows": [], "hasMore": False}}, "GH74 multi-batch rebuild restores maintained == recount")
check(r["calls"][-2] == {"ok": 2.0} and r["calls"][-1] == {"ok": 2.0}, "GH74 rebuilt counters exact per group")
r = runx([callx("add_shnote", owner="a", done=False, points=5), callx("add_shnote", owner="a", done=False, points=1),
          callx("add_shnote", owner="a", done=True, points=9), callx("add_shnote", owner="b", done=False, points=2),
          callx("sharded_count_n", owner="a"), callx("verify_sharded"), callx("all_sharded")])
check(r["calls"][-3] == {"ok": 2.0}, "GH75 sharded .get sums shards")
check(r["calls"][-2] == {"ok": {"rows": [], "hasMore": False}}, "GH75 verify accounts for shards")
check(r["calls"][-1] == {"ok": {"rows": [{"key": "a", "value": 2.0}, {"key": "b", "value": 1.0}], "hasMore": False}}, "GH75/GH76 sharded enumeration sums shards")

# static bounds (core/bounds.mojo): hand-computed from the cost model in its docstring
bounds = convexcore.analyze(PROGRAMS)
def expect_bounds(name, reads, writes):
    got = (int(bounds[name]["reads"]), int(bounds[name]["writes"]))
    ok = got == (reads, writes)
    print(("PASS " if ok else "FAIL ") + f"bounds {name} {got}")
    if not ok: bad.append(f"bounds {name}: expected {(reads, writes)}")
expect_bounds("decrement", 1, 1)               # get + patch
expect_bounds("transfer", 2, 2)                # two gets, two patches
expect_bounds("rank_all", 4, 3)                # take 3 -> 4 reads, patch x3
expect_bounds("rank_all_fail", 11, 10)         # take 10
expect_bounds("my_tasks", 51, 0)               # read-only, take 50 + 1
expect_bounds("upsert_user", 2, 1)
try:
    convexcore.analyze({"bad": {"args": [], "body": [{"foreach": {"in": "nope", "as": "r", "body": []}}]}})
    print("FAIL bounds: foreach over unknown rows accepted"); bad.append("bounds unbounded")
except Exception:
    print("PASS bounds: foreach over unknown rows rejected")

print("\nBRIDGE:", "ALL PASS" if not bad else f"{len(bad)} FAIL")
sys.exit(1 if bad else 0)
