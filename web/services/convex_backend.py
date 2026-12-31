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

from convex_orm.live import UNSET, LiveQuery
from convex_orm.runtime import Database

from web.tasks_model import (
    add_task,
    clear_completed,
    list_tasks,
    open_count,
    done_count,
    rebuild_status_apply,
    rebuild_status_reset,
    remove_task,
    status_counts,
    toggle_task,
    verify_status,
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


def _rows_of(result: Any) -> list[Any]:
    """Rows-shaped program result: `{"rows": [...], "hasMore": bool}` from the
    emitter (a bare list is also accepted)."""
    if isinstance(result, dict):
        return result.get("rows", [])
    return result


def _counts_from_entries(entries: Any) -> tuple[int, int]:
    """(open, done) from a `status_counts` enumeration (GH76): `{key, value}`
    entries sorted by key, groups without a counter row absent (read as 0)."""
    counts = {bool(entry["key"]): int(entry["value"]) for entry in _rows_of(entries)}
    return counts.get(False, 0), counts.get(True, 0)


async def tasks_counts(db: Any = None) -> tuple[int, int]:
    """(open, done) from the maintained (sharded) aggregate in one enumeration
    query, exact regardless of list size."""
    return _counts_from_entries(await (db or database()).query(status_counts))


async def tasks_verify_counts(db: Any = None) -> list[dict[str, Any]]:
    """Drift in the first bounded batch: maintained counters vs a fresh recount
    (GH73). Empty means that batch agrees; a non-empty list means run
    `tasks_rebuild_counts`."""
    return _rows_of(await (db or database()).query(verify_status, cursor=None))


async def tasks_rebuild_counts(db: Any = None) -> dict[str, int]:
    """Full bounded-batch counter rebuild (GH74): reset all counter rows, then
    recount every task into fresh (shard-0) counters, one transaction per batch.
    Required once when deploying the sharded aggregate over unsharded rows."""
    return await (db or database()).rebuild_all(rebuild_status_reset, rebuild_status_apply)


async def watch_counts(db: Any = None) -> AsyncIterator[tuple[int, int]]:
    """Live (open, done): merges the two aggregate subscriptions, yielding on every
    distinct pair. Subscriptions are owned by `LiveQuery`s (GH77), so leaving the
    loop closes both channels; `Database.watch` still shares/tears down the
    underlying Convex subscriptions by refcount."""
    db = db or database()
    queries = [LiveQuery(db, open_count), LiveQuery(db, done_count)]
    for q in queries:
        await q.start()
    last_pair: tuple[int, int] | None = None
    seen: list[Any] = [UNSET, UNSET]
    try:
        while True:
            await asyncio.sleep(0.01)  # LiveQuery exposes latest value, not a change event
            values = [q.value for q in queries]
            if values == seen:
                continue
            seen = values
            if UNSET in values:
                continue
            pair = (int(values[0]), int(values[1]))
            if pair != last_pair:
                last_pair = pair
                yield pair
    finally:
        for q in queries:
            await q.aclose()
