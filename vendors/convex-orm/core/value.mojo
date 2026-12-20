"""Convex value model, cross-type ordering and order-preserving key codec.

Verified against a live Convex backend (see ../PROBE-RESULTS.md):
  absent < null < int64 < float64 < false < true < string < bytes < array < object
  floats: IEEE total order with -0.0 < +0.0 and NaN above +inf (positive NaN only)
  strings: UTF-8 byte order (not UTF-16 code units)
  objects: sorted (key, value) pairs, shorter prefix first, field order irrelevant
Still unprobed: negative NaN / NaN payloads, invalid-UTF-8 strings, bytes vs string edge cases.

Values live in a flat arena and are referenced by integer id, which avoids a
recursive struct and matches the IR design (IR.md section 3).
"""
from std.memory import bitcast

comptime ABSENT = 0
comptime NULL = 1
comptime INT64 = 2
comptime FLOAT64 = 3
comptime BOOL = 4
comptime STRING = 5
comptime BYTES = 6
comptime ARRAY = 7
comptime OBJECT = 8


struct Node(Copyable, Movable):
    var tag: Int
    var i: Int64      # int64 value, or 0/1 for bool
    var f: Float64
    var start: Int    # blob offset (string/bytes) or child offset (array/object)
    var count: Int    # blob length, or child count (object: 2 entries per field)

    def __init__(out self, tag: Int, i: Int64 = 0, f: Float64 = 0.0, start: Int = 0, count: Int = 0):
        self.tag = tag
        self.i = i
        self.f = f
        self.start = start
        self.count = count


struct Arena(Movable):
    var nodes: List[Node]
    var kids: List[Int]
    var blob: List[UInt8]

    def __init__(out self):
        self.nodes = List[Node]()
        self.kids = List[Int]()
        self.blob = List[UInt8]()

    def _push(mut self, var n: Node) -> Int:
        self.nodes.append(n^)
        return len(self.nodes) - 1

    def absent(mut self) -> Int:
        return self._push(Node(ABSENT))

    def null(mut self) -> Int:
        return self._push(Node(NULL))

    def int64(mut self, v: Int64) -> Int:
        return self._push(Node(INT64, i=v))

    def float64(mut self, v: Float64) -> Int:
        return self._push(Node(FLOAT64, f=v))

    def boolean(mut self, v: Bool) -> Int:
        return self._push(Node(BOOL, i=Int64(1) if v else Int64(0)))

    def _raw(mut self, tag: Int, data: List[UInt8]) -> Int:
        var start = len(self.blob)
        for b in data:
            self.blob.append(b)
        return self._push(Node(tag, start=start, count=len(data)))

    def string(mut self, s: String) -> Int:
        var data = List[UInt8]()
        for b in s.as_bytes():
            data.append(b)
        return self._raw(STRING, data)

    def bytes(mut self, data: List[UInt8]) -> Int:
        return self._raw(BYTES, data)

    def array(mut self, items: List[Int]) -> Int:
        var start = len(self.kids)
        for x in items:
            self.kids.append(x)
        return self._push(Node(ARRAY, start=start, count=len(items)))

    def object(mut self, keys: List[Int], vals: List[Int]) -> Int:
        """keys are string-node ids; vals are value-node ids."""
        var start = len(self.kids)
        for j in range(len(keys)):
            self.kids.append(keys[j])
            self.kids.append(vals[j])
        return self._push(Node(OBJECT, start=start, count=len(keys)))

    # ---- byte-range helpers ----
    def _blob_cmp(self, a: Int, b: Int) -> Int:
        var na = self.nodes[a].count
        var nb = self.nodes[b].count
        var sa = self.nodes[a].start
        var sb = self.nodes[b].start
        var n = na if na < nb else nb
        for j in range(n):
            var x = self.blob[sa + j]
            var y = self.blob[sb + j]
            if x != y:
                return -1 if x < y else 1
        if na == nb:
            return 0
        return -1 if na < nb else 1

    def _sorted_fields(self, obj: Int) -> List[Int]:
        """Indices 0..count-1 of an object's fields ordered by key bytes."""
        var n = self.nodes[obj].count
        var order = List[Int]()
        for j in range(n):
            order.append(j)
        var base = self.nodes[obj].start
        # insertion sort (objects are small)
        for j in range(1, n):
            var cur = order[j]
            var k = j - 1
            while k >= 0 and self._blob_cmp(self.kids[base + 2 * order[k]], self.kids[base + 2 * cur]) > 0:
                order[k + 1] = order[k]
                k -= 1
            order[k + 1] = cur
        return order^


def _ord_f64(f: Float64) -> UInt64:
    """Total-order bit pattern for floats: negatives flipped, positives sign-set.
    Every NaN is canonicalised to the positive quiet NaN first: x86 hardware makes 0.0/0.0 a *negative* NaN, which
    would otherwise sort below -inf, while Convex (JS) has a single NaN that sorts above everything."""
    if f != f:
        return (UInt64(0x7FF8000000000000)) | (UInt64(1) << 63)
    var bits = bitcast[DType.uint64, 1](SIMD[DType.float64, 1](f))[0]
    if bits >> 63 == 1:
        return ~bits
    return bits | (UInt64(1) << 63)


def compare(arena: Arena, a: Int, b: Int) -> Int:
    var ta = arena.nodes[a].tag
    var tb = arena.nodes[b].tag
    if ta != tb:
        return -1 if ta < tb else 1
    if ta == ABSENT or ta == NULL:
        return 0
    if ta == INT64 or ta == BOOL:
        var x = arena.nodes[a].i
        var y = arena.nodes[b].i
        return 0 if x == y else (-1 if x < y else 1)
    if ta == FLOAT64:
        var x = _ord_f64(arena.nodes[a].f)
        var y = _ord_f64(arena.nodes[b].f)
        return 0 if x == y else (-1 if x < y else 1)
    if ta == STRING or ta == BYTES:
        return arena._blob_cmp(a, b)
    if ta == ARRAY:
        var na = arena.nodes[a].count
        var nb = arena.nodes[b].count
        var n = na if na < nb else nb
        for j in range(n):
            var c = compare(arena, arena.kids[arena.nodes[a].start + j], arena.kids[arena.nodes[b].start + j])
            if c != 0:
                return c
        return 0 if na == nb else (-1 if na < nb else 1)
    # OBJECT: compare sorted (key, value) pairs lexicographically
    var oa = arena._sorted_fields(a)
    var ob = arena._sorted_fields(b)
    var n = len(oa) if len(oa) < len(ob) else len(ob)
    var ba = arena.nodes[a].start
    var bb = arena.nodes[b].start
    for j in range(n):
        var c = arena._blob_cmp(arena.kids[ba + 2 * oa[j]], arena.kids[bb + 2 * ob[j]])
        if c != 0:
            return c
        c = compare(arena, arena.kids[ba + 2 * oa[j] + 1], arena.kids[bb + 2 * ob[j] + 1])
        if c != 0:
            return c
    return 0 if len(oa) == len(ob) else (-1 if len(oa) < len(ob) else 1)


# ---- order-preserving key codec ----
# Tag byte = 0x10 + kind so that the 0x00 terminator sorts below every tag.
# Strings/bytes: 0x00 is escaped as 0x00 0xFF and the value ends with 0x00 0x00.

def _put_u64(mut out: List[UInt8], v: UInt64):
    for s in range(7, -1, -1):
        out.append(UInt8((v >> UInt64(8 * s)) & 0xFF))


def _put_escaped(arena: Arena, id: Int, mut out: List[UInt8]):
    var start = arena.nodes[id].start
    for j in range(arena.nodes[id].count):
        var b = arena.blob[start + j]
        out.append(b)
        if b == 0:
            out.append(0xFF)
    out.append(0)
    out.append(0)


def encode(arena: Arena, id: Int, mut out: List[UInt8]):
    var tag = arena.nodes[id].tag
    out.append(UInt8(0x10 + tag))
    if tag == ABSENT or tag == NULL:
        return
    if tag == INT64:
        _put_u64(out, UInt64(arena.nodes[id].i) ^ (UInt64(1) << 63))
    elif tag == BOOL:
        out.append(UInt8(arena.nodes[id].i))
    elif tag == FLOAT64:
        _put_u64(out, _ord_f64(arena.nodes[id].f))
    elif tag == STRING or tag == BYTES:
        _put_escaped(arena, id, out)
    elif tag == ARRAY:
        for j in range(arena.nodes[id].count):
            encode(arena, arena.kids[arena.nodes[id].start + j], out)
        out.append(0)
    else:
        var base = arena.nodes[id].start
        for j in arena._sorted_fields(id):
            _put_escaped(arena, arena.kids[base + 2 * j], out)
            encode(arena, arena.kids[base + 2 * j + 1], out)
        out.append(0)


def bytes_cmp(a: List[UInt8], b: List[UInt8]) -> Int:
    var n = len(a) if len(a) < len(b) else len(b)
    for j in range(n):
        if a[j] != b[j]:
            return -1 if a[j] < b[j] else 1
    return 0 if len(a) == len(b) else (-1 if len(a) < len(b) else 1)
