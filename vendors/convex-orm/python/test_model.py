import json
from typing import Optional
from convex_orm import Index
from convex_orm.model import Table, Id, Require, require, mutation, query, _, Aggregate, count, sum_, schema_ir, TraceError, Query, RowRef, BoundRows

class Task(Table):
    text: str
    owner: Optional[str] = None
    done: Optional[bool] = None
    points: Optional[float] = None
    by_owner = Index("owner")
    by_owner_done = Index("owner", "done")
    open_per_owner = Aggregate(count, group_by="owner", where=_.done == False)

class OutOfStock(Require): pass
assert OutOfStock.code == "out_of_stock"

@mutation
def toggle(id: Id[Task]):
    t = Task.get(id)
    require(t.text != "", OutOfStock)
    t.update(done=~_.done.coalesce(False))

@mutation
def close_all(owner: str):
    Task.where(owner=owner).limit(500).update(done=True)

@query
def mine(owner: str):
    rows = Task.where(owner=owner).limit(50)
    return rows.has_more

@mutation
def purge(owner: str):
    Task.where(owner=owner).limit(100).delete()

assert toggle.ir["arg_types"]["id"] == {"type": "id", "table": "tasks"}
assert mine.plan[0]["index"] == "by_owner" and mine.plan[0]["max_reads"] == 51
try:
    @query
    def bad(x: str):
        Task.where(text=x).limit(5)
except TraceError as e:
    assert "Index('text')" in str(e), e
else: raise SystemExit("expected error")
t = Task.model_validate({"_id": "x", "_creationTime": 1.0, "text": "a"})
assert t.id == "x" and "owner" not in t.model_fields_set
s = schema_ir(Task)["tables"]["tasks"]
assert s["aggregates"]["open_per_owner"]["kind"] == "count"
json.dumps([toggle.ir, close_all.ir, mine.ir, purge.ir, s])
@query
def open_count(owner: str):
    return Task.open_per_owner.get(owner)
assert any(st.get("read", {}).get("table") == "agg_open_per_owner" for st in open_count.ir["body"])
print(json.dumps(close_all.ir)[:300])
from convex_orm.model import schema_ts
ts = schema_ts(Task)
assert 'agg_open_per_owner: defineTable({\n    key: v.string(),' in ts and '.index("by_owner", ["owner"])' in ts, ts
assert toggle.ir["internal"] is True
from convex_orm.errors import translate
assert type(translate(Exception("Server Error ... Uncaught Error: require:out_of_stock at ..."))) is OutOfStock
assert type(translate(Exception("require:other"))) is Require and translate(Exception("x")).args == ("x",)

# GH79: residual eq fields filter post-index; limit bounds scanned rows, bound stays limit+1
@query
def mine_open(owner: str):
    return Task.where(owner=owner, text="hi").limit(10)
p = mine_open.plan[0]
assert p["index"] == "by_owner" and p["eq"] == ["owner"] and p["filter_fields"] == ["text"] and p["has_filter"] is True and p["max_reads"] == 11, p
rd = next(s["read"] for s in mine_open.ir["body"] if "read" in s)
assert rd["filter"] == {"op": "and", "args": [{"field": {"of": "$row", "name": "text"}}, {"lit": "hi"}]} or rd["filter"]["args"][0]["field"]["name"] == "text", rd
assert "filter" not in next(s["read"] for s in mine.ir["body"] if "read" in s) and mine.plan[0]["has_filter"] is False

# GH79: exact cover still wins outright (no filter)
@query
def mine_done(owner: str, done: bool):
    return Task.where(owner=owner, done=done).limit(10)
assert mine_done.plan[0]["index"] == "by_owner_done" and mine_done.plan[0]["filter_fields"] == [] and mine_done.plan[0]["has_filter"] is False

# GH79+GH80: .filter(_) on candidate row; explicit binding for cross-row
@query
def big(owner: str, min_pts: float):
    return Task.where(owner=owner).filter(_.points > min_pts).limit(10)
assert big.plan[0]["has_filter"] is True and big.plan[0]["filter_fields"] == []
@mutation
def same_owner(id: Id[Task], owner: str):
    t = Task.get(id)
    Task.where(owner=owner).filter(_.owner == t.owner).limit(5).update(done=True)
f = json.dumps(same_owner.ir)
assert '"of": "$row"' in f and 't.owner' not in f  # _ stays candidate; t.owner lowered to its bound var slot below
assert any(st.get("read", {}).get("filter") for st in same_owner.ir["body"])

# GH80: _ in insert/where values is a trace error; verbs frozen
for bad_fn in (lambda: Task.insert(text=_.text),):
    try:
        @mutation
        def bad_insert():
            bad_fn()
    except TraceError as e:
        assert "no row to bind" in str(e), e
    else: raise SystemExit("expected _ in insert error")
try:
    @query
    def bad_where():
        Task.where(owner=_.owner).limit(5)
except TraceError as e:
    assert "no row to bind" in str(e), e
else: raise SystemExit("expected _ in where error")
for verb in ("get", "insert", "where"):
    assert callable(getattr(Task, verb))
assert callable(Query.filter) and callable(Query.order_by) and callable(Query.limit)
assert callable(RowRef.update) and callable(RowRef.delete) and callable(BoundRows.update) and callable(BoundRows.delete)
# --- GH73-76: verify / rebuild / shards / enumerate (traced shape; Mojo+Convex tested in golden) ---
class ShardedTask(Table):
    owner: Optional[str] = None
    done: Optional[bool] = None
    by_owner = Index("owner")
    open_sharded = Aggregate(count, group_by="owner", where=_.done == False, shards=4)

assert schema_ir(ShardedTask)["tables"]["shardedtasks"]["aggregates"]["open_sharded"]["shards"] == 4
ts2 = schema_ts(ShardedTask)
assert "shard: v.optional(v.number())" in ts2 and '.index("by_key", ["key", "shard"])' in ts2, ts2
try:
    Aggregate(count, group_by="owner", shards=0)
except TraceError:
    pass
else:
    raise SystemExit("expected shards validation")

@mutation
def add_sharded(owner: str):
    ShardedTask.insert(owner=owner, done=False)

@query
def sharded_count(owner: str):
    return ShardedTask.open_sharded.get(owner)
assert any("fold" in st for st in sharded_count.ir["body"]), sharded_count.ir

@query
def drift(cursor: Optional[float]):
    return Task.open_per_owner.verify(500, cursor)

@mutation
def reset_agg(cursor: Optional[float]):
    return Task.open_per_owner.rebuild_reset(500, cursor)

@mutation
def apply_agg(cursor: Optional[float]):
    return Task.open_per_owner.rebuild_apply(500, cursor)

@query
def all_open():
    return Task.open_per_owner.all().limit(50)

assert any("fold" in st for st in drift.ir["body"])
foreach_body = next(st["foreach"]["body"] for st in drift.ir["body"] if "foreach" in st)
assert any("when" in st for st in foreach_body)
assert any(any("append" in b for b in st.get("when", {}).get("body", [])) for st in foreach_body)
json.dumps([add_sharded.ir, sharded_count.ir, drift.ir, reset_agg.ir, apply_agg.ir, all_open.ir])
print("MODEL: ALL PASS")
