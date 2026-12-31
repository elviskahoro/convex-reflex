"""Random IR programs + scenarios for differential fuzzing (Mojo evaluator vs generated TS vs interpreter).
Deterministic for a given seed. Programs only use constructs already covered by golden tests, in random combinations."""
import random
from programs import arg, field, lit, op, var

def _num(r, env, depth=0):
    """A random numeric expression over arguments, let-bound vars and document fields."""
    choices = ["lit", "arg"] + (["field"] if env["docs"] else []) + (["var"] if env["vars"] else [])
    if depth < 2 and r.random() < 0.45:
        o = r.choice(["add", "sub", "mul", "min", "max", "div"])
        return op(o, _num(r, env, depth + 1), _num(r, env, depth + 1))
    c = r.choice(choices)
    if c == "lit": return lit(r.choice([0, 1, 2, 3, 5, -1, 0.5, 10]))
    if c == "arg": return arg(r.choice(["x", "y"]))
    if c == "var": return var(r.choice(env["vars"]))
    d = r.choice(env["docs"]); return field(d, "stock")

def _bool(r, env):
    return op(r.choice(["lt", "le", "gt", "ge", "eq", "ne"]), _num(r, env), _num(r, env))

OWNERS = ["a", "b", "c"]
POINTS = [0, 1, 2, 5, -1, 0.5, 10]
STRINGS = ["", "a", "b", "me", "you", "Z", "é", "z", "\u00e9a", "日本", "😀", "\ud7ff", "\uffff", "ab"]   # no NUL: Convex index eq/range disagree on strings with embedded NUL (probe10.py)

def _str(r, env):
    """A random string expression: literal, argument, or a concat of the two."""
    c = r.choice(["lit", "arg", "concat", "lower", "upper"])
    if c in ("lower", "upper"): return op(c, _str(r, {}) if r.random() < 0.5 else arg("s"))
    if c == "lit": return lit(r.choice(STRINGS))
    if c == "arg": return arg("s")
    return op("concat", _str(r, {}) if r.random() < 0.5 else arg("s"), lit(r.choice(STRINGS)))

def _strpred(r, env):
    k = r.choice(["cmp", "starts_with", "ends_with", "contains", "length"])
    if k == "cmp": return op(r.choice(["lt", "le", "gt", "ge", "eq", "ne"]), _str(r, env), _str(r, env))
    if k == "length": return op(r.choice(["lt", "le", "eq", "gt"]), op("length", _str(r, env)), lit(r.choice([0, 1, 2, 3])))
    return op(k, _str(r, env), _str(r, env))

def make_program(r, name):
    env = {"docs": [], "vars": [], "bools": []}
    body = []
    for d in ("a", "b"):
        if r.random() < 0.9:
            body.append({"get": {"as": d, "table": "items", "id": arg("id" + d)}}); env["docs"].append(d)
    for _ in range(r.randint(1, 6)):
        k = r.choice(["let", "patch", "patch", "require", "insert", "read", "delete", "reget", "str_insert", "str_read", "loop_delete", "bad_write", "upsert", "has_more", "nested", "note_insert", "note_edit", "note_delete"] )
        if k == "let":
            v = f"n{len(env['vars'])}"; body.append({"let": {"as": v, "expr": _num(r, env)}}); env["vars"].append(v)
        elif k == "patch" and env["docs"]:
            body.append({"patch": {"doc": r.choice(env["docs"]), "set": {"stock": _num(r, env)}}})
        elif k == "require":
            body.append({"require": {"cond": _bool(r, env), "code": f"c{r.randint(0, 3)}"}})
        elif k == "insert":
            body.append({"insert": {"as": f"t{len(body)}", "table": "tasks", "fields": {"owner": lit(r.choice(["me", "you"])), "rank": _num(r, env)}}})
        elif k == "delete" and env["docs"]:
            body.append({"delete": r.choice(env["docs"])})   # later patches on it must fail like Convex; snapshots stay readable
        elif k == "reget":
            d = f"g{len(body)}"
            body.append({"get": {"as": d, "table": "items", "id": arg(r.choice(["ida", "idb"]))}}); env["docs"].append(d)
        elif k == "str_insert":
            body.append({"insert": {"as": f"t{len(body)}", "table": "tasks", "fields": {"owner": _str(r, env), "rank": _num(r, env)}}})
        elif k == "str_read":   # string index order (UTF-8 bytes) with optional bounds, eq prefix, and string comparison
            rb = {"as": f"rows{len(body)}", "table": "tasks", "index": "by_owner", "eq": [], "take": r.randint(1, 5), "desc": r.random() < 0.5}
            if r.random() < 0.3: rb["eq"] = [_str(r, env)]
            else:
                if r.random() < 0.7: rb["lo"] = lit(r.choice(STRINGS)); rb["lo_incl"] = r.random() < 0.5
                if r.random() < 0.7: rb["hi"] = lit(r.choice(STRINGS)); rb["hi_incl"] = r.random() < 0.5
            body.append({"read": rb})
            body.append({"foreach": {"in": rb["as"], "as": "r", "index": "i", "body": [
                {"patch": {"doc": "r", "set": {"rank": op("add", var("i"), lit(200))}}}]}})
            body.append({"let": {"as": f"sc{len(body)}", "expr": _strpred(r, env)}})
            env["bools"].append(f"sc{len(body) - 1}")   # kept out of numeric vars: Convex validates field types, the evaluator does not
        elif k == "bad_write":   # schema validation: wrong type, undeclared field
            w = r.choice(["bool_rank", "str_stock", "junk_field", "num_owner"])
            if w == "bool_rank":
                body.append({"insert": {"as": f"t{len(body)}", "table": "tasks", "fields": {"rank": op("lt", _num(r, env), _num(r, env))}}})
            elif w == "junk_field":
                body.append({"insert": {"as": f"t{len(body)}", "table": "tasks", "fields": {"junk": _num(r, env)}}})
            elif w == "num_owner":
                body.append({"insert": {"as": f"t{len(body)}", "table": "tasks", "fields": {"owner": _num(r, env)}}})
            elif env["docs"]:
                body.append({"patch": {"doc": r.choice(env["docs"]), "set": {"stock": lit(r.choice(STRINGS))}}})
        elif k == "upsert":   # upsert / get_or_insert on the users table by email (duplicates in the seed data test tie order)
            kind = r.choice(["upsert", "get_or_insert"])
            u = f"u{len(body)}"
            flds = {"email": _str(r, env)}
            if r.random() < 0.8: flds["visits"] = _num(r, env)
            body.append({kind: {"as": u, "table": "users", "index": "by_email", "eq": [flds["email"]], "fields": flds}})
            if r.random() < 0.6:
                body.append({"patch": {"doc": u, "set": {"visits": op("add", op("coalesce", field(u, "visits"), lit(0)), lit(1))}}})
        elif k == "has_more":
            rb = {"as": f"rows{len(body)}", "table": "tasks", "index": "by_rank", "eq": [], "take": r.randint(1, 3), "desc": r.random() < 0.5}
            body.append({"read": rb})
            hv = f"hm{len(body)}"
            body.append({"let": {"as": hv, "expr": op("has_more", var(rb["as"]))}})
            env["bools"].append(hv)
        elif k == "nested":   # a loop whose body reads again and loops over the inner rows
            outer = {"as": f"rows{len(body)}", "table": "tasks", "index": "by_rank", "eq": [], "take": r.randint(1, 3), "desc": r.random() < 0.5}
            inner = {"as": "inner", "table": "tasks", "index": "by_rank", "eq": [], "take": r.randint(1, 3), "desc": r.random() < 0.5,
                     "lo": field("o", "rank"), "lo_incl": r.random() < 0.5}
            body.append({"read": outer})
            body.append({"foreach": {"in": outer["as"], "as": "o", "index": "i", "body": [
                {"read": inner},
                {"foreach": {"in": "inner", "as": "n", "index": "j", "body": [
                    {"patch": {"doc": "n", "set": {"flag": op("lt", var("i"), var("j"))}}}]}}]}})
        elif k == "note_insert":   # writes to `notes`, whose aggregate counter must stay exact
            body.append({"insert": {"as": f"nt{len(body)}", "table": "notes",
                                    "fields": {"owner": lit(r.choice(OWNERS)), "done": lit(r.random() < 0.5), "points": lit(r.choice(POINTS))}}})
        elif k == "note_edit":     # patch done / owner (group-key move) on rows read by owner, or by index range
            rb = {"as": f"nr{len(body)}", "table": "notes", "index": "by_owner", "eq": [lit(r.choice(OWNERS))], "take": r.randint(1, 3), "desc": r.random() < 0.5}
            body.append({"read": rb})
            sets = r.choice([{"done": op("not", field("r", "done"))}, {"owner": lit(r.choice(OWNERS))},
                             {"owner": lit(r.choice(OWNERS)), "done": lit(r.random() < 0.5)},
                             {"points": op("add", field("r", "points"), lit(r.choice(POINTS)))}, {"points": lit(r.choice(POINTS)), "done": lit(r.random() < 0.5)}])
            body.append({"foreach": {"in": rb["as"], "as": "r", "body": [{"patch": {"doc": "r", "set": sets}}]}})
        elif k == "note_delete":
            rb = {"as": f"nr{len(body)}", "table": "notes", "index": "by_owner", "eq": [lit(r.choice(OWNERS))], "take": r.randint(1, 3), "desc": r.random() < 0.5}
            body.append({"read": rb})
            body.append({"foreach": {"in": rb["as"], "as": "r", "body": [{"delete": "r"}]}})
        elif k == "loop_delete":
            rb = {"as": f"rows{len(body)}", "table": "tasks", "index": "by_rank", "eq": [], "take": r.randint(1, 3), "desc": r.random() < 0.5}
            body.append({"read": rb})
            body.append({"foreach": {"in": rb["as"], "as": "r", "body": [{"delete": "r"}]}})
        elif k == "read":
            rb = {"as": f"rows{len(body)}", "table": "tasks", "index": "by_rank", "eq": [], "take": r.randint(1, 4),
                  "desc": r.random() < 0.5}
            if r.random() < 0.6: rb["lo"] = lit(r.choice([0, 1, 2])); rb["lo_incl"] = r.random() < 0.5
            if r.random() < 0.6: rb["hi"] = lit(r.choice([2, 3, 5])); rb["hi_incl"] = r.random() < 0.5
            body.append({"read": rb})
            body.append({"foreach": {"in": rb["as"], "as": "r", "index": "i", "body": [
                {"patch": {"doc": "r", "set": {"rank": op("add", field("r", "rank"), op("add", var("i"), lit(100)))}}}]}})
    if r.random() < 0.5 and (env["vars"] or env["bools"]):
        body.append({"return": var(r.choice(env["vars"] + env["bools"]))})
    return {"args": ["ida", "idb", "x", "y", "s"], "body": body}

def build(seed=7, n=60):
    r = random.Random(seed)
    programs, scenarios = {}, []
    for i in range(n):
        name = f"fuzz_{i}"
        programs[name] = make_program(r, name)
        docs = [{"table": "items", "ref": "$a", "fields": {"stock": r.choice([0, 1, 5, 9])}},
                {"table": "items", "ref": "$b", "fields": {"stock": r.choice([0, 1, 5, 9])}}]
        docs += [{"table": "users", "fields": ({"email": r.choice(STRINGS), "visits": r.choice([0, 1, 5])} if r.random() < 0.7 else {"email": r.choice(STRINGS)})} for _ in range(r.randint(0, 3))]
        docs += [{"table": "tasks", "fields": {"rank": rk, "owner": r.choice(STRINGS)}} for rk in r.sample([0, 1, 2, 3, 4], r.randint(0, 5))]
        calls = [{"program": name, "args": {"ida": "$a", "idb": "$b", "x": r.choice([0, 1, 2, 7]), "y": r.choice([0, 3, 4]), "s": r.choice(STRINGS)}} for _ in range(2)]
        # seed `notes` through the program (not as raw docs) so the maintained counters start exact
        seeds = [{"program": "add_note", "args": {"owner": r.choice(OWNERS), "done": r.random() < 0.5, "points": r.choice(POINTS)}} for _ in range(r.randint(0, 6))]
        # GH73/GH75: every fuzz scenario also rechecks maintained == recount (and sharded sums)
        # on both evaluators; the harness compares the two sides call-by-call.
        seeds += [{"program": "add_shnote", "args": {"owner": r.choice(OWNERS), "done": r.random() < 0.5, "points": r.choice(POINTS)}} for _ in range(r.randint(0, 4))]
        checks = [{"program": "verify_open", "args": {}}, {"program": "all_open", "args": {}},
                  {"program": "verify_sharded", "args": {}}, {"program": "all_sharded", "args": {}},
                  {"program": "sharded_count_n", "args": {"owner": r.choice(OWNERS)}}]
        scenarios.append((f"fuzz {i}", docs, seeds + calls + checks))
    return programs, scenarios
