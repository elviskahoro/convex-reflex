"""The `tasks` table and the programs that run against it, defined in Python with convex-orm.

There is no hand-written Convex TypeScript for this app: every program below is traced to IR and compiled to a
Convex function in `convex/generated.ts` (read-only programs become queries, programs that write become
mutations), and `convex/schema.ts` is generated from `Task`. Regenerate with `scripts/codegen.sh` after editing
this file; the generated files are committed.
"""

from __future__ import annotations

from web.convex_orm import Index, Table, mutation, schema_ir


class Task(Table):
    __table__ = "tasks"
    text: str
    is_completed: bool
    by_completed = Index("is_completed")


SCHEMA = schema_ir(Task)
PAGE = 500  # documents per read; Convex caps work per function


@mutation
def list_tasks(m):
    """Newest first, using Convex's built-in creation-time index."""
    return m.read(Task).index("by_creation_time").desc().take(PAGE)


@mutation
def add_task(m, text: str):
    m.require(text != "", "empty_text")
    m.insert(Task, text=text, is_completed=False)


@mutation
def toggle_task(m, id: str):
    t = m.get(Task, id)
    m.patch(t, is_completed=~t.is_completed)


@mutation
def remove_task(m, id: str):
    m.delete(m.get(Task, id))


@mutation
def clear_completed(m):
    """Delete up to PAGE completed tasks; returns has_more so the caller can loop."""
    rows = m.read(Task).index("by_completed").eq(True).take(PAGE)
    with m.foreach(rows, "r") as (r, _i):
        m.delete(r)
    return rows.has_more

