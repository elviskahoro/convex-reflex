from value import *
from store import *


def check(cond: Bool, msg: String) raises:
    if not cond:
        raise Error("FAIL: " + msg)


def same(got: List[Int], want: List[Int], msg: String) raises:
    var ok = len(got) == len(want)
    if ok:
        for j in range(len(got)):
            if got[j] != want[j]:
                ok = False
    if not ok:
        var g = String("[")
        for x in got:
            g += String(x) + ","
        var w = String("[")
        for x in want:
            w += String(x) + ","
        raise Error("FAIL: " + msg + " got " + g + "] want " + w + "]")


def names(*n: String) -> List[String]:
    var out = List[String]()
    for x in n:
        out.append(x)
    return out^


def ids(*n: Int) -> List[Int]:
    var out = List[Int]()
    for x in n:
        out.append(x)
    return out^


def main() raises:
    var s = Store()
    var by_a = s.add_index("by_a", "opt", names("a"))
    var by_t = s.add_index("by_t", "opt", names("t"))

    # The 4 documents from the live probe (PROBE-RESULTS.md, "first probe").
    var null_v = s.arena.null()
    var all_absent = s.insert("opt", names("k", "n"), ids(s.arena.string("all_absent"), null_v))
    var t_null = s.insert("opt", names("k", "n", "t"), ids(s.arena.string("t_null"), null_v, null_v))
    var vals = s.insert("opt", names("k", "n", "a", "t"), ids(s.arena.string("vals"), s.arena.float64(5.0), s.arena.float64(1.0), s.arena.float64(2.0)))
    var a_zero = s.insert("opt", names("k", "n", "a"), ids(s.arena.string("a_zero"), null_v, s.arena.float64(0.0)))

    var none = List[Int]()
    var BIG = 1000
    # Full scans, observed on live Convex.
    same(s.scan(by_a, none, False, 0, False, False, 0, False, False, BIG), ids(all_absent, t_null, a_zero, vals), "by_a order")
    same(s.scan(by_t, none, False, 0, False, False, 0, False, False, BIG), ids(all_absent, a_zero, t_null, vals), "by_t order")
    # eq(undefined) / eq(null)
    var absent = s.absent_id
    same(s.scan(by_a, ids(absent), False, 0, False, False, 0, False, False, BIG), ids(all_absent, t_null), "eq(a, undefined)")
    same(s.scan(by_t, ids(absent), False, 0, False, False, 0, False, False, BIG), ids(all_absent, a_zero), "eq(t, undefined)")
    same(s.scan(by_t, ids(null_v), False, 0, False, False, 0, False, False, BIG), ids(t_null), "eq(t, null)")
    same(s.scan(by_a, ids(null_v), False, 0, False, False, 0, False, False, BIG), ids(), "eq(a, null) is empty")

    # Ranges, desc, take.
    var zero = s.arena.float64(0.0)
    same(s.scan(by_a, none, True, zero, True, False, 0, False, False, BIG), ids(a_zero, vals), "a >= 0")
    same(s.scan(by_a, none, True, zero, False, False, 0, False, False, BIG), ids(vals), "a > 0")
    var one = s.arena.float64(1.0)
    same(s.scan(by_a, none, False, 0, False, True, one, False, False, BIG), ids(all_absent, t_null, a_zero), "a < 1 includes absent (absent sorts lowest)")
    same(s.scan(by_a, none, False, 0, False, True, one, True, False, BIG), ids(all_absent, t_null, a_zero, vals), "a <= 1")
    same(s.scan(by_a, none, False, 0, False, False, 0, False, True, 2), ids(vals, a_zero), "desc take 2")
    same(s.scan(by_a, none, True, zero, True, True, one, True, True, BIG), ids(vals, a_zero), "0 <= a <= 1 desc")

    # patch(t: undefined) removes the field: t_null now indexed as absent, ties by creation order.
    s.patch(t_null, "t", -1)
    same(s.scan(by_t, ids(absent), False, 0, False, False, 0, False, False, BIG), ids(all_absent, t_null, a_zero), "after patch t=undefined")
    same(s.scan(by_t, ids(null_v), False, 0, False, False, 0, False, False, BIG), ids(), "no nulls left in t")
    # patch(a: 5) moves a doc inside the index.
    s.patch(all_absent, "a", s.arena.float64(5.0))
    same(s.scan(by_a, none, False, 0, False, False, 0, False, True, 1), ids(all_absent), "patched doc is now the max")
    # delete drops index entries.
    s.delete(vals)
    same(s.scan(by_a, none, False, 0, False, False, 0, False, False, BIG), ids(t_null, a_zero, all_absent), "after delete")

    # Compound index: eq prefix + range on the next field (e.g. by_owner_done / owner, pos).
    var by_owner = s.add_index("by_owner_pos", "card", names("owner", "pos"))
    var o1 = s.arena.string("alice")
    var o2 = s.arena.string("bob")
    var c1 = s.insert("card", names("owner", "pos"), ids(o1, s.arena.float64(1.0)))
    var c2 = s.insert("card", names("owner", "pos"), ids(o1, s.arena.float64(3.0)))
    var c3 = s.insert("card", names("owner", "pos"), ids(o2, s.arena.float64(2.0)))
    var c4 = s.insert("card", names("owner", "pos"), ids(o1, s.arena.float64(2.0)))
    same(s.scan(by_owner, ids(o1), False, 0, False, False, 0, False, False, BIG), ids(c1, c4, c2), "eq(owner=alice) ordered by pos")
    same(s.scan(by_owner, ids(o2), False, 0, False, False, 0, False, False, BIG), ids(c3), "eq(owner=bob)")
    var two = s.arena.float64(2.0)
    same(s.scan(by_owner, ids(o1), True, two, False, False, 0, False, False, BIG), ids(c2), "alice pos > 2")
    same(s.scan(by_owner, ids(o1), False, 0, False, True, two, False, True, BIG), ids(c1), "alice pos < 2 desc")
    print("STORE PASS")
