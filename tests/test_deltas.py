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
    assert d["remove"] == ["id2"] and d["upsert"] == [doc(4)] and d["order"] == ["id4", "id1", "id3"]
    assert apply_delta(a, d) == b


def test_random_roundtrip():
    rnd = random.Random(1)
    cur = [doc(i) for i in range(50)]
    for step in range(300):
        nxt = [dict(r) for r in cur]
        for _ in range(rnd.randint(0, 3)):
            op = rnd.choice("ier")
            if op == "i":
                nxt.insert(rnd.randint(0, len(nxt)), doc(1000 + step * 10 + rnd.randint(0, 9)))
            elif op == "e" and nxt:
                rnd.choice(nxt)["text"] = str(rnd.random())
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
    assert len(out) == 2 and out[1][1] == {"upsert": [doc(2)], "order": ["id1", "id2"]}
