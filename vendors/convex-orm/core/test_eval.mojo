from value import *
from store import *
from eval import *


def check(cond: Bool, msg: String) raises:
    if not cond:
        raise Error("FAIL: " + msg)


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


def num(st: Store, doc: Int, field: String) -> Float64:
    return st.arena.nodes[st.field(doc, field)].f


def main() raises:
    var st = Store()
    var none = List[Int]()

    # Items table: stock counter.
    var item = st.insert("item", names("stock"), ids(st.arena.float64(5.0)))
    var item_id = st.arena.int64(Int64(item))

    # 1. Inventory decrement with guard (EXPRESSIVENESS.md #3):
    #   i = get(Item, id); require(i.stock >= qty, "out_of_stock"); patch(i, stock=i.stock - qty)
    var p = Prog()
    var e_id = p.e(E_ARG, name="id")
    var e_qty = p.e(E_ARG, name="qty")
    p.s(S_GET, slot=0, e=e_id, name="item")
    var e_stock = p.e(E_FIELD, a=0, name="stock")
    var e_ok = p.e(E_GE, a=e_stock, b=e_qty)
    p.s(S_REQUIRE, e=e_ok, name="out_of_stock")
    var e_new = p.e(E_SUB, a=e_stock, b=e_qty)
    p.s(S_PATCH, slot=0, e=e_new, name="stock")
    p.s(S_RETURN, e=e_new)
    var an = names("id", "qty")

    var r = run(st, p, 1, an, ids(item_id, st.arena.float64(2.0)))
    check(st.arena.nodes[r].f == 3.0 and num(st, item, "stock") == 3.0, "decrement 5 -> 3")
    var failed = False
    try:
        _ = run(st, p, 1, an, ids(item_id, st.arena.float64(10.0)))
    except e:
        failed = String(e) == "require:out_of_stock"
    check(failed, "guard fails with typed error")
    check(num(st, item, "stock") == 3.0, "failed program changed nothing")

    # 2. Transfer (EXPRESSIVENESS.md #4): second require fails after the first patch -> full rollback.
    var a = st.insert("acct", names("bal"), ids(st.arena.float64(100.0)))
    var b = st.insert("acct", names("bal"), ids(st.arena.float64(0.0)))
    var t = Prog()
    var from_id = t.e(E_ARG, name="from")
    var to_id = t.e(E_ARG, name="to")
    var amt = t.e(E_ARG, name="amt")
    t.s(S_GET, slot=0, e=from_id, name="acct")
    t.s(S_GET, slot=1, e=to_id, name="acct")
    var from_bal = t.e(E_FIELD, a=0, name="bal")
    var to_bal = t.e(E_FIELD, a=1, name="bal")
    var new_from = t.e(E_SUB, a=from_bal, b=amt)
    t.s(S_PATCH, slot=0, e=new_from, name="bal")
    var new_to = t.e(E_ADD, a=to_bal, b=amt)
    t.s(S_PATCH, slot=1, e=new_to, name="bal")
    # `get` returns a snapshot, so the check must use the computed value, not a re-read field.
    var nonneg = t.e(E_GE, a=new_from, b=t.e(E_LIT, a=st.arena.float64(0.0)))
    t.s(S_REQUIRE, e=nonneg, name="overdraft")
    var tn = names("from", "to", "amt")
    _ = run(st, t, 2, tn, ids(st.arena.int64(Int64(a)), st.arena.int64(Int64(b)), st.arena.float64(30.0)))
    check(num(st, a, "bal") == 70.0 and num(st, b, "bal") == 30.0, "transfer ok")
    var overdraft = False
    try:
        _ = run(st, t, 2, tn, ids(st.arena.int64(Int64(a)), st.arena.int64(Int64(b)), st.arena.float64(500.0)))
    except e:
        overdraft = String(e) == "require:overdraft"
    check(overdraft, "overdraft detected after both patches")
    check(num(st, a, "bal") == 70.0 and num(st, b, "bal") == 30.0, "overdraft rolled back both patches")

    # 3. Toggle with optional field + insert + delete in one program, then rollback of insert/delete.
    var by_done = st.add_index("by_done", "task", names("done"))
    var task = st.insert("task", names("text"), ids(st.arena.string("x")))   # done absent
    var q = Prog()
    var tid = q.e(E_ARG, name="id")
    q.s(S_GET, slot=0, e=tid, name="task")
    var done = q.e(E_FIELD, a=0, name="done")
    var is_done = q.e(E_COALESCE, a=done, b=q.e(E_LIT, a=st.arena.boolean(False)))
    var flipped = q.e(E_NOT, a=is_done)
    q.s(S_PATCH, slot=0, e=flipped, name="done")
    q.s(S_RETURN, e=flipped)   # returns the new value; a re-read of the snapshot would be stale
    var qn = names("id")
    var tv = st.arena.int64(Int64(task))
    var r1 = run(st, q, 1, qn, ids(tv))
    check(st.arena.nodes[r1].i == 1, "toggle absent -> true")
    var r2 = run(st, q, 1, qn, ids(tv))
    check(st.arena.nodes[r2].i == 0, "toggle true -> false")
    var cnt = st.scan(by_done, ids(st.arena.boolean(False)), False, 0, False, False, 0, False, False, 10)
    check(len(cnt) == 1 and cnt[0] == task, "index follows patches")

    # 4. Insert then fail: insert must be rolled back and leave no index entry.
    var w = Prog()
    var tw = w.e(E_LIT, a=st.arena.string("ghost"))
    var nm = names("text")
    var ex = ids(tw)
    w.s_fields(S_INSERT, 0, "task", nm, ex)
    w.s(S_REQUIRE, e=w.e(E_LIT, a=st.arena.boolean(False)), name="boom")
    var before = len(st.scan(by_done, none, False, 0, False, False, 0, False, False, 100))
    var boom = False
    try:
        _ = run(st, w, 1, List[String](), List[Int]())
    except e:
        boom = String(e) == "require:boom"
    check(boom, "boom raised")
    check(len(st.scan(by_done, none, False, 0, False, False, 0, False, False, 100)) == before, "insert rolled back from index")

    # 5. Bulk update with foreach over a bounded read (EXPRESSIVENESS.md #11):
    #    for t in read(task by_owner eq owner take 3): patch(t, rank = i)
    var by_owner = st.add_index("task_by_owner", "task", names("owner"))
    var me = st.arena.string("me")
    var other = st.arena.string("other")
    var t1 = st.insert("task", names("owner"), ids(me))
    var t2 = st.insert("task", names("owner"), ids(me))
    var t3 = st.insert("task", names("owner"), ids(other))
    var t4 = st.insert("task", names("owner"), ids(me))
    var f = Prog()
    f.s_read(0, by_owner, ids(f.e(E_ARG, name="owner")), -1, -1, 0, 3)
    var body_start = len(f.st) + 1               # the foreach statement itself comes first
    f.s_foreach(0, 1, 2, body_start, body_start + 1)
    f.s(S_PATCH, slot=1, e=f.e(E_VAR, a=2), name="rank")
    var owner_arg = names("owner")
    _ = run(st, f, 3, owner_arg, ids(me), top_end=2)
    check(num(st, t1, "rank") == 0.0 and num(st, t2, "rank") == 1.0 and num(st, t4, "rank") == 2.0, "foreach assigns loop index in index order")
    check(st.field(t3, "rank") == -1, "other owner untouched")

    # 6. Foreach is atomic: a failing require inside the loop rolls back earlier iterations.
    var g = Prog()
    g.s_read(0, by_owner, ids(g.e(E_ARG, name="owner")), -1, -1, 0, 10)
    var g_body = len(g.st) + 1
    g.s_foreach(0, 1, 2, g_body, g_body + 2)
    g.s(S_PATCH, slot=1, e=g.e(E_LIT, a=st.arena.float64(99.0)), name="rank")
    g.s(S_REQUIRE, e=g.e(E_LT, a=g.e(E_VAR, a=2), b=g.e(E_LIT, a=st.arena.float64(2.0))), name="too_many")
    var failed2 = False
    try:
        _ = run(st, g, 3, owner_arg, ids(me), top_end=2)
    except e:
        failed2 = String(e) == "require:too_many"
    check(failed2, "loop body error surfaces")
    check(num(st, t1, "rank") == 0.0 and num(st, t2, "rank") == 1.0, "earlier iterations rolled back")

    # 7. Snapshot semantics: reads taken before a write do not see it.
    var h = Prog()
    h.s(S_GET, slot=0, e=h.e(E_ARG, name="id"), name="item")
    h.s(S_PATCH, slot=0, e=h.e(E_LIT, a=st.arena.float64(1000.0)), name="stock")
    h.s(S_RETURN, e=h.e(E_FIELD, a=0, name="stock"))
    var hr = run(st, h, 1, names("id"), ids(item_id))
    check(st.arena.nodes[hr].f == 3.0 and num(st, item, "stock") == 1000.0, "get returns a snapshot; write is visible only after")

    # 8. upsert / get_or_insert by unique key (EXPRESSIVENESS.md #7, #8) and has_more.
    var by_email = st.add_index("user_by_email", "user", names("email"))
    var u = Prog()
    var email = u.e(E_ARG, name="email")
    var visits = u.e(E_ARG, name="visits")
    u.s_upsert(S_UPSERT, 0, "user", by_email, ids(email), names("email", "visits"), ids(email, visits))
    var un = names("email", "visits")
    var em = st.arena.string("a@x.com")
    _ = run(st, u, 1, un, ids(em, st.arena.float64(1.0)))
    _ = run(st, u, 1, un, ids(em, st.arena.float64(2.0)))
    var users = st.scan(by_email, none, False, 0, False, False, 0, False, False, 10)
    check(len(users) == 1 and num(st, users[0], "visits") == 2.0, "upsert inserts then patches, one row")
    var g2 = Prog()
    g2.s_upsert(S_GET_OR_INSERT, 0, "user", by_email, ids(g2.e(E_ARG, name="email")), names("email", "visits"), ids(g2.e(E_ARG, name="email"), g2.e(E_LIT, a=st.arena.float64(0.0))))
    _ = run(st, g2, 1, names("email"), ids(em))
    check(num(st, users[0], "visits") == 2.0 and len(st.scan(by_email, none, False, 0, False, False, 0, False, False, 10)) == 1, "get_or_insert leaves existing row alone")
    _ = run(st, g2, 1, names("email"), ids(st.arena.string("b@x.com")))
    check(len(st.scan(by_email, none, False, 0, False, False, 0, False, False, 10)) == 2, "get_or_insert inserts a new key")

    var hm = Prog()
    hm.s_read(0, by_owner, ids(hm.e(E_ARG, name="owner")), -1, -1, 0, 2)   # "me" has 3 tasks, take 2
    hm.s(S_RETURN, e=hm.e(E_HAS_MORE, a=0))
    var more = run(st, hm, 1, owner_arg, ids(me))
    check(st.arena.nodes[more].i == 1, "has_more when read hits take")
    var hm2 = Prog()
    hm2.s_read(0, by_owner, ids(hm2.e(E_ARG, name="owner")), -1, -1, 0, 3)
    hm2.s(S_RETURN, e=hm2.e(E_HAS_MORE, a=0))
    var more2 = run(st, hm2, 1, owner_arg, ids(me))
    check(st.arena.nodes[more2].i == 0, "no has_more when exactly take rows exist")

    # 9. Residual filter (GH79): take scans first, filter drops rows, has_more tracks the scan.
    var rf_owner = st.arena.string("rfme")
    var rd1 = st.insert("task", names("owner", "done"), ids(rf_owner, st.arena.boolean(False)))
    var rd2 = st.insert("task", names("owner", "done"), ids(rf_owner, st.arena.boolean(True)))
    var rd3 = st.insert("task", names("owner", "done"), ids(rf_owner, st.arena.boolean(False)))
    var rf = Prog()
    var filt = rf.e(E_EQ, a=rf.e(E_FIELD, a=2, name="done"), b=rf.e(E_LIT, a=st.arena.boolean(False)))
    rf.s_read(0, by_owner, ids(rf.e(E_ARG, name="owner")), -1, -1, 0, 2, filt, 2)
    var rf_body = len(rf.st) + 1
    rf.s_foreach(0, 1, -1, rf_body, rf_body + 1)
    rf.s(S_PATCH, slot=1, e=rf.e(E_LIT, a=st.arena.float64(1.0)), name="flag")
    _ = run(st, rf, 3, owner_arg, ids(rf_owner), top_end=2)
    check(num(st, rd1, "flag") == 1.0, "residual filter keeps matching scanned row")
    check(st.field(rd2, "flag") == -1, "residual filter drops non-matching scanned row")
    check(st.field(rd3, "flag") == -1, "take bounds scan before filter")
    var rf2 = Prog()
    var filt2 = rf2.e(E_EQ, a=rf2.e(E_FIELD, a=2, name="done"), b=rf2.e(E_LIT, a=st.arena.boolean(False)))
    rf2.s_read(0, by_owner, ids(rf2.e(E_ARG, name="owner")), -1, -1, 0, 2, filt2, 2)
    rf2.s(S_RETURN, e=rf2.e(E_HAS_MORE, a=0))
    var rf_more = run(st, rf2, 3, owner_arg, ids(rf_owner))
    check(st.arena.nodes[rf_more].i == 1, "has_more tracks scan before filter")
    print("EVAL PASS")
