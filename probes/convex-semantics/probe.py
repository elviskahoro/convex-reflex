import json, os, sys
from convex import ConvexClient, ConvexInt64

url = os.environ["CONVEX_URL"]
c = ConvexClient(url)
def show(title, val): print(f"\n## {title}\n{json.dumps(val, default=repr)}")
def attempt(title, f):
    try: show(title, f())
    except Exception as e: show(title, "ERROR: " + str(e)[:300])

# 1. Python client serialisation: missing key vs None vs int
c.mutation("probe:insertOpt", {"doc": {"k": "all_absent", "n": None}})                    # a,t absent
c.mutation("probe:insertOpt", {"doc": {"k": "t_null", "n": None, "t": None}})             # t null
c.mutation("probe:insertOpt", {"doc": {"k": "vals", "n": 5, "a": 1, "t": 2}})             # python int
c.mutation("probe:insertOpt", {"doc": {"k": "a_zero", "n": None, "a": 0}})
for idx in ("by_a", "by_t", "by_n"):
    show(f"listOpt {idx} (key order = index order; absent keys are missing)", c.query("probe:listOpt", {"index": idx}))
show("python int 1 round-trips as", [type(r["a"]).__name__ for r in c.query("probe:listOpt", {"index": "by_a"}) if "a" in r])

# 2. eq(undefined) / eq(null)
for f in ("a", "t"):
    show(f"eq({f}, undefined)", c.query("probe:eqUndef", {"field": f}))
    show(f"eq({f}, null)", c.query("probe:eqNull", {"field": f}))

# 3. patch semantics
attempt("patch t=undefined on t_null", lambda: c.mutation("probe:patchField", {"k": "t_null", "field": "t", "mode": "undefined"}))
attempt("patch a=null on schema with a:number (expect schema error)", lambda: c.mutation("probe:patchField", {"k": "vals", "field": "a", "mode": "null"}))
attempt("patch t=null on vals", lambda: c.mutation("probe:patchField", {"k": "vals", "field": "t", "mode": "null"}))

# 4. value ordering, number types, arrays
c.mutation("probe:seedVals", {})
show("cross-type index order (lowest first)", c.query("probe:orderVals", {}))
show("eq on 7 (float) vs 7n (int64) vs 1.5", c.query("probe:numEq", {}))
show("undefined inside arrays/objects", c.mutation("probe:arrUndef", {}))
show("read-your-own-writes", c.mutation("probe:ownWrites", {}))

# 5. Python None / ConvexInt64 as args and result types
attempt("None as top-level optional arg value", lambda: c.mutation("probe:insertOpt", {"doc": {"k": "pynone_a", "n": None, "a": None}}))
attempt("ConvexInt64 into v.number field", lambda: c.mutation("probe:insertOpt", {"doc": {"k": "i64", "n": None, "a": ConvexInt64(3)}}))

# 6. limits
attempt("write 9000 docs in one mutation", lambda: c.mutation("probe:insertBig", {"from": 0, "count": 9000}))
attempt("write 4000 docs", lambda: c.mutation("probe:insertBig", {"from": 100000, "count": 4000}))
for i in range(4):
    try: c.mutation("probe:insertBig", {"from": 200000 + i * 4000, "count": 4000})
    except Exception as e: print("seed batch failed:", str(e)[:200]); break
attempt("collect all of big (reads limit)", lambda: c.query("probe:readBig", {}))
