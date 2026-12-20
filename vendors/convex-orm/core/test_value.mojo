from value import *
from std.math import inf, nan
from std.collections import Optional


def check(cond: Bool, msg: String) raises:
    if not cond:
        raise Error("FAIL: " + msg)


def utf8(mut a: Arena, n: Int, b0: Int, b1: Int = 0, b2: Int = 0, b3: Int = 0) -> Int:
    var d = List[UInt8]()
    d.append(UInt8(b0))
    if n > 1:
        d.append(UInt8(b1))
    if n > 2:
        d.append(UInt8(b2))
    if n > 3:
        d.append(UInt8(b3))
    return a._raw(STRING, d)


def obj1(mut a: Arena, key: String, v: Int64, empty: Bool) -> Int:
    var ks = List[Int](); var vs = List[Int]()
    if not empty:
        ks.append(a.string(key)); vs.append(a.float64(Float64(v)))
    return a.object(ks, vs)


def obj2(mut a: Arena, k1: String, v1: Int64, k2: String, v2: Int64) -> Int:
    var ks = List[Int](); var vs = List[Int]()
    ks.append(a.string(k1)); vs.append(a.float64(Float64(v1)))
    ks.append(a.string(k2)); vs.append(a.float64(Float64(v2)))
    return a.object(ks, vs)


def obj_null(mut a: Arena, key: String) -> Int:
    var ks = List[Int](); var vs = List[Int]()
    ks.append(a.string(key)); vs.append(a.null())
    return a.object(ks, vs)


def obj_arr(mut a: Arena, key: String) -> Int:
    var ks = List[Int](); var vs = List[Int]()
    var one = List[Int]()
    one.append(a.float64(1.0))
    ks.append(a.string(key)); vs.append(a.array(one))
    return a.object(ks, vs)


def check_chain(a: Arena, ids: List[Int], msg: String) raises:
    for j in range(len(ids) - 1):
        check(compare(a, ids[j], ids[j + 1]) < 0, msg + " (compare, step " + String(j) + ")")
        var x = List[UInt8](); var y = List[UInt8]()
        encode(a, ids[j], x); encode(a, ids[j + 1], y)
        check(bytes_cmp(x, y) < 0, msg + " (encode, step " + String(j) + ")")


def main() raises:
    var a = Arena()
    # 1. Cross-type order observed on a live Convex backend (PROBE-RESULTS.md).
    var ids = List[Int]()
    ids.append(a.absent())
    ids.append(a.null())
    ids.append(a.int64(7))
    ids.append(a.float64(1.5))
    ids.append(a.boolean(False))
    ids.append(a.boolean(True))
    ids.append(a.string("hello"))
    var raw = List[UInt8]()
    raw.append(1)
    raw.append(2)
    ids.append(a.bytes(raw))
    var one = List[Int]()
    one.append(a.int64(1))
    ids.append(a.array(one))
    var ok = List[Int]()
    ok.append(a.string("a"))
    var ov = List[Int]()
    ov.append(a.int64(1))
    ids.append(a.object(ok, ov))
    for j in range(len(ids) - 1):
        check(compare(a, ids[j], ids[j + 1]) < 0, "cross-type order at " + String(j))
        var ka = List[UInt8]()
        var kb = List[UInt8]()
        encode(a, ids[j], ka)
        encode(a, ids[j + 1], kb)
        check(bytes_cmp(ka, kb) < 0, "cross-type key order at " + String(j))

    # 2. int64 and float64 are distinct, not numerically merged: int64 7 < float64 -1e300.
    check(compare(a, a.int64(7), a.float64(-1.0e300)) < 0, "int64 sorts before all float64")
    check(compare(a, a.int64(7), a.float64(7.0)) != 0, "7n != 7.0")

    # 3. Within-type order and codec agreement on a mixed set.
    var vals = List[Int]()
    vals.append(a.int64(-5)); vals.append(a.int64(0)); vals.append(a.int64(5))
    vals.append(a.int64(-9223372036854775807 - 1)); vals.append(a.int64(9223372036854775807))
    vals.append(a.float64(-1.0e300)); vals.append(a.float64(-1.5)); vals.append(a.float64(0.0))
    vals.append(a.float64(1.5)); vals.append(a.float64(1.0e300))
    vals.append(a.string("")); vals.append(a.string("a")); vals.append(a.string("ab")); vals.append(a.string("b"))
    var z = List[UInt8]()
    z.append(0)
    vals.append(a.bytes(z))
    var z2 = List[UInt8]()
    z2.append(0); z2.append(1)
    vals.append(a.bytes(z2))
    var emp = List[Int]()
    vals.append(a.array(emp))
    var x1 = List[Int]()
    x1.append(a.int64(1))
    vals.append(a.array(x1))
    var x2 = List[Int]()
    x2.append(a.int64(1)); x2.append(a.null())
    vals.append(a.array(x2))
    var checked = 0
    for i in range(len(vals)):
        for j in range(len(vals)):
            var ka = List[UInt8]()
            var kb = List[UInt8]()
            encode(a, vals[i], ka)
            encode(a, vals[j], kb)
            check(compare(a, vals[i], vals[j]) == bytes_cmp(ka, kb), "codec != compare for pair " + String(i) + "," + String(j))
            checked += 1
    print("pairs checked:", checked)

    # 4. Object key order independence: {a:1,b:2} == {b:2,a:1}
    var k1 = List[Int](); var v1 = List[Int]()
    k1.append(a.string("a")); v1.append(a.int64(1)); k1.append(a.string("b")); v1.append(a.int64(2))
    var k2 = List[Int](); var v2 = List[Int]()
    k2.append(a.string("b")); v2.append(a.int64(2)); k2.append(a.string("a")); v2.append(a.int64(1))
    var o1 = a.object(k1, v1)
    var o2 = a.object(k2, v2)
    check(compare(a, o1, o2) == 0, "object field order is irrelevant")
    var e1 = List[UInt8](); var e2 = List[UInt8]()
    encode(a, o1, e1); encode(a, o2, e2)
    check(bytes_cmp(e1, e2) == 0, "object encoding is canonical")

    # 5. Golden orders measured on live Convex (PROBE-RESULTS.md, "second probe").
    var fl = List[Int]()
    fl.append(a.float64(-inf[DType.float64]())); fl.append(a.float64(-1.5)); fl.append(a.float64(-5e-324))
    fl.append(a.float64(-0.0)); fl.append(a.float64(0.0)); fl.append(a.float64(5e-324))
    fl.append(a.float64(1.5)); fl.append(a.float64(1e308)); fl.append(a.float64(inf[DType.float64]()))
    fl.append(a.float64(nan[DType.float64]()))
    check_chain(a, fl, "float order: -inf < ... < -0.0 < +0.0 < ... < +inf < NaN")

    var st = List[Int]()
    st.append(a.string("")); st.append(utf8(a, 1, 0x00)); st.append(a.string("A")); st.append(a.string("B"))
    st.append(a.string("Z")); st.append(a.string("a")); st.append(a.string("ab")); st.append(a.string("b"))
    st.append(a.string("z"))
    st.append(utf8(a, 2, 0xC3, 0xA9))             # U+00E9
    st.append(utf8(a, 3, 0xEE, 0x80, 0x80))       # U+E000
    st.append(utf8(a, 3, 0xEF, 0xBF, 0xBF))       # U+FFFF
    st.append(utf8(a, 4, 0xF0, 0x9F, 0x98, 0x80)) # U+1F600 (UTF-16 order would put this before U+E000)
    check_chain(a, st, "string order is UTF-8 byte order")

    var obs = List[Int]()
    obs.append(obj1(a, "", 0, True))                       # {}
    obs.append(obj_null(a, "a"))                           # {a:null}
    obs.append(obj1(a, "a", 1, False))                     # {a:1}
    obs.append(obj2(a, "a", 1, "b", 0))                    # {a:1,b:0}
    obs.append(obj2(a, "a", 1, "b", 2))                    # {a:1,b:2}
    obs.append(obj1(a, "a", 2, False))                     # {a:2}
    obs.append(obj_arr(a, "a"))                            # {a:[1]}
    obs.append(obj1(a, "aa", 0, False))                    # {aa:0}
    obs.append(obj1(a, "b", 0, False))                     # {b:0}
    check_chain(a, obs, "object order: sorted (key, value) pairs, shorter prefix first")
    print("GOLDEN PASS")
    print("ALL PASS")
