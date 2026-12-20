import asyncio
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "native"))
from deltas import DeltaStream, apply_delta, diff_rows


def doc(i, text="t", done=False):
    return {"_id": f"id{i}", "text": text, "is_completed": done}


def test_no_change_is_empty():
    a = [doc(1), doc(2)]
    assert diff_rows(a, list(a)) == {}


def test_edit_sends_only_that_row():
    a = [doc(i) for i in range(1000)]
    b = [dict(r) for r in a]
    b[500]["is_completed"] = True
    d = diff_rows(a, b)
    assert d == {"upsert": [b[500]]}
    assert apply_delta(a, d) == b


def test_insert_remove_reorder():
    a = [doc(1), doc(2), doc(3)]
    b = [doc(4), doc(1), doc(3)]
    d = diff_rows(a, b)
    assert d == {"remove": ["id2"], "insert": [[0, doc(4)]]}
    assert apply_delta(a, d) == b


def test_real_reorder_falls_back_to_order():
    a = [doc(1), doc(2), doc(3)]
    b = [doc(3), doc(1), doc(2)]
    d = diff_rows(a, b)
    assert d["order"] == ["id3", "id1", "id2"] and apply_delta(a, d) == b


def test_insert_costs_one_row():
    a = [doc(i) for i in range(1000)]
    b = [doc(-1)] + a
    d = diff_rows(a, b)
    assert d == {"insert": [[0, doc(-1)]]} and apply_delta(a, d) == b


def test_random_roundtrip():
    rnd = random.Random(1)
    cur = [doc(i) for i in range(50)]
    for step in range(300):
        nxt = [dict(r) for r in cur]
        for _ in range(rnd.randint(0, 3)):
            op = rnd.choice("ierm")
            if op == "i":
                nxt.insert(rnd.randint(0, len(nxt)), doc(1000 + step * 10 + rnd.randint(0, 9)))
            elif op == "e" and nxt:
                rnd.choice(nxt)["text"] = str(rnd.random())
            elif op == "m" and len(nxt) > 1:
                nxt.insert(rnd.randrange(len(nxt)), nxt.pop(rnd.randrange(len(nxt))))
            elif nxt:
                nxt.pop(rnd.randrange(len(nxt)))
        ids = [r["_id"] for r in nxt]
        if len(set(ids)) != len(ids):
            continue
        assert apply_delta(cur, diff_rows(cur, nxt)) == nxt
        cur = nxt


def test_stream_suppresses_duplicates_and_yields_deltas():
    async def src():
        for v in ({"rows": [doc(1)]}, {"rows": [doc(1)]}, {"rows": [doc(1), doc(2)]}):
            yield v

    async def run():
        return [x async for x in DeltaStream(src())]

    out = asyncio.run(run())
    assert len(out) == 2 and out[0][1]["reset"] is True and out[1][1] == {"insert": [[1, doc(2)]]}
    assert apply_delta([doc(9)], out[0][1]) == [doc(1)]  # a snapshot replaces stale state


def test_browser_apply_matches_python():
    """assets/delta_apply.mjs (what the browser runs) must rebuild exactly what apply_delta rebuilds."""
    import json
    import shutil
    import subprocess

    import pytest

    if shutil.which("node") is None:
        pytest.skip("node not installed")
    rnd = random.Random(7)
    cases, cur = [], [doc(i) for i in range(30)]
    for step in range(200):
        nxt = [dict(r) for r in cur]
        for _ in range(rnd.randint(0, 3)):
            op = rnd.choice("ierm")
            if op == "i":
                nxt.insert(rnd.randint(0, len(nxt)), doc(5000 + step * 10 + rnd.randint(0, 9)))
            elif op == "e" and nxt:
                rnd.choice(nxt)["text"] = str(rnd.random())
            elif op == "m" and len(nxt) > 1:
                nxt.insert(rnd.randrange(len(nxt)), nxt.pop(rnd.randrange(len(nxt))))
            elif nxt:
                nxt.pop(rnd.randrange(len(nxt)))
        if len({r["_id"] for r in nxt}) != len(nxt):
            continue
        cases.append({"old": cur, "delta": diff_rows(cur, nxt), "new": nxt})
        cur = nxt
    here = os.path.dirname(__file__)
    out = subprocess.run(["node", os.path.join(here, "delta_apply_check.mjs")], input=json.dumps(cases), text=True, capture_output=True)
    assert out.returncode == 0, out.stdout + out.stderr
