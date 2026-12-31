"""New-API adoption: sharded aggregate (GH75), enumerate counts (GH76),
verify/rebuild programs (GH73/GH74), and LiveQuery-backed watch (GH77).

The Database is faked: these pin the app-side mapping/merging and the traced
program shapes. Real-backend semantics of the IR ops are covered by the
vendored convex-orm golden/differential suites.
"""

import asyncio

import web.tasks_model as tm
from web.services.convex_backend import (
    _counts_from_entries,
    tasks_counts,
    tasks_rebuild_counts,
    tasks_verify_counts,
    watch_counts,
)


class FakeDB:
    """`query` returns scripted results; `watch` replays scripted pushes per program."""

    def __init__(self, entries=None, pushes=None):
        self.entries = entries or []
        self.pushes = pushes or {}
        self.closed = []

    async def query(self, program, **args):
        if program is tm.status_counts:
            return {"rows": self.entries, "hasMore": False}  # real emitter Rows wrapper
        if program is tm.verify_status:
            return {"rows": self.entries, "hasMore": False}
        raise AssertionError(f"unexpected query {program}")

    async def rebuild_all(self, reset, apply):
        assert reset is tm.rebuild_status_reset and apply is tm.rebuild_status_apply
        return {"reset_batches": 1, "apply_batches": 2}

    async def watch(self, program, **args):
        # Gated on a per-program queue so the test controls push timing exactly.
        queue = self.pushes.setdefault(program.name, asyncio.Queue())
        try:
            while True:
                yield await queue.get()
        finally:
            self.closed.append(program.name)


def test_aggregate_is_sharded():
    agg = tm.Task.__aggregates__["by_status"]
    assert agg.shards == 4
    assert tm.SCHEMA["tables"]["tasks"]["aggregates"]["by_status"]["shards"] == 4


def test_new_programs_trace_with_fold():
    for name in ("status_counts", "verify_status", "rebuild_status_reset", "rebuild_status_apply"):
        program = getattr(tm, name)
        assert any("fold" in stmt or "foreach" in stmt for stmt in program.ir["body"]), name


def test_counts_from_entries():
    assert _counts_from_entries({"rows": [{"key": False, "value": 3}, {"key": True, "value": 2}], "hasMore": False}) == (3, 2)
    assert _counts_from_entries([{"key": False, "value": 3}, {"key": True, "value": 2}]) == (3, 2)
    assert _counts_from_entries([{"key": True, "value": 2}, {"key": False, "value": 3}]) == (3, 2)
    assert _counts_from_entries([{"key": True, "value": 5}]) == (0, 5)  # missing group reads as 0
    assert _counts_from_entries([]) == (0, 0)


def test_tasks_counts_single_enumerate_query():
    db = FakeDB(entries=[{"key": False, "value": 7}])
    assert asyncio.run(tasks_counts(db)) == (7, 0)


def test_tasks_verify_counts_unwraps_rows():
    drift = [{"key": True, "maintained": 0, "recount": 2}]
    assert asyncio.run(tasks_verify_counts(FakeDB(entries=drift))) == drift
    assert asyncio.run(tasks_verify_counts(FakeDB())) == []


def test_status_counts_limit_covers_shard_rows():
    # .all().limit(n) bounds counter ROWS read; 2 groups x 4 shards needs 8.
    entry = next(r for r in tm.status_counts.plan if r["table"] == "agg_by_status")
    assert entry["limit"] == 8


def test_tasks_rebuild_counts_drives_rebuild_all():
    assert asyncio.run(tasks_rebuild_counts(FakeDB())) == {"reset_batches": 1, "apply_batches": 2}


def test_watch_counts_merges_livequeries_and_closes():
    async def run():
        db = FakeDB()
        gen = watch_counts(db)
        seen = []

        async def consume():
            async for pair in gen:
                seen.append(pair)

        task = asyncio.create_task(consume())
        queues = db.pushes  # filled by the watch() calls once LiveQuerys start

        async def settle():
            await asyncio.sleep(0.05)  # let LiveQuery pumps + merge loop observe

        await settle()
        assert queues.keys() == {"open_count", "done_count"}
        await queues["open_count"].put(1)
        await settle()
        assert seen == []  # done still UNSET: no pair yet
        await queues["done_count"].put(0)
        await settle()
        await queues["open_count"].put(1)  # duplicate push
        await settle()
        await queues["done_count"].put(2)
        await settle()
        await queues["open_count"].put(4)
        await settle()
        task.cancel()  # consumer leaving = generator finally closes both LiveQuerys
        await asyncio.gather(task, return_exceptions=True)
        return seen, db.closed

    seen, closed = asyncio.run(run())
    assert seen == [(1, 0), (1, 2), (4, 2)]  # merged, duplicates suppressed
    assert set(closed) == {"open_count", "done_count"}  # both subscriptions closed on exit
