"""In-memory document store with ordered secondary indexes and Convex-style range scans.

Mirrors the verified Convex behaviour in ../PROBE-RESULTS.md:
  - every index key is the encoded indexed fields (absent if the field is missing)
    followed by `_creationTime` and the doc id, so ties break on creation order
  - a scan is an `eq` prefix plus at most one range on the next field, asc or desc, with `take`
  - eq(field, absent) matches missing fields; eq(field, null) matches only explicit nulls
"""
from value import *
from value import _put_u64, _ord_f64


@fieldwise_init
struct Entry(Copyable, Movable):
    var key: List[UInt8]
    var doc: Int


struct Index(Movable):
    var name: String
    var table: String
    var fields: List[String]
    var entries: List[Entry]

    def __init__(out self, name: String, table: String, var fields: List[String]):
        self.name = name
        self.table = table
        self.fields = fields^
        self.entries = List[Entry]()


struct Doc(Copyable, Movable):
    var table: String
    var obj: Int      # arena OBJECT node holding the user fields
    var created: Int  # monotone creation counter (stands in for _creationTime)
    var alive: Bool

    def __init__(out self, table: String, obj: Int, created: Int):
        self.table = table
        self.obj = obj
        self.created = created
        self.alive = True


def prefix_end(p: List[UInt8], mut out: List[UInt8]) -> Bool:
    """Smallest key greater than every key starting with `p`. False means no upper bound."""
    out = p.copy()
    while len(out) > 0:
        var last = out[len(out) - 1]
        if last == 0xFF:
            _ = out.pop()
        else:
            out[len(out) - 1] = last + 1
            return True
    return False


@fieldwise_init
struct Undo(Copyable, Movable):
    var kind: Int   # 0 = inserted, 1 = deleted, 2 = patched
    var doc: Int
    var old_obj: Int


struct FieldSpec(Copyable, Movable):
    var table: String
    var name: String
    var tag: Int          # value tag the field must have (NULL..OBJECT from value.mojo)
    var optional: Bool

    def __init__(out self, table: String, name: String, tag: Int, optional: Bool):
        self.table = table
        self.name = name
        self.tag = tag
        self.optional = optional


struct Store(Movable):
    var fields: List[FieldSpec]     # declared field types; a table with none declared is not validated
    var undo: List[Undo]
    var arena: Arena
    var docs: List[Doc]
    var indexes: List[Index]
    var absent_id: Int
    var clock: Int
    var now_ms: Int   # value of now(): milliseconds since the epoch, fixed per run

    def __init__(out self):
        self.fields = List[FieldSpec]()
        self.undo = List[Undo]()
        self.arena = Arena()
        self.docs = List[Doc]()
        self.indexes = List[Index]()
        self.absent_id = self.arena.absent()
        self.clock = 0
        self.now_ms = 1700000000000

    # ---- schema ----
    def add_index(mut self, name: String, table: String, var fields: List[String]) -> Int:
        self.indexes.append(Index(name, table, fields^))
        return len(self.indexes) - 1

    def add_field(mut self, table: String, name: String, tag: Int, optional: Bool):
        self.fields.append(FieldSpec(table, name, tag, optional))

    def validate(self, doc: Int) raises:
        """Check a document against its table's declared field types, as Convex does on every insert/patch:
        required fields present, each present field of the declared type, no undeclared fields."""
        var table = self.docs[doc].table
        var declared = False
        for f in self.fields:
            if f.table != table:
                continue
            declared = True
            var v = self.field(doc, f.name)
            if v < 0 or self.arena.nodes[v].tag == ABSENT:
                if not f.optional:
                    raise Error("runtime: schema validation: missing field " + f.name)
            elif self.arena.nodes[v].tag != f.tag:
                raise Error("runtime: schema validation: wrong type for field " + f.name)
        if not declared:
            return
        var o = self.docs[doc].obj
        var base = self.arena.nodes[o].start
        for j in range(self.arena.nodes[o].count):
            ref kn = self.arena.nodes[self.arena.kids[base + 2 * j]]
            var known = False
            for f in self.fields:
                if f.table != table:
                    continue
                var nb = f.name.as_bytes()
                if kn.count != len(nb):
                    continue
                var same = True
                for t in range(kn.count):
                    if self.arena.blob[kn.start + t] != nb[t]:
                        same = False
                        break
                if same:
                    known = True
                    break
            if not known:
                raise Error("runtime: schema validation: undeclared field")

    # ---- document access ----
    def field(self, doc: Int, name: String) -> Int:
        """Value node id of a field of the document's current state, or -1 if absent."""
        return self.field_in(self.docs[doc].obj, name)

    def field_in(self, o: Int, name: String) -> Int:
        """Same, for an object node (a snapshot taken earlier, as `ctx.db.get` returns)."""
        var base = self.arena.nodes[o].start
        var nb = name.as_bytes()
        for j in range(self.arena.nodes[o].count):
            var kid = self.arena.kids[base + 2 * j]
            ref kn = self.arena.nodes[kid]
            if kn.count != len(nb):
                continue
            var same = True
            for t in range(kn.count):
                if self.arena.blob[kn.start + t] != nb[t]:
                    same = False
                    break
            if same:
                return self.arena.kids[base + 2 * j + 1]
        return -1

    def _index_key(mut self, ix: Int, doc: Int) -> List[UInt8]:
        var out = List[UInt8]()
        for f in self.indexes[ix].fields:
            # _creationTime is a system field: the monotone creation counter stands in for it
            var v = self.arena.float64(Float64(self.docs[doc].created)) if f == "_creationTime" else self.field(doc, f)
            encode(self.arena, v if v >= 0 else self.absent_id, out)
        _put_u64(out, _ord_f64(Float64(self.docs[doc].created)))
        _put_u64(out, UInt64(doc))
        return out^

    def _lower_bound(self, ix: Int, key: List[UInt8]) -> Int:
        var lo = 0
        var hi = len(self.indexes[ix].entries)
        while lo < hi:
            var mid = (lo + hi) // 2
            if bytes_cmp(self.indexes[ix].entries[mid].key, key) < 0:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def _index_add(mut self, doc: Int):
        for ix in range(len(self.indexes)):
            if self.indexes[ix].table != self.docs[doc].table:
                continue
            var key = self._index_key(ix, doc)
            var pos = self._lower_bound(ix, key)
            self.indexes[ix].entries.insert(pos, Entry(key^, doc))

    def _index_remove(mut self, doc: Int):
        for ix in range(len(self.indexes)):
            if self.indexes[ix].table != self.docs[doc].table:
                continue
            var key = self._index_key(ix, doc)
            var pos = self._lower_bound(ix, key)
            _ = self.indexes[ix].entries.pop(pos)

    # ---- writes ----
    def insert(mut self, table: String, names: List[String], vals: List[Int]) -> Int:
        var ks = List[Int]()
        for n in names:
            ks.append(self.arena.string(n))
        var obj = self.arena.object(ks, vals)
        self.clock += 1
        self.docs.append(Doc(table, obj, self.clock))
        var id = len(self.docs) - 1
        self._index_add(id)
        self.undo.append(Undo(0, id, -1))
        return id

    def delete(mut self, doc: Int):
        self._index_remove(doc)
        self.docs[doc].alive = False
        self.undo.append(Undo(1, doc, -1))

    def patch(mut self, doc: Int, name: String, value: Int):
        """Set a field; value == -1 removes it (Convex `patch(field: undefined)`)."""
        var old = self.docs[doc].obj
        var base = self.arena.nodes[old].start
        var ks = List[Int]()
        var vs = List[Int]()
        var nb = name.as_bytes()
        for j in range(self.arena.nodes[old].count):
            var kid = self.arena.kids[base + 2 * j]
            ref kn = self.arena.nodes[kid]
            var same = kn.count == len(nb)
            if same:
                for t in range(kn.count):
                    if self.arena.blob[kn.start + t] != nb[t]:
                        same = False
                        break
            if not same:
                ks.append(kid)
                vs.append(self.arena.kids[base + 2 * j + 1])
        if value >= 0:
            ks.append(self.arena.string(name))
            vs.append(value)
        self._index_remove(doc)
        self.docs[doc].obj = self.arena.object(ks, vs)
        self._index_add(doc)
        self.undo.append(Undo(2, doc, old))

    # ---- transactions ----
    def begin(mut self):
        self.undo = List[Undo]()

    def rollback(mut self):
        var j = len(self.undo) - 1
        while j >= 0:
            var u = self.undo[j].copy()
            if u.kind == 0:
                self._index_remove(u.doc)
                self.docs[u.doc].alive = False
            elif u.kind == 1:
                self.docs[u.doc].alive = True
                self._index_add(u.doc)
            else:
                self._index_remove(u.doc)
                self.docs[u.doc].obj = u.old_obj
                self._index_add(u.doc)
            j -= 1
        self.undo = List[Undo]()

    # ---- reads ----
    def scan(
        self, ix: Int, eq: List[Int],
        has_lo: Bool, lo: Int, lo_incl: Bool,
        has_hi: Bool, hi: Int, hi_incl: Bool,
        desc: Bool, take: Int,
    ) -> List[Int]:
        var prefix = List[UInt8]()
        for v in eq:
            encode(self.arena, v, prefix)

        var lower = prefix.copy()
        if has_lo:
            var base = prefix.copy()
            encode(self.arena, lo, base)
            if lo_incl:
                lower = base^
            else:
                var after = List[UInt8]()
                _ = prefix_end(base, after)
                lower = after^

        var upper = List[UInt8]()
        var has_upper: Bool
        if has_hi:
            var base = prefix.copy()
            encode(self.arena, hi, base)
            if hi_incl:
                has_upper = prefix_end(base, upper)
            else:
                upper = base^
                has_upper = True
        else:
            has_upper = prefix_end(prefix, upper)

        var out = List[Int]()
        var n = len(self.indexes[ix].entries)
        if not desc:
            var pos = self._lower_bound(ix, lower)
            while pos < n and len(out) < take:
                ref e = self.indexes[ix].entries[pos]
                if has_upper and bytes_cmp(e.key, upper) >= 0:
                    break
                out.append(e.doc)
                pos += 1
        else:
            var pos = self._lower_bound(ix, upper) if has_upper else n
            pos -= 1
            while pos >= 0 and len(out) < take:
                ref e = self.indexes[ix].entries[pos]
                if bytes_cmp(e.key, lower) < 0:
                    break
                out.append(e.doc)
                pos -= 1
        return out^
