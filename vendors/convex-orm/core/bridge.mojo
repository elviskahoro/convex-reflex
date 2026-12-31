"""Python-importable bridge: lowers the dict wire format (IR.md 8b) to the evaluator's Prog and runs cases.

    convexcore.run_case({"schema": {...}, "docs": [...], "calls": [...]}) -> {"calls": [...], "state": [...]}
"""
from std.python import Python, PythonObject
from std.python.bindings import PythonModuleBuilder
from std.os import abort
from value import *
from store import *
from eval import *
from emit import emit_module
from bounds import analyze
from aggregates import expand


struct Lower(Movable):
    var prog: Prog
    var names: List[String]       # variable name -> slot
    var arg_names: List[String]
    var store_ptr_dummy: Int

    def __init__(out self):
        self.prog = Prog()
        self.names = List[String]()
        self.arg_names = List[String]()
        self.store_ptr_dummy = 0

    def slot(mut self, name: String, create: Bool) raises -> Int:
        for j in range(len(self.names)):
            if self.names[j] == name:
                return j
        if not create:
            raise Error("lower: unknown variable " + name)
        self.names.append(name)
        return len(self.names) - 1


def _type_name(o: PythonObject) raises -> String:
    return String(o.__class__.__name__)


def to_value(mut st: Store, o: PythonObject, refs: PythonObject) raises -> Int:
    """Python value -> arena node. Strings starting with '$' are doc refs bound by the harness."""
    var t = _type_name(o)
    if t == "NoneType":
        return st.arena.null()
    if t == "bool":
        return st.arena.boolean(Bool(o))
    if t == "int" or t == "float":
        return st.arena.float64(Float64(py=o))
    if t == "str":
        var s = String(o)
        if s.startswith("$") and s in refs:
            return st.arena.int64(Int64(py=refs[s]))
        return st.arena.string(s)
    if t == "list":
        var items = List[Int]()
        for x in o:
            items.append(to_value(st, x, refs))
        return st.arena.array(items)
    if t == "dict":
        var ks = List[Int]()
        var vs = List[Int]()
        for k in o:
            ks.append(st.arena.string(String(k)))
            vs.append(to_value(st, o[k], refs))
        return st.arena.object(ks, vs)
    raise Error("bridge: unsupported python type " + t)


def from_value(st: Store, v: Int) raises -> PythonObject:
    var tag = st.arena.nodes[v].tag
    if tag == ABSENT or tag == NULL:
        return Python.none()
    if tag == BOOL:
        return PythonObject(st.arena.nodes[v].i != 0)
    if tag == INT64:
        return PythonObject(Int(st.arena.nodes[v].i))
    if tag == FLOAT64:
        return PythonObject(st.arena.nodes[v].f)
    if tag == STRING:
        var chars = List[UInt8]()
        for t in range(st.arena.nodes[v].count):
            chars.append(st.arena.blob[st.arena.nodes[v].start + t])
        return PythonObject(String(unsafe_from_utf8=chars))
    if tag == ARRAY:
        var out = Python.list()
        for t in range(st.arena.nodes[v].count):
            out.append(from_value(st, st.arena.kids[st.arena.nodes[v].start + t]))
        return out
    var d = Python.dict()
    for t in range(st.arena.nodes[v].count):
        var kn = st.arena.kids[st.arena.nodes[v].start + 2 * t]
        d[from_value(st, kn)] = from_value(st, st.arena.kids[st.arena.nodes[v].start + 2 * t + 1])
    return d


def op_kind(name: String) raises -> Int:
    if name == "add": return E_ADD
    if name == "sub": return E_SUB
    if name == "mul": return E_MUL
    if name == "div": return E_DIV
    if name == "eq": return E_EQ
    if name == "ne": return E_NE
    if name == "lt": return E_LT
    if name == "le": return E_LE
    if name == "gt": return E_GT
    if name == "ge": return E_GE
    if name == "and": return E_AND
    if name == "or": return E_OR
    if name == "not": return E_NOT
    if name == "if": return E_IF
    if name == "coalesce": return E_COALESCE
    if name == "is_absent": return E_IS_ABSENT
    if name == "min": return E_MIN
    if name == "max": return E_MAX
    if name == "concat": return E_CONCAT
    if name == "has_more": return E_HAS_MORE
    if name == "now": return E_NOW
    if name == "id_of": return E_ID_OF
    if name == "length": return E_LENGTH
    if name == "lower": return E_LOWER
    if name == "upper": return E_UPPER
    if name == "starts_with": return E_STARTS_WITH
    if name == "ends_with": return E_ENDS_WITH
    if name == "contains": return E_CONTAINS
    if name == "first_field": return E_FIRST_FIELD
    if name == "last_field": return E_LAST_FIELD
    if name == "list_len": return E_LIST_LEN
    if name == "mod": return E_MOD
    raise Error("lower: unknown op " + name)


def lower_expr(mut st: Store, mut lw: Lower, o: PythonObject, refs: PythonObject) raises -> Int:
    if "obj" in o:
        var ns = List[String]()
        var roots = List[Int]()
        for k in o["obj"]:
            ns.append(String(k))
            roots.append(lower_expr(st, lw, o["obj"][k], refs))
        return lw.prog.e(E_OBJ, names=ns, idxs=roots)
    if "list" in o:
        var roots2 = List[Int]()
        for x in o["list"]:
            roots2.append(lower_expr(st, lw, x, refs))
        return lw.prog.e(E_LIST, idxs=roots2)
    if "lit" in o:
        return lw.prog.e(E_LIT, a=to_value(st, o["lit"], refs))
    if "absent" in o:
        return lw.prog.e(E_LIT, a=st.absent_id)
    if "arg" in o:
        return lw.prog.e(E_ARG, name=String(o["arg"]))
    if "var" in o:
        return lw.prog.e(E_VAR, a=lw.slot(String(o["var"]), False))
    if "field" in o:
        var f = o["field"]
        return lw.prog.e(E_FIELD, a=lw.slot(String(f["of"]), False), name=String(f["name"]))
    if "op" in o:
        var kind = op_kind(String(o["op"]))
        var args = o["args"]
        if kind == E_NOW:
            return lw.prog.e(E_NOW)
        if kind == E_FIRST_FIELD or kind == E_LAST_FIELD:
            return lw.prog.e(kind, a=lw.slot(String(args[0]["var"]), False), name=String(args[1]["lit"]))
        if kind == E_HAS_MORE or kind == E_ID_OF:
            return lw.prog.e(kind, a=lw.slot(String(args[0]["var"]), False))
        if kind == E_HAS_MORE:
            return lw.prog.e(E_HAS_MORE, a=lw.slot(String(args[0]["var"]), False))
        var a = lower_expr(st, lw, args[0], refs)
        if kind == E_NOT or kind == E_IS_ABSENT or kind == E_LENGTH or kind == E_LOWER or kind == E_UPPER or kind == E_LIST_LEN:
            return lw.prog.e(kind, a=a)
        var b = lower_expr(st, lw, args[1], refs)
        if kind == E_IF:
            return lw.prog.e(E_IF, a=a, b=b, c=lower_expr(st, lw, args[2], refs))
        return lw.prog.e(kind, a=a, b=b)
    raise Error("lower: unrecognised expression")


def find_index(st: Store, table: String, name: String) raises -> Int:
    for j in range(len(st.indexes)):
        if st.indexes[j].table == table and st.indexes[j].name == name:
            return j
    raise Error("lower: unknown index " + table + "." + name)


def lower_stmts(mut st: Store, mut lw: Lower, stmts: PythonObject, refs: PythonObject) raises:
    for s in stmts:
        if "let" in s:
            var b = s["let"]
            var ex = lower_expr(st, lw, b["expr"], refs)
            lw.prog.s(S_LET, slot=lw.slot(String(b["as"]), True), e=ex)
        elif "get" in s:
            var b = s["get"]
            var ex = lower_expr(st, lw, b["id"], refs)
            lw.prog.s(S_GET, slot=lw.slot(String(b["as"]), True), e=ex, name=String(b["table"]))
        elif "read" in s:
            var b = s["read"]
            var eq = List[Int]()
            for x in b["eq"]:
                eq.append(lower_expr(st, lw, x, refs))
            var lo = -1
            var hi = -1
            var flags = 0
            if "lo" in b:
                lo = lower_expr(st, lw, b["lo"], refs)
            if "hi" in b:
                hi = lower_expr(st, lw, b["hi"], refs)
            if "lo_incl" in b and Bool(b["lo_incl"]):
                flags |= 1
            if "hi_incl" in b and Bool(b["hi_incl"]):
                flags |= 2
            if "desc" in b and Bool(b["desc"]):
                flags |= 4
            var filt = -1
            var row_slot = -1
            if "filter" in b:
                row_slot = lw.slot("$row", True)
                filt = lower_expr(st, lw, b["filter"], refs)
            lw.prog.s_read(lw.slot(String(b["as"]), True), find_index(st, String(b["table"]), String(b["index"])), eq, lo, hi, flags, Int(py=b["take"]), filt, row_slot)
        elif "require" in s:
            var b = s["require"]
            lw.prog.s(S_REQUIRE, e=lower_expr(st, lw, b["cond"], refs), name=String(b["code"]))
        elif "insert" in s:
            var b = s["insert"]
            var ns = List[String]()
            var es = List[Int]()
            for k in b["fields"]:
                ns.append(String(k))
                es.append(lower_expr(st, lw, b["fields"][k], refs))
            lw.prog.s_fields(S_INSERT, lw.slot(String(b["as"]), True), String(b["table"]), ns, es)
        elif "patch" in s:
            var b = s["patch"]
            var sl = lw.slot(String(b["doc"]), False)
            for k in b["set"]:
                lw.prog.s(S_PATCH, slot=sl, e=lower_expr(st, lw, b["set"][k], refs), name=String(k))
            if "unset" in b:
                for k in b["unset"]:
                    lw.prog.s(S_PATCH, slot=sl, e=-1, name=String(k))
        elif "delete" in s:
            lw.prog.s(S_DELETE, slot=lw.slot(String(s["delete"]), False))
        elif "upsert" in s or "get_or_insert" in s:
            var kind = S_UPSERT if "upsert" in s else S_GET_OR_INSERT
            var b = s["upsert"] if "upsert" in s else s["get_or_insert"]
            var eq = List[Int]()
            for x in b["eq"]:
                eq.append(lower_expr(st, lw, x, refs))
            var ns = List[String]()
            var es = List[Int]()
            for k in b["fields"]:
                ns.append(String(k))
                es.append(lower_expr(st, lw, b["fields"][k], refs))
            lw.prog.s_upsert(kind, lw.slot(String(b["as"]), True), String(b["table"]), find_index(st, String(b["table"]), String(b["index"])), eq, ns, es)
        elif "foreach" in s:
            var b = s["foreach"]
            var list_slot = lw.slot(String(b["in"]), False)
            var var_slot = lw.slot(String(b["as"]), True)
            var idx_slot = -1
            if "index" in b:
                idx_slot = lw.slot(String(b["index"]), True)
            lw.prog.s_foreach(list_slot, var_slot, idx_slot, len(lw.prog.st) + 1, 0)
            var at = len(lw.prog.st) - 1
            lower_stmts(st, lw, b["body"], refs)
            lw.prog.st[at].body_end = len(lw.prog.st)
        elif "fold" in s:
            var b = s["fold"]
            var in_slot = lw.slot(String(b["in"]), False)
            var row_slot = lw.slot(String(b["as"]), True)
            var into_slot = lw.slot(String(b["into"]), True)
            var key_e = lower_expr(st, lw, b["key"], refs)
            var val_e = lower_expr(st, lw, b["value"], refs)
            lw.prog.s_fold(in_slot, row_slot, into_slot, key_e, val_e)
        elif "append" in s:
            var b = s["append"]
            var ex = lower_expr(st, lw, b["value"], refs)
            lw.prog.s(S_APPEND, slot=lw.slot(String(b["to"]), False), e=ex)
        elif "when" in s:
            var b = s["when"]
            var cond = lower_expr(st, lw, b["cond"], refs)
            lw.prog.s_when(cond, len(lw.prog.st) + 1, 0)
            var at2 = len(lw.prog.st) - 1
            lower_stmts(st, lw, b["body"], refs)
            lw.prog.st[at2].body_end = len(lw.prog.st)
        elif "return" in s:
            lw.prog.s(S_RETURN, e=lower_expr(st, lw, s["return"], refs))
        else:
            raise Error("lower: unrecognised statement")


def run_case(spec: PythonObject) raises -> PythonObject:
    var st = Store()
    if "now" in spec:
        st.now_ms = Int(py=spec["now"])
    # schema
    var tables = spec["schema"]["tables"]
    for t in tables:
        if "fields" in tables[t]:   # {name: {"type": number|string|boolean, "optional": true?}}
            var fs = tables[t]["fields"]
            for fname in fs:
                var ty = String(fs[fname]["type"])
                var tag = FLOAT64 if ty == "number" else (STRING if ty == "string" else BOOL)
                st.add_field(String(t), String(fname), tag, "optional" in fs[fname])
        var ixs = tables[t]["indexes"]
        for ix in ixs:
            var fields = List[String]()
            for f in ixs[ix]:
                fields.append(String(f))
            _ = st.add_index(String(ix), String(t), fields^)
    # seed documents
    var refs = Python.dict()
    for d in spec["docs"]:
        var ns = List[String]()
        var vs = List[Int]()
        for k in d["fields"]:
            ns.append(String(k))
            vs.append(to_value(st, d["fields"][k], refs))
        var id = st.insert(String(d["table"]), ns, vs)
        if "ref" in d:
            refs[d["ref"]] = id
    # calls
    var results = Python.list()
    for c in spec["calls"]:
        var lw = Lower()
        var prog = c["program"]
        var an = List[String]()
        for a in prog["args"]:
            an.append(String(a))
        lower_stmts(st, lw, prog["body"], refs)
        var av = List[Int]()
        for a in an:
            av.append(to_value(st, c["args"][a], refs))
        var r = Python.dict()
        try:
            var out = run(st, lw.prog, len(lw.names), an, av)
            r["ok"] = from_value(st, out)
        except e:
            r["error"] = PythonObject(String(e))
        results.append(r)
    # final state, in creation order
    var state = Python.list()
    for did in range(len(st.docs)):
        if not st.docs[did].alive:
            continue
        var row = Python.dict()
        row["table"] = PythonObject(st.docs[did].table)
        row["fields"] = from_value(st, st.docs[did].obj)
        state.append(row)
    var out = Python.dict()
    out["calls"] = results
    out["state"] = state
    return out


@export
def PyInit_convexcore() abi("C") -> PythonObject:
    try:
        var m = PythonModuleBuilder("convexcore")
        m.def_function[run_case]("run_case")
        m.def_function[emit_module]("emit_module")
        m.def_function[analyze]("analyze")
        m.def_function[expand]("expand")
        return m.finalize()
    except e:
        abort(String("failed: ", e))
