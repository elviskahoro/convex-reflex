"""GH77 live() runtime tests: resubscribe on arg change + cleanup on close.

Uses a fake watch transport (no Convex deployment needed for the subscription
lifecycle logic); the real-socket check against a Convex Cloud dev deployment
is in probes/ (see live.py module docstring). Run: python test_live.py
"""
import asyncio
from types import SimpleNamespace

from convex_orm.live import LiveQuery, UNSET


class FakeDB:
    """watch() records open/close and yields queued values per args key."""

    def __init__(self):
        self.opened: list[dict] = []
        self.closed: list[dict] = []
        self.queues: dict[str, asyncio.Queue] = {}

    def queue(self, owner: str) -> asyncio.Queue:
        q = self.queues.get(owner)
        if q is None:
            q = self.queues[owner] = asyncio.Queue()
        return q

    async def watch(self, program, **args):
        self.opened.append(args)
        try:
            while True:
                self.queue(args["owner"]).put_nowait(f"rows-for-{args['owner']}-v1")
                yield await self.queue(args["owner"]).get()
                # second value proves the stream stays live
                yield f"rows-for-{args['owner']}-v2"
                await asyncio.sleep(3600)  # park until closed
        finally:
            self.closed.append(args)


async def main():
    db = FakeDB()
    prog = SimpleNamespace(name="mine")
    q = LiveQuery(db, prog, owner="me")
    assert q.value is UNSET
    await q.start()
    await asyncio.sleep(0.05)
    assert db.opened == [{"owner": "me"}], db.opened
    assert q.value in ("rows-for-me-v1", "rows-for-me-v2"), q.value
    await asyncio.sleep(0.05)
    assert q.value == "rows-for-me-v2", q.value

    # unchanged args: no resubscribe
    assert await q.set_args(owner="me") is False
    assert db.opened == [{"owner": "me"}]

    # arg change: old subscription torn down, stale value cleared, new one opened
    assert await q.set_args(owner="you") is True
    assert db.closed == [{"owner": "me"}], db.closed
    assert q.value is UNSET, q.value  # cleared synchronously before first new push settles
    await asyncio.sleep(0.05)
    assert db.opened == [{"owner": "me"}, {"owner": "you"}], db.opened
    assert q.value in ("rows-for-you-v1", "rows-for-you-v2"), q.value

    # session cleanup: subscription closed, idempotent
    await q.aclose()
    assert db.closed == [{"owner": "me"}, {"owner": "you"}], db.closed
    await q.aclose()
    assert db.closed == [{"owner": "me"}, {"owner": "you"}]
    print("LIVE: ALL PASS")


asyncio.run(main())
