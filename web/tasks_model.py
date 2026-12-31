"""The `tasks` table and the programs that run against it, defined in Python with convex-orm.

There is no hand-written Convex TypeScript for this app: every program below is traced to IR (convex_orm.model layer) and compiled to a
Convex function in `convex/generated.ts` (read-only programs become queries, programs that write become
mutations), and `convex/schema.ts` is generated from `Task`. Regenerate with `scripts/codegen.sh` after editing
this file; the generated files are committed.
"""

from __future__ import annotations

from typing import Optional

from convex_orm.model import Aggregate, Id, Require, Table, _, count, mutation, query, require, schema_ir
from convex_orm import Index


class Task(Table):
    __table__ = "tasks"
    text: str
    is_completed: bool
    by_completed = Index("is_completed")
    # Maintained inside every write transaction: exact totals without reading the task list.
    # shards=4 (GH75): each status counter is split over 4 rows so concurrent writers
    # (e.g. a burst of toggles, clear_completed batches) touch different documents;
    # reads sum the shards. NOTE: pre-shard counter rows carry no `shard` field and are
    # invisible to the sharded index, so deploying this requires one rebuild pass
    # (services.tasks_rebuild_counts) before/while counters are read.
    by_status = Aggregate(count, group_by="is_completed", shards=4)


class EmptyText(Require):
    code = "empty_text"


SCHEMA = schema_ir(Task)
PAGE = 100  # documents per read; Convex caps work per function. Subscription payload budget: see AGENTS.md "Subscription payloads"


@query(public=True)
def list_tasks():
    """Newest first, using Convex's built-in creation-time index."""
    return Task.where().order_by("-creation_time").limit(PAGE)


@query(public=True)
def open_count():
    return Task.by_status.get(False)


@query(public=True)
def done_count():
    return Task.by_status.get(True)


@query(public=True)
def status_counts():
    """Both totals in one bounded enumeration (GH76), sorted by group key:
    `[{"key": false, "value": open}, {"key": true, "value": done}]` (groups with no
    counter row are absent; callers read missing groups as 0). The limit counts
    counter *rows*, so with sharding it must cover shards x groups (2 x 4)."""
    return Task.by_status.all().limit(2 * Task.by_status.shards)


@query(public=True)
def verify_status(cursor: Optional[float] = None):
    """One bounded batch of drift between maintained counters and a fresh recount (GH73):
    `[{"key", "maintained", "recount"}]` for groups that disagree. Empty means that
    batch agrees; pass the next cursor to walk the whole table."""
    return Task.by_status.verify(PAGE, cursor)


@mutation(public=True, auth=True)
def rebuild_status_reset(cursor: Optional[float] = None):
    """Rebuild phase 1 (GH74): delete one bounded batch of counter rows.
    Returns `{hasMore, last}`; loop `cursor=last` until drained, then apply."""
    return Task.by_status.rebuild_reset(PAGE, cursor)


@mutation(public=True, auth=True)
def rebuild_status_apply(cursor: Optional[float] = None):
    """Rebuild phase 2 (GH74): rewrite counters for one bounded batch of tasks.
    Returns `{hasMore, last, groups}`. Drive both phases with
    `Database.rebuild_all` (see services.tasks_rebuild_counts)."""
    return Task.by_status.rebuild_apply(PAGE, cursor)


@mutation(public=True, auth=True)
def add_task(text: str):
    require(text != "", EmptyText)
    return Task.insert(text=text, is_completed=False).id  # callers get the new id without a read-back


@mutation(public=True, auth=True)
def toggle_task(id: Id[Task]):
    t = Task.get(id)
    t.update(is_completed=~_.is_completed)
    return ~t.is_completed  # the new value (t is the pre-update snapshot)


@mutation(public=True, auth=True)
def remove_task(id: Id[Task]):
    Task.get(id).delete()


@mutation(public=True, auth=True)
def clear_completed():
    """Delete up to PAGE completed tasks; returns has_more so the caller can loop."""
    rows = Task.where(is_completed=True).limit(PAGE)
    rows.delete()
    return rows.has_more
