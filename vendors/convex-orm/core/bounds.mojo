"""Static bound analysis: an upper bound on the documents a program reads and writes per execution.

Convex aborts a function that reads more than its read limit or writes more than its write limit
(local backend: 32000 reads, 16000 writes; see LEARNINGS.md, probe12). Every read in the IR has a `take`, and loops run
over rows that were read with a `take`, so both numbers are computable without running anything.

The model mirrors what emit.mojo generates:
  get                      1 read
  read (take n)            n + 1 reads (the emitter fetches one extra row to learn `has_more`)
  insert                   1 write + 1 read (re-reads the new document for the binding)
  patch / delete           1 write
  upsert / get_or_insert   1 read for the lookup, plus the insert (1 write + 1 read) or patch (1 write + 1 read)
  foreach over rows        body cost x take of the loop's `read`
It is an upper bound under that model; it was not checked against Convex's own counter beyond the read limit
(probe12: `take(n)` of 32000 passes, 32001 is rejected).
"""
from std.python import Python, PythonObject


def _cost(stmts: PythonObject, takes: PythonObject) raises -> List[Int]:
    var reads = 0
    var writes = 0
    for s in stmts:
        if "get" in s:
            reads += 1
        elif "read" in s:
            var b = s["read"]
            reads += Int(py=b["take"]) + 1
            takes[b["as"]] = b["take"]
        elif "insert" in s:
            reads += 1
            writes += 1
        elif "patch" in s or "delete" in s:
            writes += 1
        elif "upsert" in s or "get_or_insert" in s:
            reads += 2
            writes += 1
        elif "fold" in s:
            var f = s["fold"]
            if f["in"] not in takes:
                raise Error("bounds: fold over '" + String(f["in"]) + "' which was not produced by a read")
            takes[f["into"]] = takes[f["in"]]   # no extra reads: the input rows are already counted
        elif "when" in s:
            var inner2 = _cost(s["when"]["body"], takes)
            reads += inner2[0]
            writes += inner2[1]
        elif "foreach" in s:
            var f = s["foreach"]
            if f["in"] not in takes:
                raise Error("bounds: foreach over '" + String(f["in"]) + "' which was not produced by a read")
            var n = Int(py=takes[f["in"]])
            var inner = _cost(f["body"], takes)
            reads += inner[0] * n
            writes += inner[1] * n
    var out = List[Int]()
    out.append(reads)
    out.append(writes)
    return out^


def analyze(programs: PythonObject) raises -> PythonObject:
    """{program name: {"reads": n, "writes": n}} upper bounds per execution."""
    var out = Python.dict()
    for name in programs:
        var c = _cost(programs[name]["body"], Python.dict())
        var d = Python.dict()
        d["reads"] = c[0]
        d["writes"] = c[1]
        out[name] = d
    return out
