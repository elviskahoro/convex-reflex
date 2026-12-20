"""Convex service layer: the single gateway between Reflex and data.

All Reflex state events call these functions instead of touching a database or HTTP API directly.
They are thin wrappers over convex-orm programs (`tasks_model.py`),
compiled to Convex functions in `convex/generated.ts`. Live updates come from `Database.watch`, which shares one
Convex subscription per distinct program+args across every session in the process and drops duplicate pushes.
"""

from __future__ import annotations

import asyncio
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, AsyncIterator

from dotenv import load_dotenv

from convex_orm.runtime import Database

from web.tasks_model import (
    add_task,
    clear_completed,
    done_count,
    list_tasks,
    open_count,
    remove_task,
    toggle_task,
)

# Anchor to the repo root so `reflex run` works from any cwd.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(_PROJECT_ROOT / ".env.local")


def is_configured() -> bool:
    """True when a Convex deployment URL is available."""
    return bool(os.getenv("CONVEX_URL"))


@lru_cache(maxsize=1)
def database() -> Database:
    url = os.getenv("CONVEX_URL")
    if not url:
        msg = (
            "CONVEX_URL is not set. Run `npx convex dev` once to provision a "
            "deployment, then ensure .env.local contains CONVEX_URL."
        )
        raise RuntimeError(msg)
    return Database(url)


# ---------------------------------------------------------------------------
# Async wrappers (convex-orm programs in tasks_model.py)
# ---------------------------------------------------------------------------


async def tasks_list() -> list[dict[str, Any]]:
    return (await database().query(list_tasks))["rows"]


async def tasks_add(text: str) -> str:
    """Returns the new task's id."""
    return await database().mutate(add_task, text=text)


async def tasks_toggle(task_id: str) -> bool:
    """Returns the new `is_completed` value."""
    return await database().mutate(toggle_task, id=task_id)


async def tasks_remove(task_id: str) -> None:
    await database().mutate(remove_task, id=task_id)


async def tasks_clear_completed() -> None:
    """Delete completed tasks in batches (each batch is one atomic transaction)."""
    while await database().mutate(clear_completed):
        pass


def watch_tasks() -> AsyncIterator[dict[str, Any]]:
    """Live results of `list_tasks`: one dict {"rows": [...], "hasMore": bool} per distinct snapshot."""
    return database().watch(list_tasks)


async def tasks_counts() -> tuple[int, int]:
    """(open, done) from the maintained aggregate, exact regardless of list size (two calls, pipelined)."""
    db = database()
    remaining, completed = await asyncio.gather(db.query(open_count), db.query(done_count))
    return int(remaining), int(completed)


async def watch_counts() -> AsyncIterator[tuple[int, int]]:
    """Live (open, done): merges the two aggregate subscriptions, yielding on every distinct pair."""
    latest: list[int | None] = [None, None]
    wake: asyncio.Queue[None] = asyncio.Queue(maxsize=1)

    async def pump(i: int, program: Any) -> None:
        async for value in database().watch(program):
            latest[i] = int(value)
            if wake.empty():
                wake.put_nowait(None)

    tasks = [asyncio.create_task(pump(0, open_count)), asyncio.create_task(pump(1, done_count))]
    last = None
    try:
        while True:
            await wake.get()
            if None in latest:
                continue
            pair = (latest[0], latest[1])
            if pair != last:
                last = pair
                yield pair  # type: ignore[misc]
    finally:
        for t in tasks:
            t.cancel()
