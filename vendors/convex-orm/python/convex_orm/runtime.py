"""Runtime: call generated Convex functions (one per traced program) and watch queries live.

    db = Database(url)                                   # functions live in convex/generated.ts (module "generated")
    await db.mutate(add_task, owner="me", text="hi")
    rows = await db.query(my_tasks, owner="me")          # {"rows": [...], "hasMore": bool}
    async for result in db.watch(my_tasks, owner="me"):  # deduplicated, shared across all watchers in the process
        ...

Read-only programs are emitted as Convex queries and programs that write as mutations (effect analysis in
core/emit.mojo); use `query`/`watch` for the former and `mutate` for the latter. Generate the module with
`convex-orm codegen` after changing programs.

Conventions inherited from `projects/convex-reflex`: the sync client is wrapped in `asyncio.to_thread`;
subscriptions are only ever consumed with `async for` (sync iteration holds the GIL and freezes the process);
one dedicated client holds one subscription per distinct (program, args) and fans out to every watcher.
New here: results are deduplicated, because the Python client yields an identical value after any write
(see LEARNINGS.md, "Live queries").
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

try:
    from convex import ConvexClient
except ImportError:  # the native engine does not need the Rust client
    ConvexClient = None  # type: ignore[assignment,misc]

from .canonical import call_key, canonical_args
from .errors import translate

from . import Program

_UNSET = object()


@dataclass
class _Channel:
    key: str
    subscription: Any
    pump: asyncio.Task | None = None
    queues: set = field(default_factory=set)
    latest: Any = _UNSET
    failed: BaseException | None = None
    pushes: int = 0     # server pushes received (before dedupe), for tests/metrics
    delivered: int = 0  # distinct values fanned out

    def publish(self, item: Any) -> None:
        self.latest = item
        self.delivered += 1
        for q in self.queues:
            if q.full():  # latest-value semantics: a slow consumer skips to the newest result
                q.get_nowait()
            q.put_nowait(item)


class Database:
    def __init__(self, url: str, module: str = "generated", admin_key: str | None = None, native: Any = None):
        """`admin_key` is needed to call internal functions (the default for model-layer programs).

        `native` is an already-connected client with async `query`, `mutation` and `watch` (the Mojo engine's
        `NativeClient`); when given it carries every call and subscription instead of the Rust `ConvexClient`."""
        self.url, self.module, self._admin_key = url, module, admin_key
        self._native = native
        self._rpc = ConvexClient(url) if native is None else None  # request/response calls
        if admin_key and self._rpc is not None:
            self._rpc.set_admin_auth(admin_key)
        self._live: ConvexClient | None = None  # dedicated client for subscriptions
        self._channels: dict[str, _Channel] = {}
        self.subscribe_calls = 0                 # number of Convex subscriptions ever opened (tests)

    def _fn(self, program: Program) -> str:
        return f"{self.module}:{program.name}"

    async def _call(self, kind: str, program: Program, args: dict) -> Any:
        """`kind` is "query" or "mutation". Uses the client's awaitable `a<kind>` when it has one (the convex-py fork:
        no thread, no GIL held while waiting), else the blocking call in a worker thread (PyPI convex)."""
        name, args = self._fn(program), canonical_args(args)
        try:
            if self._native is not None:
                return await getattr(self._native, kind)(name, args)
            native = getattr(self._rpc, "a" + kind, None)
            if native is not None:
                return await native(name, args)
            return await asyncio.to_thread(getattr(self._rpc, kind), name, args)
        except Exception as e:
            t = translate(e)
            if t is e:
                raise
            raise t from e

    async def mutate(self, program: Program, **args: Any) -> Any:
        return await self._call("mutation", program, args)

    async def rebuild_all(self, reset: Program, apply: Program) -> dict:
        """Drive a bounded-batch aggregate rebuild (GH74) to completion on Convex Cloud.

        `reset`/`apply` are traced programs shaped like `Aggregate.rebuild_reset()` /
        `Aggregate.rebuild_apply()` (arg `cursor` only; batch size baked in at trace time;
        return `{hasMore, last, ...}`). Each batch is one transaction, so the whole-table
        pass fits Cloud per-transaction limits at any table size.
        Returns {"reset_batches": n, "apply_batches": m}."""
        cursor = None
        reset_batches = 0
        while True:
            r = await self.mutate(reset, cursor=cursor)
            reset_batches += 1
            if not r["hasMore"]:
                break
            cursor = r["last"]
        cursor = None
        apply_batches = 0
        while True:
            r = await self.mutate(apply, cursor=cursor)
            apply_batches += 1
            if not r["hasMore"]:
                break
            cursor = r["last"]
        return {"reset_batches": reset_batches, "apply_batches": apply_batches}

    async def query(self, program: Program, **args: Any) -> Any:
        return await self._call("query", program, args)

    async def watch(self, program: Program, **args: Any) -> AsyncIterator[Any]:
        fn = self._fn(program)
        args = canonical_args(args)
        key = call_key(fn, args)
        ch = self._channels.get(key)
        if ch is None:
            self.subscribe_calls += 1
            if self._native is not None:
                ch = _Channel(key, self._native.watch(fn, args))
            else:
                if self._live is None:
                    self._live = ConvexClient(self.url)
                    if self._admin_key:
                        self._live.set_admin_auth(self._admin_key)
                ch = _Channel(key, self._live.subscribe(fn, args))
            self._channels[key] = ch
            ch.pump = asyncio.create_task(self._pump(ch))
        if ch.failed is not None:
            raise ch.failed
        q: asyncio.Queue = asyncio.Queue(maxsize=1)
        ch.queues.add(q)
        if ch.latest is not _UNSET:  # new watchers get the current value immediately
            q.put_nowait(ch.latest)
        try:
            while True:
                item = await q.get()
                if isinstance(item, BaseException):
                    raise item
                yield item
        finally:
            ch.queues.discard(q)
            if not ch.queues:
                self._teardown(ch)

    async def _pump(self, ch: _Channel) -> None:
        try:
            async for value in ch.subscription:
                ch.pushes += 1
                if ch.latest is not _UNSET and value == ch.latest:
                    continue  # duplicate push: nothing changed for this query
                ch.publish(value)
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001 - surface to watchers
            ch.failed = exc
            ch.publish(exc)
            self._channels.pop(ch.key, None)

    def _teardown(self, ch: _Channel) -> None:
        if ch.pump is not None:
            ch.pump.cancel()
        try:
            if getattr(ch.subscription, "inner", None) is not None and ch.subscription.inner.exists():  # unsubscribe() would otherwise re-subscribe just to close
                ch.subscription.unsubscribe()
        except Exception:  # noqa: BLE001
            pass
        self._channels.pop(ch.key, None)
