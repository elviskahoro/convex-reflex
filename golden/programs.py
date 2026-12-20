"""Golden IR programs (wire format in IR.md section 8b), taken from EXPRESSIVENESS.md and core/test_eval.mojo.
Each entry: name -> {"program": ..., "schema": ..., "setup": [...], "calls": [...]} where setup/calls are
used by the differential harness. Doc ids in setup are symbolic ("$item") and bound by the harness.
"""
lit = lambda x: {"lit": x}
arg = lambda n: {"arg": n}
var = lambda n: {"var": n}
field = lambda of, name: {"field": {"of": of, "name": name}}
op = lambda name, *a: {"op": name, "args": list(a)}

SCHEMA = {"tables": {   # fields mirror probes/convex-semantics/convex/schema.ts
    "items": {"indexes": {}, "fields": {"stock": {"type": "number"}}},
    "accts": {"indexes": {}, "fields": {"bal": {"type": "number"}}},
    "tasks": {"indexes": {"by_done": ["done"], "by_owner": ["owner"], "by_rank": ["rank"]},
              "fields": {"text": {"type": "string", "optional": True}, "done": {"type": "boolean", "optional": True},
                         "owner": {"type": "string", "optional": True}, "rank": {"type": "number", "optional": True},
                         "flag": {"type": "boolean", "optional": True}}},
    "notes": {"indexes": {"by_owner": ["owner"]},
              "fields": {"owner": {"type": "string"}, "done": {"type": "boolean"}, "points": {"type": "number"}},
              "aggregates": {
                  "open_per_owner": {"kind": "count", "group_by": "owner",
                                     "where": {"op": "eq", "args": [{"field": {"of": "row", "name": "done"}}, {"lit": False}]}},
                  "points_per_owner": {"kind": "sum", "group_by": "owner", "field": "points"},
                  "open_points": {"kind": "sum", "group_by": "owner", "field": "points",
                                  "where": {"op": "eq", "args": [{"field": {"of": "row", "name": "done"}}, {"lit": False}]}}}},
    "users": {"indexes": {"by_email": ["email"]}, "fields": {"email": {"type": "string"}, "visits": {"type": "number", "optional": True}}},
}}

PROGRAMS = {
    "decrement": {
        "args": ["id", "qty"],
        "body": [
            {"get": {"as": "i", "table": "items", "id": arg("id")}},
            {"require": {"cond": op("ge", field("i", "stock"), arg("qty")), "code": "out_of_stock"}},
            {"let": {"as": "n", "expr": op("sub", field("i", "stock"), arg("qty"))}},
            {"patch": {"doc": "i", "set": {"stock": var("n")}}},
            {"return": var("n")},
        ],
    },
    "transfer": {
        "args": ["from", "to", "amt"],
        "body": [
            {"get": {"as": "a", "table": "accts", "id": arg("from")}},
            {"get": {"as": "b", "table": "accts", "id": arg("to")}},
            {"let": {"as": "na", "expr": op("sub", field("a", "bal"), arg("amt"))}},
            {"patch": {"doc": "a", "set": {"bal": var("na")}}},
            {"patch": {"doc": "b", "set": {"bal": op("add", field("b", "bal"), arg("amt"))}}},
            {"require": {"cond": op("ge", var("na"), lit(0)), "code": "overdraft"}},
        ],
    },
    "toggle": {
        "args": ["id"],
        "body": [
            {"get": {"as": "t", "table": "tasks", "id": arg("id")}},
            {"let": {"as": "flipped", "expr": op("not", op("coalesce", field("t", "done"), lit(False)))}},
            {"patch": {"doc": "t", "set": {"done": var("flipped")}}},
            {"return": var("flipped")},
        ],
    },
    "clear_done_field": {
        "args": ["id"],
        "body": [
            {"get": {"as": "t", "table": "tasks", "id": arg("id")}},
            {"patch": {"doc": "t", "set": {}, "unset": ["done"]}},
        ],
    },
    "insert_then_fail": {
        "args": [],
        "body": [
            {"insert": {"as": "g", "table": "tasks", "fields": {"text": lit("ghost")}}},
            {"require": {"cond": lit(False), "code": "boom"}},
        ],
    },
    "rank_all": {
        "args": ["owner"],
        "body": [
            {"read": {"as": "rows", "table": "tasks", "index": "by_owner", "eq": [arg("owner")], "take": 3}},
            {"foreach": {"in": "rows", "as": "r", "index": "i", "body": [
                {"patch": {"doc": "r", "set": {"rank": var("i")}}},
            ]}},
        ],
    },
    "rank_all_fail": {
        "args": ["owner"],
        "body": [
            {"read": {"as": "rows", "table": "tasks", "index": "by_owner", "eq": [arg("owner")], "take": 10}},
            {"foreach": {"in": "rows", "as": "r", "index": "i", "body": [
                {"patch": {"doc": "r", "set": {"rank": lit(99)}}},
                {"require": {"cond": op("lt", var("i"), lit(2)), "code": "too_many"}},
            ]}},
        ],
    },
    "upsert_user": {
        "args": ["email", "visits"],
        "body": [
            {"upsert": {"as": "u", "table": "users", "index": "by_email", "eq": [arg("email")],
                        "fields": {"email": arg("email"), "visits": arg("visits")}}},
        ],
    },
    "get_or_insert_user": {
        "args": ["email"],
        "body": [
            {"get_or_insert": {"as": "u", "table": "users", "index": "by_email", "eq": [arg("email")],
                               "fields": {"email": arg("email"), "visits": lit(0)}}},
        ],
    },
    "snapshot_after_patch": {
        "args": ["id"],
        "body": [
            {"get": {"as": "i", "table": "items", "id": arg("id")}},
            {"patch": {"doc": "i", "set": {"stock": lit(1000)}}},
            {"return": field("i", "stock")},
        ],
    },
    "has_more": {
        "args": ["owner", "take"],
        "body": [
            {"read": {"as": "rows", "table": "tasks", "index": "by_owner", "eq": [arg("owner")], "take": 2}},
            {"return": op("has_more", var("rows"))},
        ],
    },
}


# Range scans over tasks.by_rank: patch `flag: true` on every row the range returns, so the final state shows the result set.
for _l in (0, 1):
    for _h in (0, 1):
        for _d in (0, 1):
            PROGRAMS[f"range_{_l}{_h}{_d}"] = {
                "args": ["lo", "hi"],
                "body": [
                    {"read": {"as": "rows", "table": "tasks", "index": "by_rank", "eq": [], "lo": arg("lo"), "hi": arg("hi"),
                              "lo_incl": bool(_l), "hi_incl": bool(_h), "desc": bool(_d), "take": 3}},
                    {"foreach": {"in": "rows", "as": "r", "body": [{"patch": {"doc": "r", "set": {"flag": lit(True)}}}]}},
                ],
            }

PROGRAMS["absent_fields"] = {
    "args": ["id"],
    "body": [
        {"get": {"as": "t", "table": "tasks", "id": arg("id")}},
        {"insert": {"as": "n", "table": "tasks", "fields": {"text": lit("copy"), "owner": field("t", "owner"), "done": {"absent": True}}}},
        {"patch": {"doc": "t", "set": {"text": {"absent": True}, "rank": lit(7)}}},
        {"return": op("is_absent", field("t", "done"))},
    ],
}

PROGRAMS["bump"] = {
    "args": ["id"],
    "body": [
        {"get": {"as": "i", "table": "items", "id": arg("id")}},
        {"patch": {"doc": "i", "set": {"stock": op("add", field("i", "stock"), lit(1))}}},
    ],
}

# Used by the live-query and runtime probes (probe5/probe7): a read-only program (becomes a Convex query) and a writer.
PROGRAMS["add_note"] = {   # aggregate `open_per_owner` is maintained by core/aggregates.mojo
    "args": ["owner", "done", "points"],
    "body": [{"insert": {"as": "n", "table": "notes", "fields": {"owner": arg("owner"), "done": arg("done"), "points": arg("points")}}}],
}

PROGRAMS["add_two_notes"] = {   # two inserts into the same group in one transaction: the second sees the first counter
    "args": ["owner"],
    "body": [
        {"insert": {"as": "a", "table": "notes", "fields": {"owner": arg("owner"), "done": lit(False), "points": lit(2)}}},
        {"insert": {"as": "b", "table": "notes", "fields": {"owner": arg("owner"), "done": lit(False), "points": lit(3)}}},
        {"require": {"cond": op("ne", arg("owner"), lit("boom")), "code": "boom"}},   # rolls back both inserts and both counters
    ],
}

PROGRAMS["open_count"] = {   # read the maintained counter
    "args": ["owner"],
    "body": [
        {"read": {"as": "rows", "table": "agg_open_per_owner", "index": "by_key", "eq": [arg("owner")], "take": 1}},
        {"return": var("rows")},
    ],
}

PROGRAMS["open_count_n"] = {   # counter value via first_field (0 when the group has no counter)
    "args": ["owner"],
    "body": [
        {"read": {"as": "rows", "table": "agg_open_per_owner", "index": "by_key", "eq": [arg("owner")], "take": 1}},
        {"return": op("coalesce", op("first_field", var("rows"), {"lit": "n"}), lit(0))},
    ],
}

PROGRAMS["same_now"] = {   # now() is stable within one execution and is epoch milliseconds
    "args": [],
    "body": [
        {"let": {"as": "a", "expr": op("now")}},
        {"let": {"as": "b", "expr": op("now")}},
        {"require": {"cond": op("ge", var("a"), lit(1000000000000)), "code": "too_early"}},
        {"return": op("eq", var("a"), var("b"))},
    ],
}

PROGRAMS["my_tasks"] = {
    "args": ["owner"],
    "body": [
        {"read": {"as": "rows", "table": "tasks", "index": "by_owner", "eq": [arg("owner")], "take": 50}},
        {"return": var("rows")},
    ],
}
PROGRAMS["add_task_for"] = {
    "args": ["owner", "text"],
    "body": [{"insert": {"as": "t", "table": "tasks", "fields": {"owner": arg("owner"), "text": arg("text")}}}],
}
