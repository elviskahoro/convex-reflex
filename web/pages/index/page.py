"""Task manager demo: Reflex UI, Convex backend.

Every piece of data on this page lives in Convex. Reflex state events are
thin pass-throughs to Convex queries/mutations (see `web/services`), and a
background task subscribes to the `list_tasks` program so edits made anywhere — another
browser tab, the Convex dashboard, `npx convex run` — appear here live.
"""

from __future__ import annotations

import asyncio
from typing import Any

import reflex as rx
from pydantic import BaseModel

from web.services import (
    is_configured,
    tasks_add,
    tasks_clear_completed,
    tasks_counts,
    tasks_list,
    tasks_remove,
    tasks_toggle,
    watch_counts,
    watch_tasks,
)


class Task(BaseModel):
    """Client-side shape of a Convex `tasks` document."""

    id: str
    text: str
    is_completed: bool


def _to_task(doc: dict[str, Any]) -> Task:
    return Task(
        id=doc["_id"],
        text=doc["text"],
        is_completed=doc["is_completed"],
    )


class IndexState(rx.State):
    tasks: list[Task] = []
    new_task_text: str = ""
    total: int = 0
    completed: int = 0
    remaining: int = 0
    error: str = ""
    convex_configured: bool = True
    live: bool = False

    @rx.event
    async def load(self):
        """on_load: fetch initial data, then start the live subscription."""
        self.convex_configured = is_configured()
        if not self.convex_configured:
            return
        await self._refresh()
        yield IndexState.watch_tasks
        yield IndexState.watch_counts

    async def _refresh(self) -> None:
        """Fallback read when the live watcher is not running: list and counts in one concurrent round."""
        try:
            docs, (remaining, completed) = await asyncio.gather(tasks_list(), tasks_counts())
        except Exception as exc:  # noqa: BLE001 — surface any Convex failure in the UI
            self.error = f"Convex error: {exc}"
            return
        self._apply(docs)
        self._set_counts(remaining, completed)
        self.error = ""

    def _apply(self, docs: list[dict[str, Any]]) -> None:
        self.tasks = [_to_task(d) for d in docs]

    def _set_counts(self, remaining: int, completed: int) -> None:
        """Totals come from the maintained Convex aggregate, not from the (page-limited) list."""
        self.remaining = remaining
        self.completed = completed
        self.total = remaining + completed

    @rx.event(background=True)
    async def watch_counts(self):
        try:
            async for remaining, completed in watch_counts():
                async with self:
                    self._set_counts(remaining, completed)
        except Exception:  # noqa: BLE001 — subscription failed / server shutdown
            pass

    @rx.event(background=True)
    async def watch_tasks(self):
        """Stream Convex pushes for `tasks:list` into this session's state.

        Uses `Database.watch` (`web/convex_orm/runtime.py`): one real Convex
        subscription shared by every session, duplicate pushes dropped, consumed
        with `async for` (the subscription's `__anext__` suspends on the event
        loop — never use the sync `next()`, which holds the GIL).
        """
        async with self:
            self.live = True
        try:
            async for result in watch_tasks():
                async with self:
                    self._apply(result["rows"])
        except Exception:  # noqa: BLE001 — subscription failed / server shutdown
            pass
        finally:
            async with self:
                self.live = False

    @rx.event
    async def add_task(self, form_data: dict):
        text = str(form_data.get("text", "")).strip()
        if not text:
            return
        try:
            await tasks_add(text)
        except Exception as exc:  # noqa: BLE001
            self.error = f"Convex error: {exc}"
            return
        self.new_task_text = ""
        if not self.live:
            await self._refresh()

    @rx.event
    async def toggle_task(self, task_id: str):
        await tasks_toggle(task_id)
        if not self.live:
            await self._refresh()

    @rx.event
    async def remove_task(self, task_id: str):
        await tasks_remove(task_id)
        if not self.live:
            await self._refresh()

    @rx.event
    async def clear_completed(self):
        await tasks_clear_completed()
        if not self.live:
            await self._refresh()


def task_row(task: Task) -> rx.Component:
    return rx.hstack(
        rx.checkbox(
            checked=task.is_completed,
            on_change=lambda _checked: IndexState.toggle_task(task.id),
            size="3",
        ),
        rx.text(
            task.text,
            size="4",
            text_decoration=rx.cond(task.is_completed, "line-through", "none"),
            color=rx.cond(task.is_completed, "var(--gray-9)", "var(--gray-12)"),
            flex="1",
        ),
        rx.icon_button(
            rx.icon("trash-2", size=16),
            on_click=IndexState.remove_task(task.id),
            variant="ghost",
            color_scheme="red",
            size="2",
        ),
        width="100%",
        align="center",
        padding="0.5em 0.75em",
        border_radius="8px",
        _hover={"background": "var(--gray-3)"},
    )


def stat(label: str, value: rx.Var) -> rx.Component:
    return rx.vstack(
        rx.text(value, size="6", weight="bold", color="var(--accent-9)"),
        rx.text(label, size="2", color="var(--gray-10)"),
        spacing="0",
        align="center",
    )


def setup_notice() -> rx.Component:
    return rx.callout(
        rx.vstack(
            rx.text("Convex is not configured yet."),
            rx.code("npm install && npx convex dev"),
            rx.text("then restart the app — CONVEX_URL is read from .env.local"),
            spacing="2",
            align="start",
        ),
        icon="triangle-alert",
        color_scheme="amber",
        width="100%",
    )


def page() -> rx.Component:
    return rx.container(
        rx.color_mode.button(position="top-right"),
        rx.vstack(
            rx.hstack(
                rx.heading("Tasks", size="8"),
                rx.badge(
                    rx.cond(IndexState.live, "live · convex", "convex"),
                    color_scheme=rx.cond(IndexState.live, "green", "gray"),
                    variant="soft",
                ),
                align="center",
                spacing="3",
            ),
            rx.text(
                "Reflex frontend, Convex backend — every event below is a "
                "Convex query or mutation.",
                size="3",
                color="var(--gray-10)",
            ),
            rx.cond(~IndexState.convex_configured, setup_notice()),
            rx.cond(
                IndexState.error != "",
                rx.callout(
                    IndexState.error,
                    icon="circle-x",
                    color_scheme="red",
                    width="100%",
                ),
            ),
            rx.hstack(
                stat("total", IndexState.total),
                stat("done", IndexState.completed),
                stat("remaining", IndexState.remaining),
                spacing="7",
                padding="0.5em 0",
            ),
            rx.form(
                rx.hstack(
                    rx.input(
                        name="text",
                        placeholder="Add a task (stored in Convex)…",
                        size="3",
                        flex="1",
                    ),
                    rx.button("Add", type="submit", size="3"),
                    width="100%",
                ),
                on_submit=IndexState.add_task,
                reset_on_submit=True,
                width="100%",
            ),
            rx.vstack(
                rx.foreach(IndexState.tasks, task_row),
                width="100%",
                spacing="1",
            ),
            rx.cond(
                IndexState.completed > 0,
                rx.button(
                    "Clear completed",
                    on_click=IndexState.clear_completed,
                    variant="soft",
                    color_scheme="gray",
                    size="2",
                ),
            ),
            spacing="4",
            width="100%",
            max_width="560px",
            margin="0 auto",
            padding_top="10vh",
        ),
    )
