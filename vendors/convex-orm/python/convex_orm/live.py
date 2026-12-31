"""`live()` runtime (decision D2/D3, GH77): a subscription whose arguments can change.

`Database.watch` already deduplicates pushes, shares one Convex subscription per
(program, args), and tears the channel down when its last watcher leaves. `LiveQuery`
adds the stateful surface a Reflex state var needs:

    q = LiveQuery(db, mine, owner="me")
    await q.start()            # subscribes; q.value is the latest result (UNSET until first push)
    await q.set_args(owner="you")   # arg changed: old subscription torn down, new one opened,
                                    # value cleared so no stale snapshot is observable
    await q.aclose()           # session end: consumption stops, channel refcount drops to zero,
                                # subscription is unsubscribed when nobody else watches it

`reflex_live(db, program, **arg_getters)` wraps this for Reflex states: each getter is
`lambda state: ...`; re-evaluating getters (e.g. from `on_load` / setters) and calling
`LiveQuery.set_args` with changed values performs the resubscribe. Reflex has no
per-state disconnect hook, so session cleanup is the caller's `aclose()` (or the
async generator's `finally` when the consuming task is cancelled).
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable, Optional

from . import Program


class _Unset:
    def __repr__(self) -> str:
        return "UNSET"


UNSET = _Unset()


class LiveQuery:
    """One live program subscription with changeable arguments (see module docstring)."""

    def __init__(self, db: Any, program: Program, **args: Any):
        self.db, self.program, self.args = db, program, dict(args)
        self.value: Any = UNSET
        self._gen: Any = None
        self._task: Optional[asyncio.Task] = None
        self._closed = False

    async def start(self) -> "LiveQuery":
        if self._task is not None:
            return self
        self._closed = False
        self._gen = self.db.watch(self.program, **self.args)
        self._task = asyncio.create_task(self._pump())
        return self

    async def _pump(self) -> None:
        try:
            async for item in self._gen:
                self.value = item
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001 - surfaced via .error, like Database channels
            self.error = exc
            raise

    error: Optional[BaseException] = None

    async def set_args(self, **args: Any) -> bool:
        """Resubscribe iff any argument changed. Returns True when it resubscribed."""
        if args == self.args:
            return False
        await self._stop()
        self.args = dict(args)
        self.value = UNSET  # no stale snapshots from the previous subscription
        self.error = None
        await self.start()
        return True

    async def _stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, BaseException):  # noqa: BLE001
                pass
            self._task = None
        if self._gen is not None:
            try:
                await self._gen.aclose()
            except Exception:  # noqa: BLE001
                pass
            self._gen = None

    async def aclose(self) -> None:
        """End the subscription (session cleanup). Idempotent."""
        if self._closed:
            return
        self._closed = True
        await self._stop()

    async def __aenter__(self) -> "LiveQuery":
        return await self.start()

    async def __aexit__(self, *exc: Any) -> None:
        await self.aclose()


def reflex_live(db: Any, program: Program, **arg_getters: Callable[[Any], Any]):
    """Build a Reflex live binding backed by a `LiveQuery` (decision D2).

    Reflex rejects non-serializable class attributes as state vars, so the descriptor
    lives at module level and state event handlers drive it (verified against a real
    `rx.State`: deepcopy-safe, resubscribe on arg change, cleanup via `aclose(state)`):

        tasks_live = reflex_live(db, mine, owner=lambda s: s.user_id)

        class S(rx.State):
            user_id: str = ""
            rows: list[dict] = []

            @rx.event
            async def _sync(self):
                v = await tasks_live.sync(self)   # resubscribes iff user_id changed
                if isinstance(v, dict):
                    self.rows = v.get("rows", [])

        # session end: await tasks_live.aclose(state)

    Importing this module does not require Reflex; calling `sync` does.
    """
    return _ReflexLive(db, program, arg_getters)


class _ReflexLive:
    def __init__(self, db: Any, program: Program, getters: dict):
        self.db, self.program, self.getters = db, program, getters
        self._queries: dict[int, LiveQuery] = {}

    # Reflex deepcopies state (substate splitting); a Database holds a live Convex client
    # (unpicklable) and LiveQuerys hold tasks. A copy gets fresh query state over the SAME db.
    def __deepcopy__(self, memo: dict) -> "_ReflexLive":
        return _ReflexLive(self.db, self.program, self.getters)

    def __copy__(self) -> "_ReflexLive":
        return _ReflexLive(self.db, self.program, self.getters)

    def __getstate__(self) -> dict:
        return {"db": self.db, "program": self.program, "getters": self.getters, "_queries": {}}

    def __setstate__(self, state: dict) -> None:
        self.db, self.program, self.getters = state["db"], state["program"], state["getters"]
        self._queries = {}

    def _query_for(self, state: Any) -> LiveQuery:
        key = id(state)
        q = self._queries.get(key)
        if q is None:
            q = LiveQuery(self.db, self.program, **{k: g(state) for k, g in self.getters.items()})
            self._queries[key] = q
        return q

    async def sync(self, state: Any) -> Any:
        """Start/resubscribe the query for this state from its current arg values; return latest value."""
        q = self._query_for(state)
        await q.start()
        await q.set_args(**{k: g(state) for k, g in self.getters.items()})
        return q.value

    async def aclose(self, state: Any) -> None:
        q = self._queries.pop(id(state), None)
        if q is not None:
            await q.aclose()
