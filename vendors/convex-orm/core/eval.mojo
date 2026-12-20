"""IR evaluator (v0 subset) over the in-memory store. Mirrors IR.md section 3.

Supported: literals, args, vars, field access, arithmetic, comparison, logic, if, coalesce,
is_absent, min/max; statements: let, get, read, require, insert, patch, delete, return.
Not yet: foreach, get_or_insert/upsert, strings library, now().
A failing `require` (or any runtime error) rolls the whole program back.
"""
from value import *
from store import *

comptime E_LIT = 0
comptime E_ARG = 1
comptime E_VAR = 2
comptime E_FIELD = 3
comptime E_ADD = 4
comptime E_SUB = 5
comptime E_MUL = 6
comptime E_DIV = 7
comptime E_EQ = 8
comptime E_LT = 9
comptime E_LE = 10
comptime E_GT = 11
comptime E_GE = 12
comptime E_AND = 13
comptime E_OR = 14
comptime E_NOT = 15
comptime E_IF = 16
comptime E_COALESCE = 17
comptime E_IS_ABSENT = 18
comptime E_MIN = 19
comptime E_MAX = 20
comptime E_NE = 21
comptime E_HAS_MORE = 22
comptime E_CONCAT = 23
comptime E_NOW = 24
comptime E_ID_OF = 25
comptime E_FIRST_FIELD = 26
comptime E_LENGTH = 27       # string length in Unicode code points
comptime E_LOWER = 28        # ASCII-only
comptime E_UPPER = 29        # ASCII-only
comptime E_STARTS_WITH = 30  # byte-exact (UTF-8 is prefix-free)
comptime E_ENDS_WITH = 31
comptime E_CONTAINS = 32

comptime S_LET = 0
comptime S_GET = 1
comptime S_READ = 2
comptime S_REQUIRE = 3
comptime S_INSERT = 4
comptime S_PATCH = 5
comptime S_DELETE = 6
comptime S_RETURN = 7
comptime S_FOREACH = 8
comptime S_GET_OR_INSERT = 9
comptime S_UPSERT = 10


@fieldwise_init
struct Ex(Copyable, Movable):
    var kind: Int
    var a: Int
    var b: Int
    var c: Int
    var name: String


@fieldwise_init
struct St(Copyable, Movable):
    var kind: Int
    var slot: Int
    var e: Int            # expression index (-1 if none; for PATCH, -1 = Unset)
    var name: String      # table (get/read/insert), field (patch), error code (require)
    var names: List[String]
    var exprs: List[Int]
    var index: Int        # read: index id
    var take: Int
    var hi: Int           # read: upper-bound expr (-1 none); `e` is the lower-bound expr
    var flags: Int        # read: 1 = lo inclusive, 2 = hi inclusive, 4 = descending
    var body_start: Int   # foreach: statements [body_start, body_end)
    var body_end: Int
    var var_slot: Int     # foreach: loop document slot
    var idx_slot: Int     # foreach: loop index slot (-1 none)


struct Prog(Movable):
    var ex: List[Ex]
    var st: List[St]

    def __init__(out self):
        self.ex = List[Ex]()
        self.st = List[St]()

    def e(mut self, kind: Int, a: Int = -1, b: Int = -1, c: Int = -1, name: String = "") -> Int:
        self.ex.append(Ex(kind, a, b, c, name))
        return len(self.ex) - 1

    def s(mut self, kind: Int, slot: Int = -1, e: Int = -1, name: String = "", index: Int = -1, take: Int = 0):
        self.st.append(St(kind, slot, e, name, List[String](), List[Int](), index, take, -1, 0, 0, 0, -1, -1))

    def s_fields(mut self, kind: Int, slot: Int, name: String, names: List[String], exprs: List[Int]):
        self.st.append(St(kind, slot, -1, name, names.copy(), exprs.copy(), -1, 0, -1, 0, 0, 0, -1, -1))

    def s_read(mut self, slot: Int, index: Int, eq: List[Int], lo: Int, hi: Int, flags: Int, take: Int):
        self.st.append(St(S_READ, slot, lo, "", List[String](), eq.copy(), index, take, hi, flags, 0, 0, -1, -1))

    def s_upsert(mut self, kind: Int, slot: Int, table: String, index: Int, eq: List[Int], names: List[String], vals: List[Int]):
        """get_or_insert (kind S_GET_OR_INSERT) or upsert (S_UPSERT): look up by `index` eq, else insert."""
        var all = eq.copy()
        for v in vals:
            all.append(v)
        self.st.append(St(kind, slot, -1, table, names.copy(), all^, index, len(eq), -1, 0, 0, 0, -1, -1))

    def s_foreach(mut self, list_slot: Int, var_slot: Int, idx_slot: Int, body_start: Int, body_end: Int):
        """Loop over a read's documents; body statements must already have been added at [body_start, body_end)."""
        self.st.append(St(S_FOREACH, list_slot, -1, "", List[String](), List[Int](), -1, 0, -1, 0, body_start, body_end, var_slot, idx_slot))


# Variable slots hold a value node, a document handle, or a list of documents.
@fieldwise_init
struct Slot(Copyable, Movable):
    var kind: Int   # 0 = value, 1 = doc, 2 = doc list, 3 = unset
    var target: Int
    var snap: Int    # object node captured at get time (Convex `db.get` returns a snapshot)
    var docs: List[Int]
    var snaps: List[Int]


def _num(st: Store, v: Int) raises -> Float64:
    if st.arena.nodes[v].tag != FLOAT64:
        raise Error("type: expected number")
    return st.arena.nodes[v].f


def _truthy(st: Store, v: Int) raises -> Bool:
    if st.arena.nodes[v].tag != BOOL:
        raise Error("type: expected bool")
    return st.arena.nodes[v].i != 0


def eval_expr(mut st: Store, p: Prog, slots: List[Slot], arg_names: List[String], args: List[Int], i: Int) raises -> Int:
    ref e = p.ex[i]
    var k = e.kind
    if k == E_LIT:
        return e.a
    if k == E_ARG:
        for j in range(len(arg_names)):
            if arg_names[j] == e.name:
                return args[j]
        raise Error("arg: missing " + e.name)
    if k == E_VAR:
        if slots[e.a].kind != 0:
            raise Error("type: var is not a value")
        return slots[e.a].target
    if k == E_FIELD:
        var sl = slots[e.a].copy()
        if sl.kind == 3:
            return st.absent_id
        if sl.kind != 1:
            raise Error("type: field access on non-document")
        var v = st.field_in(sl.snap, e.name)
        return v if v >= 0 else st.absent_id
    if k == E_ID_OF:   # id of a document binding (a fresh `get` by this id re-reads current state)
        if slots[e.a].kind != 1:
            raise Error("type: id of non-document")
        return st.arena.int64(Int64(slots[e.a].target))
    if k == E_FIRST_FIELD:   # field of the first row of a read (absent when the read is empty)
        if slots[e.a].kind != 2:
            raise Error("type: first_field of non-read")
        if len(slots[e.a].snaps) == 0:
            return st.absent_id
        var fv = st.field_in(slots[e.a].snaps[0], e.name)
        return fv if fv >= 0 else st.absent_id
    if k == E_NOW:   # Convex's Date.now() is fixed for the whole function execution
        return st.arena.float64(Float64(st.now_ms))
    if k == E_HAS_MORE:
        if slots[e.a].kind != 2:
            raise Error("type: has_more of non-read")
        return st.arena.boolean(slots[e.a].target == 1)
    if k == E_LENGTH or k == E_LOWER or k == E_UPPER:
        var sv = eval_expr(st, p, slots, arg_names, args, e.a)
        if st.arena.nodes[sv].tag != STRING:
            raise Error("type: string op expects a string")
        var n0 = st.arena.nodes[sv].count
        var s0 = st.arena.nodes[sv].start
        if k == E_LENGTH:
            var cp = 0
            for t in range(n0):
                if (st.arena.blob[s0 + t] & 0xC0) != 0x80:
                    cp += 1
            return st.arena.float64(Float64(cp))
        var d = List[UInt8]()
        for t in range(n0):
            var b = st.arena.blob[s0 + t]
            if k == E_LOWER and b >= 65 and b <= 90:
                b += 32
            elif k == E_UPPER and b >= 97 and b <= 122:
                b -= 32
            d.append(b)
        return st.arena._raw(STRING, d)
    if k == E_NOT:
        return st.arena.boolean(not _truthy(st, eval_expr(st, p, slots, arg_names, args, e.a)))
    if k == E_IS_ABSENT:
        var v = eval_expr(st, p, slots, arg_names, args, e.a)
        return st.arena.boolean(st.arena.nodes[v].tag == ABSENT)
    if k == E_AND:
        if not _truthy(st, eval_expr(st, p, slots, arg_names, args, e.a)):
            return st.arena.boolean(False)
        return st.arena.boolean(_truthy(st, eval_expr(st, p, slots, arg_names, args, e.b)))
    if k == E_OR:
        if _truthy(st, eval_expr(st, p, slots, arg_names, args, e.a)):
            return st.arena.boolean(True)
        return st.arena.boolean(_truthy(st, eval_expr(st, p, slots, arg_names, args, e.b)))
    if k == E_IF:
        if _truthy(st, eval_expr(st, p, slots, arg_names, args, e.a)):
            return eval_expr(st, p, slots, arg_names, args, e.b)
        return eval_expr(st, p, slots, arg_names, args, e.c)
    if k == E_COALESCE:
        var v = eval_expr(st, p, slots, arg_names, args, e.a)
        if st.arena.nodes[v].tag == ABSENT:
            return eval_expr(st, p, slots, arg_names, args, e.b)
        return v
    var x = eval_expr(st, p, slots, arg_names, args, e.a)
    var y = eval_expr(st, p, slots, arg_names, args, e.b)
    if k == E_EQ:
        return st.arena.boolean(compare(st.arena, x, y) == 0)
    if k == E_NE:
        return st.arena.boolean(compare(st.arena, x, y) != 0)
    if k == E_LT:
        return st.arena.boolean(compare(st.arena, x, y) < 0)
    if k == E_LE:
        return st.arena.boolean(compare(st.arena, x, y) <= 0)
    if k == E_GT:
        return st.arena.boolean(compare(st.arena, x, y) > 0)
    if k == E_GE:
        return st.arena.boolean(compare(st.arena, x, y) >= 0)
    if k == E_CONCAT:
        if st.arena.nodes[x].tag != STRING or st.arena.nodes[y].tag != STRING:
            raise Error("type: concat expects strings")
        var d = List[UInt8]()
        for t in range(st.arena.nodes[x].count):
            d.append(st.arena.blob[st.arena.nodes[x].start + t])
        for t in range(st.arena.nodes[y].count):
            d.append(st.arena.blob[st.arena.nodes[y].start + t])
        return st.arena._raw(STRING, d)
    if k == E_STARTS_WITH or k == E_ENDS_WITH or k == E_CONTAINS:
        if st.arena.nodes[x].tag != STRING or st.arena.nodes[y].tag != STRING:
            raise Error("type: string op expects strings")
        var hn = st.arena.nodes[x].count
        var hs = st.arena.nodes[x].start
        var nn = st.arena.nodes[y].count
        var ns = st.arena.nodes[y].start
        if nn > hn:
            return st.arena.boolean(False)
        var lo = 0
        var hi = hn - nn
        if k == E_STARTS_WITH:
            hi = 0
        elif k == E_ENDS_WITH:
            lo = hn - nn
        for off in range(lo, hi + 1):
            var ok = True
            for t in range(nn):
                if st.arena.blob[hs + off + t] != st.arena.blob[ns + t]:
                    ok = False
                    break
            if ok:
                return st.arena.boolean(True)
        return st.arena.boolean(False)
    var fx = _num(st, x)
    var fy = _num(st, y)
    if k == E_ADD:
        return st.arena.float64(fx + fy)
    if k == E_SUB:
        return st.arena.float64(fx - fy)
    if k == E_MUL:
        return st.arena.float64(fx * fy)
    if k == E_DIV:
        return st.arena.float64(fx / fy)
    if k == E_MIN:
        return st.arena.float64(fx if fx < fy else fy)
    if k == E_MAX:
        return st.arena.float64(fx if fx > fy else fy)
    raise Error("internal: unknown expr kind")


def _exec(mut st: Store, p: Prog, mut slots: List[Slot], arg_names: List[String], args: List[Int], start: Int, end: Int) raises -> Int:
    """Execute statements [start, end). Returns the Return value node, or -2 if none was reached."""
    var j = start
    while j < end:
        var s = p.st[j].copy()
        if s.kind == S_LET:
            slots[s.slot] = Slot(0, eval_expr(st, p, slots, arg_names, args, s.e), -1, List[Int](), List[Int]())
        elif s.kind == S_GET:
            var idv = eval_expr(st, p, slots, arg_names, args, s.e)
            var did = Int(st.arena.nodes[idv].i)
            if st.arena.nodes[idv].tag == INT64 and did >= 0 and did < len(st.docs) and st.docs[did].alive and st.docs[did].table == s.name:
                slots[s.slot] = Slot(1, did, st.docs[did].obj, List[Int](), List[Int]())
            else:
                slots[s.slot] = Slot(3, -1, -1, List[Int](), List[Int]())
        elif s.kind == S_READ:
            var eq = List[Int]()
            for x in s.exprs:
                eq.append(eval_expr(st, p, slots, arg_names, args, x))
            var has_lo = s.e >= 0
            var has_hi = s.hi >= 0
            var lo = eval_expr(st, p, slots, arg_names, args, s.e) if has_lo else 0
            var hi = eval_expr(st, p, slots, arg_names, args, s.hi) if has_hi else 0
            var found = st.scan(s.index, eq, has_lo, lo, (s.flags & 1) != 0, has_hi, hi, (s.flags & 2) != 0, (s.flags & 4) != 0, s.take + 1)
            var more = 0
            if len(found) > s.take:
                more = 1
                _ = found.pop()
            var snaps = List[Int]()
            for d in found:
                snaps.append(st.docs[d].obj)
            slots[s.slot] = Slot(2, more, -1, found^, snaps^)
        elif s.kind == S_FOREACH:
            if slots[s.slot].kind != 2:
                raise Error("type: foreach over non-list")
            var docs = slots[s.slot].docs.copy()
            var snaps = slots[s.slot].snaps.copy()
            for k in range(len(docs)):
                slots[s.var_slot] = Slot(1, docs[k], snaps[k], List[Int](), List[Int]())
                if s.idx_slot >= 0:
                    slots[s.idx_slot] = Slot(0, st.arena.float64(Float64(k)), -1, List[Int](), List[Int]())
                var r = _exec(st, p, slots, arg_names, args, s.body_start, s.body_end)
                if r != -2:
                    return r
            j = s.body_end   # skip the body at this level
            continue
        elif s.kind == S_GET_OR_INSERT or s.kind == S_UPSERT:
            # s.exprs = [eq exprs..., field exprs...]; s.index = lookup index; s.take = number of eq exprs
            var eq = List[Int]()
            for t in range(s.take):
                eq.append(eval_expr(st, p, slots, arg_names, args, s.exprs[t]))
            var vals = List[Int]()
            var up_names = List[String]()
            for t in range(s.take, len(s.exprs)):
                var v = eval_expr(st, p, slots, arg_names, args, s.exprs[t])
                if st.arena.nodes[v].tag != ABSENT:
                    vals.append(v)
                    up_names.append(s.names[t - s.take])
            var hit = st.scan(s.index, eq, False, 0, False, False, 0, False, False, 1)
            if len(hit) == 0:
                var nd = st.insert(s.name, up_names, vals)
                st.validate(nd)
                slots[s.slot] = Slot(1, nd, st.docs[nd].obj, List[Int](), List[Int]())
            else:
                if s.kind == S_UPSERT:
                    for t in range(len(up_names)):
                        st.patch(hit[0], up_names[t], vals[t])
                    st.validate(hit[0])
                slots[s.slot] = Slot(1, hit[0], st.docs[hit[0]].obj, List[Int](), List[Int]())
        elif s.kind == S_REQUIRE:
            if not _truthy(st, eval_expr(st, p, slots, arg_names, args, s.e)):
                raise Error("require:" + s.name)
        elif s.kind == S_INSERT:
            var ins_names = List[String]()
            var vals = List[Int]()
            for t in range(len(s.exprs)):
                var v = eval_expr(st, p, slots, arg_names, args, s.exprs[t])
                if st.arena.nodes[v].tag != ABSENT:   # Convex drops undefined object fields
                    ins_names.append(s.names[t])
                    vals.append(v)
            var did = st.insert(s.name, ins_names, vals)
            st.validate(did)
            slots[s.slot] = Slot(1, did, st.docs[did].obj, List[Int](), List[Int]())
        elif s.kind == S_PATCH:
            # Same order as the generated TS `ctx.db.patch(rt.doc(b)._id, {f: expr})`: the binding must exist (rt.doc),
            # then the value expression is evaluated (its errors come first), then Convex rejects a deleted document.
            if slots[s.slot].kind != 1:
                raise Error("runtime: patch on missing document")
            var nv = -1
            if s.e >= 0:
                nv = eval_expr(st, p, slots, arg_names, args, s.e)
                if st.arena.nodes[nv].tag == ABSENT:   # patch(field: undefined) removes the field
                    nv = -1
            if not st.docs[slots[s.slot].target].alive:   # Convex: "Update on nonexistent document"
                raise Error("runtime: patch on deleted document")
            st.patch(slots[s.slot].target, s.name, nv)
            st.validate(slots[s.slot].target)
        elif s.kind == S_DELETE:
            if slots[s.slot].kind != 1 or not st.docs[slots[s.slot].target].alive:   # deleting twice errors in Convex
                raise Error("runtime: delete of missing document")
            st.delete(slots[s.slot].target)
        elif s.kind == S_RETURN:
            return eval_expr(st, p, slots, arg_names, args, s.e)
        j += 1
    return -2


def run(mut st: Store, p: Prog, nslots: Int, arg_names: List[String], args: List[Int], top_end: Int = -1) raises -> Int:
    """Run a program in one transaction; returns the result value node (null if no Return).
    Any error rolls back every write and is re-raised. `top_end` limits the top-level
    statement range (statements after it are loop bodies); -1 means all."""
    st.begin()
    var slots = List[Slot]()
    for _ in range(nslots):
        slots.append(Slot(3, -1, -1, List[Int](), List[Int]()))
    try:
        var r = _exec(st, p, slots, arg_names, args, 0, len(p.st) if top_end < 0 else top_end)
        return st.arena.null() if r == -2 else r
    except err:
        st.rollback()
        raise err^
