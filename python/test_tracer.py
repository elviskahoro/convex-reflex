"""The traced Python versions of the golden programs must equal the hand-written IR dicts exactly.
Those dicts are differentially verified against real Convex, so equality transfers the guarantee."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(1, os.path.join(HERE, "../golden"))
from typing import Optional
from convex_orm import *
from programs import PROGRAMS

class Item(Table):
    __table__ = "items"
    stock: float

class Acct(Table):
    __table__ = "accts"
    bal: float

class Task(Table):
    __table__ = "tasks"
    text: Optional[str]; done: Optional[bool]; owner: Optional[str]; rank: Optional[float]; flag: Optional[bool]
    by_done = Index("done"); by_owner = Index("owner"); by_rank = Index("rank")

class User(Table):
    __table__ = "users"
    email: str; visits: Optional[float]
    by_email = Index("email")

@mutation
def decrement(m, id, qty):
    i = m.get(Item, id, name="i")
    m.require(i.stock >= qty, "out_of_stock")
    n = m.let(i.stock - qty, name="n")
    m.patch(i, stock=n)
    return n

@mutation
def transfer(m, from_, to, amt):
    a = m.get(Acct, from_, name="a"); b = m.get(Acct, to, name="b")
    na = m.let(a.bal - amt, name="na")
    m.patch(a, bal=na); m.patch(b, bal=b.bal + amt)
    m.require(na >= 0, "overdraft")

@mutation
def toggle(m, id):
    t = m.get(Task, id, name="t")
    flipped = m.let(~t.done.coalesce(False), name="flipped")
    m.patch(t, done=flipped)
    return flipped

@mutation
def clear_done_field(m, id):
    t = m.get(Task, id, name="t")
    m.patch(t, done=None)

@mutation
def insert_then_fail(m):
    m.insert(Task, name="g", text="ghost")
    m.require(False, "boom")

@mutation
def rank_all(m, owner):
    rows = m.read(Task, name="rows").index("by_owner").eq(owner).take(3)
    with m.foreach(rows, "r", "i") as (r, i):
        m.patch(r, rank=i)

@mutation
def rank_all_fail(m, owner):
    rows = m.read(Task, name="rows").index("by_owner").eq(owner).take(10)
    with m.foreach(rows, "r", "i") as (r, i):
        m.patch(r, rank=99)
        m.require(i < 2, "too_many")

@mutation
def upsert_user(m, email, visits):
    m.upsert(User, index="by_email", eq=[email], name="u", email=email, visits=visits)

@mutation
def get_or_insert_user(m, email):
    m.get_or_insert(User, index="by_email", eq=[email], name="u", email=email, visits=0)

@mutation
def snapshot_after_patch(m, id):
    i = m.get(Item, id, name="i")
    m.patch(i, stock=1000)
    return i.stock

@mutation
def has_more(m, owner, take):
    rows = m.read(Task, name="rows").index("by_owner").eq(owner).take(2)
    return rows.has_more

# the golden transfer program uses arg names "from"/"to"; Python keywords need a rename, so compare after mapping
def golden(name): return PROGRAMS[name]
bad = 0
for prog in [decrement, transfer, toggle, clear_done_field, insert_then_fail, rank_all, rank_all_fail, upsert_user, get_or_insert_user, snapshot_after_patch, has_more]:
    got = prog.ir
    want = golden(prog.name)
    if prog.name == "transfer":
        import json
        got = json.loads(json.dumps(got).replace('"from_"', '"from"'))
    ok = got == want
    print(("PASS " if ok else "FAIL ") + prog.name)
    if not ok:
        bad += 1; print("  got :", got); print("  want:", want)

# range programs: all 8 combinations
def make_range(_l, _h, _d):
    @mutation
    def rng(m, lo, hi):
        rows = m.read(Task, name="rows").index("by_rank").lo(lo, _l).hi(hi, _h).desc(_d).take(3)
        with m.foreach(rows, "r") as (r, _i):
            m.patch(r, flag=True)
    return rng
for l in (0, 1):
    for h in (0, 1):
        for d in (0, 1):
            rng = make_range(bool(l), bool(h), bool(d))
            ok = rng.ir["body"] == PROGRAMS[f"range_{l}{h}{d}"]["body"]
            print(("PASS " if ok else "FAIL ") + f"range_{l}{h}{d}")
            if not ok: bad += 1; print(rng.ir["body"]); print(PROGRAMS[f"range_{l}{h}{d}"]["body"])

# truthiness guard + schema generation
try:
    if Expr({"arg": "x"}): pass
    print("FAIL truthiness guard"); bad += 1
except TraceError: print("PASS truthiness guard")
ts = schema_ts(Task, User)
assert 'owner: v.optional(v.string())' in ts and 'email: v.string()' in ts and '.index("by_owner", ["owner"])' in ts, ts
print("PASS schema_ts")
# argument types: annotations become IR arg_types (and v.* validators in the generated TS); unannotated stay absent
@mutation
def typed(m, a: str, b: float, c: Optional[bool], d: int | None, e):
    m.require(a != "", "x")

assert typed.ir["arg_types"] == {
    "a": {"type": "string"}, "b": {"type": "number"},
    "c": {"type": "boolean", "optional": True}, "d": {"type": "number", "optional": True},
}, typed.ir["arg_types"]
try:
    @mutation
    def bad_type(m, a: list): pass
    raise SystemExit("expected TraceError")
except TraceError:
    pass
print("PASS argument types")

for bad_name in ("héllo", "_x", "$y", "a\nb"):
    class _Bad(Table):
        __table__ = "bad"
        x: float
    _Bad.__fields__ = [bad_name]; _Bad.__indexes__ = {}
    _Bad.__annotations__ = {bad_name: float}
    try:
        schema_ir(_Bad); schema_ts(_Bad); print("FAIL field name", repr(bad_name)); bad += 1
    except TraceError: pass
print("PASS invalid field names rejected")

print("\nTRACER:", "ALL PASS" if not bad else f"{bad} FAIL")
sys.exit(1 if bad else 0)
