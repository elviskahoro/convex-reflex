"""Maintained aggregates: an IR -> IR pass that keeps counters exact inside the writing transaction.

A table can declare `"aggregates": {name: {"kind": "count", "group_by": field, "where"?: Expr}}` where `where` refers to
the row as `{"field": {"of": "row", "name": f}}`. The counter for each group value lives in a hidden table
`agg_<name>` (fields `key`, `n`; index `by_key`). `expand` rewrites every program so that, in the same transaction:

  insert into T   ->  the insert, then for each aggregate: get_or_insert the group's counter row (n = 0) and
                      patch n = n + (where ? 1 : 0)

  patch of a field the aggregate   ->  a fresh `get` of the document (current state, not the stale snapshot), then
  depends on                           counter[old group] -= old predicate, counter[new group] += new predicate, then the patch
  delete                           ->  a fresh `get`, counter[group] -= predicate, then the delete

`sum` (`{"kind": "sum", "group_by": g, "field": f, "where"?: ...}`) works the same way with the field's value as the
contribution instead of 1.

Not implemented yet (the pass refuses rather than silently drifting): upsert/get_or_insert into a table with
aggregates. Expansion happens before evaluation and
emission, so the evaluator and the TS emitter need no knowledge of aggregates.
"""
from std.python import Python, PythonObject


def _subst(e: PythonObject, fields: PythonObject) raises -> PythonObject:
    """Copy of an aggregate expression with `row.<f>` replaced by the expression stored into field f by the insert."""
    if "field" in e and String(e["field"]["of"]) == "row":
        var n = e["field"]["name"]
        if n not in fields:
            raise Error("aggregates: insert omits field '" + String(n) + "' that an aggregate depends on")
        return fields[n]
    if "op" in e:
        var args = Python.list()
        for a in e["args"]:
            args.append(_subst(a, fields))
        var d = Python.dict()
        d["op"] = e["op"]
        d["args"] = args
        return d
    return e


def _where_fields(e: PythonObject, mut out: PythonObject) raises:
    if "field" in e and String(e["field"]["of"]) == "row":
        out.append(e["field"]["name"])
    elif "op" in e:
        for a in e["args"]:
            _where_fields(a, out)


def _has_aggs(schema: PythonObject, table: PythonObject) raises -> Bool:
    return table in schema["tables"] and "aggregates" in schema["tables"][table]


def _lit(n: Int) raises -> PythonObject:
    var d = Python.dict()
    d["lit"] = n
    return d


def _var(name: String) raises -> PythonObject:
    var d = Python.dict()
    d["var"] = name
    return d


def _stmt(kind: String, body: PythonObject) raises -> PythonObject:
    var d = Python.dict()
    d[kind] = body
    return d


def _let(name: String, expr: PythonObject) raises -> PythonObject:
    var b = Python.dict()
    b["as"] = name
    b["expr"] = expr
    return _stmt("let", b)


def _op(name: String, a: PythonObject, b: PythonObject) raises -> PythonObject:
    var d = Python.dict()
    d["op"] = name
    var args = Python.list()
    args.append(a)
    args.append(b)
    d["args"] = args
    return d


def _field(of: String, name: PythonObject) raises -> PythonObject:
    var f = Python.dict()
    f["of"] = of
    f["name"] = name
    var d = Python.dict()
    d["field"] = f
    return d


def _pred(a: PythonObject, fields: PythonObject) raises -> PythonObject:
    """What a row contributes to its group: count -> 1, sum -> the field's value; 0 when `where` is false."""
    var value = _lit(1)
    if String(a["kind"]) == "sum":
        if a["field"] not in fields:
            raise Error("aggregates: missing field '" + String(a["field"]) + "' that a sum depends on")
        value = fields[a["field"]]
    if "where" not in a:
        return value
    var d = Python.dict()
    d["op"] = "if"
    var args = Python.list()
    args.append(_subst(a["where"], fields))
    args.append(value)
    args.append(_lit(0))
    d["args"] = args
    return d


def _agg_shards(a: PythonObject) raises -> Int:
    return Int(py=a["shards"]) if "shards" in a else 1


def _shard_expr(n: Int) raises -> PythonObject:
    """Per-write shard choice: `now mod N`. Placement is unobservable (reads sum shards), so any
    deterministic-per-transaction choice is correct; `now` spreads concurrent writers across shards."""
    var d = Python.dict()
    d["op"] = "mod"
    var args = Python.list()
    var now = Python.dict()
    now["op"] = "now"
    now["args"] = Python.list()
    args.append(now)
    args.append(_lit(n))
    d["args"] = args
    return d


def _bump(mut out: PythonObject, agg: PythonObject, gvar: String, delta: PythonObject, tag: String, a: PythonObject) raises:
    """counter[group].n += delta, creating the counter row (n = 0) if the group is new.
    With `shards=N` the bump lands on shard `now mod N` of the group (index by_key = [key, shard])."""
    var r = tag + "_r"
    var gb = Python.dict()
    gb["as"] = r
    gb["table"] = "agg_" + String(agg)
    gb["index"] = "by_key"
    var eq = Python.list()
    eq.append(_var(gvar))
    var gf = Python.dict()
    gf["key"] = _var(gvar)
    gf["n"] = _lit(0)
    var nsh = _agg_shards(a)
    if nsh > 1:
        var se = _shard_expr(nsh)
        eq.append(se)
        gf["shard"] = se
    gb["eq"] = eq
    gb["fields"] = gf
    out.append(_stmt("get_or_insert", gb))
    var pb = Python.dict()
    pb["doc"] = r
    var set_ = Python.dict()
    set_["n"] = _op("add", _field(r, "n"), delta)
    pb["set"] = set_
    out.append(_stmt("patch", pb))


def _dep_fields(a: PythonObject) raises -> PythonObject:
    var deps = Python.list()
    deps.append(a["group_by"])
    if String(a["kind"]) == "sum":
        deps.append(a["field"])
    if "where" in a:
        _where_fields(a["where"], deps)
    return deps


def _expand_stmts(stmts: PythonObject, schema: PythonObject, mut vars_table: PythonObject, mut counter: Int) raises -> PythonObject:
    var out = Python.list()
    for s in stmts:
        if "get" in s:
            vars_table[s["get"]["as"]] = s["get"]["table"]
            out.append(s)
        elif "read" in s:
            vars_table[s["read"]["as"]] = s["read"]["table"]
            out.append(s)
        elif "upsert" in s or "get_or_insert" in s:
            var b = s["upsert"] if "upsert" in s else s["get_or_insert"]
            if _has_aggs(schema, b["table"]):
                raise Error("aggregates: upsert/get_or_insert into a table with aggregates is not supported yet")
            vars_table[b["as"]] = b["table"]
            out.append(s)
        elif "insert" in s:
            out.append(s)
            var b = s["insert"]
            vars_table[b["as"]] = b["table"]
            if _has_aggs(schema, b["table"]):
                var aggs = schema["tables"][b["table"]]["aggregates"]
                for name in aggs:
                    var a = aggs[name]
                    if String(a["kind"]) != "count" and String(a["kind"]) != "sum":
                        raise Error("aggregates: unknown kind '" + String(a["kind"]) + "'")
                    counter += 1
                    var tag = "agg" + String(counter)
                    if a["group_by"] not in b["fields"]:
                        raise Error("aggregates: insert omits group field '" + String(a["group_by"]) + "'")
                    out.append(_let(tag + "_g", b["fields"][a["group_by"]]))
                    out.append(_let(tag + "_p", _pred(a, b["fields"])))
                    _bump(out, name, tag + "_g", _var(tag + "_p"), tag, a)
        elif "patch" in s or "delete" in s:
            var is_patch = "patch" in s
            var b = s["patch"] if is_patch else Python.dict()
            var d = b["doc"] if is_patch else s["delete"]
            if d in vars_table and _has_aggs(schema, vars_table[d]):
                var table = vars_table[d]
                var aggs = schema["tables"][table]["aggregates"]
                var cur = String("")
                for name in aggs:
                    var a = aggs[name]
                    if String(a["kind"]) != "count" and String(a["kind"]) != "sum":
                        raise Error("aggregates: unknown kind '" + String(a["kind"]) + "'")
                    var deps = _dep_fields(a)
                    var touched = not is_patch
                    if is_patch:
                        for f in deps:
                            if f in b["set"] or ("unset" in b and f in b["unset"]):
                                touched = True
                    if not touched:
                        continue
                    counter += 1
                    var tag = "agg" + String(counter)
                    if cur == "":   # one fresh read of the document's current state per statement
                        cur = tag + "_cur"
                        var gb = Python.dict()
                        gb["as"] = cur
                        gb["table"] = table
                        var idx = Python.dict()
                        idx["op"] = "id_of"
                        var ia = Python.list()
                        ia.append(_var(String(d)))
                        idx["args"] = ia
                        gb["id"] = idx
                        out.append(_stmt("get", gb))
                    var oldf = Python.dict()
                    var newf = Python.dict()
                    for f in deps:
                        oldf[f] = _field(cur, f)
                        if is_patch and f in b["set"]:
                            newf[f] = b["set"][f]
                        elif is_patch and "unset" in b and f in b["unset"]:
                            var ab = Python.dict()
                            ab["absent"] = True
                            newf[f] = ab
                        else:
                            newf[f] = _field(cur, f)
                    out.append(_let(tag + "_og", oldf[a["group_by"]]))
                    out.append(_let(tag + "_op", _pred(a, oldf)))
                    _bump(out, name, tag + "_og", _op("sub", _lit(0), _var(tag + "_op")), tag + "o", a)
                    if is_patch:
                        out.append(_let(tag + "_ng", newf[a["group_by"]]))
                        out.append(_let(tag + "_np", _pred(a, newf)))
                        _bump(out, name, tag + "_ng", _var(tag + "_np"), tag + "n", a)
            out.append(s)
        elif "foreach" in s:
            var f = s["foreach"]
            if f["in"] in vars_table:
                vars_table[f["as"]] = vars_table[f["in"]]
            var nf = Python.dict()
            for k in f:
                nf[k] = f[k]
            nf["body"] = _expand_stmts(f["body"], schema, vars_table, counter)
            out.append(_stmt("foreach", nf))
        elif "when" in s:
            var w = s["when"]
            var nw = Python.dict()
            for k in w:
                nw[k] = w[k]
            nw["body"] = _expand_stmts(w["body"], schema, vars_table, counter)
            out.append(_stmt("when", nw))
        else:
            out.append(s)
    return out


def expand(programs: PythonObject, schema: PythonObject) raises -> PythonObject:
    """-> {"programs": ..., "schema": ...} with aggregate maintenance inserted and hidden counter tables added."""
    var copy = Python.import_module("copy")
    var new_schema = copy.deepcopy(schema)
    for t in schema["tables"]:
        if "aggregates" not in schema["tables"][t]:
            continue
        var tdef = schema["tables"][t]
        if "fields" not in tdef:
            raise Error("aggregates: table '" + String(t) + "' must declare field types")
        for name in tdef["aggregates"]:
            var a = tdef["aggregates"][name]
            var hidden = Python.dict()
            var ixs = Python.dict()
            var ix = Python.list()
            ix.append("key")
            if _agg_shards(a) > 1:
                ix.append("shard")
            ixs["by_key"] = ix
            var cix = Python.list()
            cix.append("_creationTime")
            ixs["by_creation_time"] = cix   # every Convex table has it; the evaluator needs it explicit (reset paging)
            hidden["indexes"] = ixs
            var fs = Python.dict()
            var kf = Python.dict()
            kf["type"] = tdef["fields"][a["group_by"]]["type"]
            fs["key"] = kf
            var nfld = Python.dict()
            nfld["type"] = "number"
            fs["n"] = nfld
            if _agg_shards(a) > 1:
                var sf = Python.dict()
                sf["type"] = "number"
                sf["optional"] = True
                fs["shard"] = sf
            hidden["fields"] = fs
            new_schema["tables"]["agg_" + String(name)] = hidden
    var out_programs = Python.dict()
    for name in programs:
        var p = programs[name]
        var np = Python.dict()
        for k in p:
            np[k] = p[k]
        var counter = 0
        var vt = Python.dict()
        np["body"] = _expand_stmts(p["body"], schema, vt, counter)
        out_programs[name] = np
    var res = Python.dict()
    res["programs"] = out_programs
    res["schema"] = new_schema
    return res
