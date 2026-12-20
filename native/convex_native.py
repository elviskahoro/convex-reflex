"""asyncio client over the Mojo engine (`convexnative` extension): live subscriptions and mutations.

    client = await NativeClient.connect("https://x.convex.cloud")   # or http://127.0.0.1:3210
    async for rows in client.watch("generated:list_tasks"): ...     # live, one value per change
    await client.mutation("generated:add_task", {"text": "hi"})
    await client.query("generated:list_tasks")

The Mojo side owns the socket, TLS and websocket framing; this module registers its fd with the event loop, so
nothing blocks while idle. Set CONVEXNATIVE_PATH to the directory holding convexnative.so.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any, AsyncIterator
from urllib.parse import urlparse

sys.path.insert(0, os.environ.get("CONVEXNATIVE_PATH", os.path.dirname(os.path.abspath(__file__))))
import convexnative  # type: ignore[import-not-found]  # built by scripts/build_native.sh


class ConvexError(Exception):
    pass


class NativeClient:
    def __init__(self, raw: Any, loop: asyncio.AbstractEventLoop):
        self._c = raw
        self._loop = loop
        self._subs: dict[int, list[asyncio.Queue]] = {}
        self._mutations: dict[int, asyncio.Future] = {}
        self._closed = False
        loop.add_reader(raw.fd(), self._on_readable)

    @classmethod
    async def connect(cls, url: str, token: str | None = None, admin_key: str | None = None, act_as: dict | None = None) -> "NativeClient":
        u = urlparse(url)
        tls = u.scheme == "https"
        raw = convexnative.Client(host=u.hostname, port=u.port or (443 if tls else 80), tls=tls)
        if token:
            raw.authenticate(token)
        if admin_key:
            raw.authenticate_admin(admin_key, json.dumps(act_as) if act_as else "")
        return cls(raw, asyncio.get_running_loop())

    def _on_readable(self) -> None:
        try:
            while True:
                self._dispatch(json.loads(self._c.recv()))
                if self._c.pending() == 0:
                    break
        except Exception as e:  # noqa: BLE001  (connection closed or protocol error: fail everything waiting)
            self._fail(e)

    def _dispatch(self, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "Transition":
            for m in msg["modifications"]:
                for q in self._subs.get(m["queryId"], []):
                    if m["type"] == "QueryUpdated":
                        q.put_nowait(m["value"])
                    elif m["type"] == "QueryFailed":
                        q.put_nowait(ConvexError(m["errorMessage"]))
        elif kind == "MutationResponse":
            fut = self._mutations.pop(msg["requestId"], None)
            if fut and not fut.done():
                if msg["success"]:
                    fut.set_result(msg["result"])
                else:
                    fut.set_exception(ConvexError(msg["result"]))
        elif kind in ("AuthError", "FatalError"):
            self._fail(ConvexError(msg.get("error", kind)))

    def _fail(self, exc: Exception) -> None:
        if self._closed:
            return
        for fut in self._mutations.values():
            if not fut.done():
                fut.set_exception(exc)
        for queues in self._subs.values():
            for q in queues:
                q.put_nowait(exc)
        self.close()

    async def watch(self, path: str, args: dict | None = None) -> AsyncIterator[Any]:
        qid = self._c.subscribe(path, json.dumps(args or {}))
        q: asyncio.Queue = asyncio.Queue()
        self._subs.setdefault(qid, []).append(q)
        try:
            while True:
                item = await q.get()
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            self._subs.pop(qid, None)
            if not self._closed:
                self._c.unsubscribe(qid)

    async def query(self, path: str, args: dict | None = None) -> Any:
        async for value in self.watch(path, args):
            return value

    async def mutation(self, path: str, args: dict | None = None) -> Any:
        rid = self._c.mutate(path, json.dumps(args or {}))
        fut = self._loop.create_future()
        self._mutations[rid] = fut
        return await fut

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._loop.remove_reader(self._c.fd())
        self._c.close()
