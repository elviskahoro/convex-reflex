import json
from typing import Optional
from convex_orm import Index
from convex_orm.model import Table, Id, Require, require, mutation, query, _, Aggregate, count, sum_, schema_ir, TraceError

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
print("MODEL: ALL PASS")
