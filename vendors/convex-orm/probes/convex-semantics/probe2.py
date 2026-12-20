import json, math
from convex import ConvexClient
import os
c = ConvexClient(os.environ["CONVEX_URL"])
def show(t, v): print(f"\n## {t}\n{json.dumps(v, default=repr)}")
def attempt(t, f):
    try: show(t, f())
    except Exception as e: show(t, "ERROR: " + str(e)[:300])

# floats
fl = {"nan": float("nan"), "+inf": float("inf"), "-inf": float("-inf"), "-0.0": -0.0, "+0.0": 0.0, "1.5": 1.5, "-1.5": -1.5, "5e-324": 5e-324, "-5e-324": -5e-324, "1e308": 1e308}
attempt("seed floats", lambda: c.mutation("probe:seed3", {"table": "fl", "items": [{"k": k, "v": v} for k, v in fl.items()]}))
show("float index order", c.query("probe:order3", {"table": "fl"}))
show("eq(0.0)", c.query("probe:eq3", {"table": "fl", "val": 0.0}))
show("eq(-0.0)", c.query("probe:eq3", {"table": "fl", "val": -0.0}))
attempt("eq(NaN)", lambda: c.query("probe:eq3", {"table": "fl", "val": float("nan")}))

# strings: UTF-8 byte order vs UTF-16 code-unit order differ for U+1F600 vs U+FFFF; also case, accents, empty, prefix
ss = {"empty": "", "a": "a", "A": "A", "B": "B", "b": "b", "ab": "ab", "e-acute": "\u00e9", "z": "z", "Z": "Z", "U+FFFF": "\uffff", "U+1F600": "\U0001F600", "U+E000": "\ue000", "NUL": "\u0000", "a-NUL": "a\u0000"}
attempt("seed strings", lambda: c.mutation("probe:seed3", {"table": "ss", "items": [{"k": k, "v": v} for k, v in ss.items()]}))
show("string index order", c.query("probe:order3", {"table": "ss"}))

# objects
ob = {"{a:1,b:2}": {"a": 1, "b": 2}, "{b:2,a:1}": {"b": 2, "a": 1}, "{}": {}, "{a:2}": {"a": 2}, "{a:1}": {"a": 1}, "{b:0}": {"b": 0}, "{a:1,b:0}": {"a": 1, "b": 0}, "{a:[1]}": {"a": [1]}, "{aa:0}": {"aa": 0}, "{a:null}": {"a": None}}
attempt("seed objects", lambda: c.mutation("probe:seed3", {"table": "ob", "items": [{"k": k, "v": v} for k, v in ob.items()]}))
show("object index order", c.query("probe:order3", {"table": "ob"}))
show("eq({a:1,b:2}) matches (field-order independence)", c.query("probe:eq3", {"table": "ob", "val": {"b": 2, "a": 1}}))
