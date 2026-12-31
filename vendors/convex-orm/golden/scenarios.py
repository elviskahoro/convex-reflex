"""Differential scenarios: each runs on the Mojo evaluator and on generated TS against real Convex."""
from programs import PROGRAMS

def C(name, **args): return {"program": name, "args": args}
def doc(table, ref=None, **fields):
    d = {"table": table, "fields": fields}
    if ref: d["ref"] = ref
    return d

SCENARIOS = [
    ("decrement + guard + snapshot", [doc("items", "$item", stock=5)],
     [C("decrement", id="$item", qty=2), C("decrement", id="$item", qty=10), C("snapshot_after_patch", id="$item")]),
    ("transfer + overdraft rollback", [doc("accts", "$a", bal=100), doc("accts", "$b", bal=0)],
     [C("transfer", **{"from": "$a", "to": "$b", "amt": 30}), C("transfer", **{"from": "$a", "to": "$b", "amt": 500})]),
    ("toggle optional field + insert rollback", [doc("tasks", "$t", text="x")],
     [C("toggle", id="$t"), C("toggle", id="$t"), C("insert_then_fail"), C("clear_done_field", id="$t")]),
    ("foreach rank + failing loop", [doc("tasks", owner=o) for o in ("me", "me", "other", "me")],
     [C("rank_all", owner="me"), C("rank_all_fail", owner="me")]),
    ("upsert / get_or_insert", [],
     [C("upsert_user", email="a@x", visits=1), C("upsert_user", email="a@x", visits=2),
      C("get_or_insert_user", email="a@x"), C("get_or_insert_user", email="b@x")]),
    ("has_more", [doc("tasks", owner="me") for _ in range(3)], [C("has_more", owner="me", take=2)]),
    ("residual filter", [doc("tasks", owner="me", done=False), doc("tasks", owner="me", done=True),
                        doc("tasks", owner="me", done=False), doc("tasks", owner="other", done=False)],
     [C("residual_filter", owner="me")]),
    ("absent field handling", [doc("tasks", "$t", text="orig", owner="me", done=True)], [C("absent_fields", id="$t")]),
    ("now() is stable", [], [C("same_now")]),
    ("aggregate: counts per group, rollback keeps counters exact", [],
     [C("add_note", owner="a", done=False, points=5), C("add_note", owner="a", done=True, points=7), C("add_note", owner="b", done=False, points=1.5),
      C("add_two_notes", owner="a"), C("add_two_notes", owner="boom"),
      C("open_count_n", owner="a"), C("open_count_n", owner="b"), C("open_count_n", owner="zzz")]),   # `open_count` (a read) is used by live tests: the evaluator cannot return row sets
    ("aggregate verify/recount/enumerate agree (GH73/GH76)", [],
     [C("add_note", owner="a", done=False, points=5), C("add_note", owner="a", done=True, points=7),
      C("add_note", owner="b", done=False, points=1.5), C("add_note", owner="b", done=False, points=2),
      C("verify_open"), C("recount_open"), C("all_open"), C("open_count_n", owner="a")]),
    ("aggregate verify reports drift after corruption (GH73)", [],
     [C("add_note", owner="a", done=False, points=5), C("add_note", owner="b", done=False, points=1),
      C("corrupt_agg", owner="a", n=99), C("verify_open"), C("delete_agg", owner="b"), C("verify_open")]),
    ("aggregate rebuild after corruption (GH74, single batch)", [],
     [C("add_note", owner="a", done=False, points=5), C("add_note", owner="b", done=False, points=1),
      C("corrupt_agg", owner="a", n=99), C("reset_agg", cursor=None), C("apply_agg", cursor=None), C("verify_open")]),
    ("aggregate shards: sums exact across shard rows (GH75/GH76)", [],
     [C("add_shnote", owner="a", done=False, points=5), C("add_shnote", owner="a", done=False, points=1),
      C("add_shnote", owner="a", done=True, points=9), C("add_shnote", owner="b", done=False, points=2),
      C("sharded_count_n", owner="a"), C("sharded_count_n", owner="b"), C("verify_sharded"), C("all_sharded")]),
] + [
    (f"range {l}{h}{d}", [doc("tasks", text="a")] + [doc("tasks", rank=r) for r in (0, 1, 2, 2, 3)],
     [C(f"range_{l}{h}{d}", lo=1, hi=3)])
    for l in (0, 1) for h in (0, 1) for d in (0, 1)
]
