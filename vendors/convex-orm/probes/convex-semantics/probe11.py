# Probe: value round trips through the Python client and Convex's document limits (v.any() table `ob`).
import math, os, struct
from convex import ConvexClient, ConvexInt64
c = ConvexClient(os.environ["CONVEX_URL"])

def put(v):
    c.mutation("diff:clearTable", {"table": "ob"})
    c.mutation("diff:mk", {"table": "ob", "doc": {"k": "x", "v": v}})
    return c.query("diff:dumpTable", {"table": "ob"})[0]["v"]

def attempt(label, v, show=True):
    try:
        out = put(v)
        r = repr(out)
        print(f"{label}: stored; read back {type(out).__name__} {r[:70]}" if show else f"{label}: stored")
    except Exception as e:
        print(f"{label}: REJECTED {str(e).replace(chr(10), ' ')[:140]}")

print("== value round trips")
attempt("python int 5", 5)
attempt("python float 5.5", 5.5)
attempt("ConvexInt64(5)", ConvexInt64(5))
attempt("ConvexInt64(2**62)", ConvexInt64(2**62))
attempt("bytes", b"\x00\xffabc")
attempt("nested", {"a": [1, {"b": None}, "s"], "c": {"d": True}})
attempt("None", None)
attempt("-0.0", -0.0)
attempt("inf", float("inf"))
attempt("nan", float("nan"))
neg_nan = struct.unpack("<d", struct.pack("<Q", 0xFFF8000000000000))[0]
attempt("negative NaN (0xFFF8...)", neg_nan)
payload_nan = struct.unpack("<d", struct.pack("<Q", 0x7FF8000000000123))[0]
attempt("NaN with payload", payload_nan)
attempt("empty string", "")
attempt("emoji string", "😀é日本")
attempt("empty array/object", [[], {}])
attempt("bool", False)

print("== limits (documented: 1 MiB doc, 16 nesting levels, 1024 fields, 8192 array elems, no field names starting with $ or _)")
attempt("array 8192", list(range(8192)), show=False)
attempt("array 8193", list(range(8193)), show=False)
attempt("object 1024 fields", {f"f{i}": i for i in range(1023)}, show=False)  # +k and v at top = fine; this is the nested object
attempt("object 1025 fields", {f"f{i}": i for i in range(1025)}, show=False)
def nest(n):
    x = 1
    for _ in range(n): x = {"a": x}
    return x
for d in (14, 15, 16, 17, 20):
    attempt(f"nesting depth {d} (value, +2 for doc/field)", nest(d), show=False)
attempt("field name '$x'", {"$x": 1}, show=False)
attempt("field name '_x'", {"_x": 1}, show=False)
attempt("field name ''", {"": 1}, show=False)
attempt("field name with unicode/space", {"a b é": 1}, show=False)
for n in (500_000, 1_000_000, 1_100_000, 2_000_000):
    attempt(f"string of {n} bytes", "x" * n, show=False)

print("== top-level field names")
for name in ("_x", "_id", "_creationTime", "$x"):
    try:
        c.mutation("diff:clearTable", {"table": "ob"})
        c.mutation("diff:mk", {"table": "ob", "doc": {"k": "x", name: 1}})
        print(f"top-level field {name!r}: stored")
    except Exception as e:
        print(f"top-level field {name!r}: REJECTED {str(e).replace(chr(10), ' ')[:120]}")
