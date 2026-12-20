"""Task manager demo: Reflex UI, Convex backend.

Every piece of data on this page lives in Convex. Reads are live subscriptions opened by the browser directly
against Convex (`ConvexLive`), so no Python process sits in the data path; Reflex state events are thin
pass-throughs to Convex mutations (see `web/services`).
"""

from __future__ import annotations

import os
from typing import Any

import reflex as rx
from reflex.experimental.client_state import ClientStateVar

from web.components.convex_live import ConvexLive, convex_mutation
from web.services import (
    is_configured,
    tasks_add,
    tasks_clear_completed,
    tasks_remove,
    tasks_toggle,
)


class IndexState(rx.State):
    """Server-side state is only session/UI concerns and mutations. Live data never touches it: the browser
    subscribes to Convex directly (`ConvexLive` + client state vars below)."""

    new_task_text: str = ""
    error: str = ""
    convex_configured: bool = True
    convex_url: str = ""

    @rx.event
    async def load(self):
        """on_load: tell the browser which Convex deployment to subscribe to."""
        self.convex_configured = is_configured()
        self.convex_url = os.getenv("CONVEX_URL", "") if self.convex_configured else ""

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
        self.error = ""
        self.new_task_text = ""

    @rx.event
    async def toggle_task(self, task_id: str):
        await tasks_toggle(task_id)

    @rx.event
    async def remove_task(self, task_id: str):
        await tasks_remove(task_id)

    @rx.event
    async def clear_completed(self):
        await tasks_clear_completed()


# Live Convex data, held in the browser (React state) and fed straight from Convex subscriptions.
TASKS = ClientStateVar.create("convex_tasks", [])
OPEN = ClientStateVar.create("convex_open", 0)
DONE = ClientStateVar.create("convex_done", 0)


def live_data() -> rx.Component:
    """Browser-side subscriptions (no Python in the path). Rendered once the deployment URL is known."""
    return rx.cond(
        IndexState.convex_url != "",
        rx.fragment(
            ConvexLive.create(url=IndexState.convex_url, fn="generated:list_tasks", on_data=lambda r: TASKS.set_value(r.to(dict[str, Any])["rows"])),
            ConvexLive.create(url=IndexState.convex_url, fn="generated:open_count", on_data=lambda r: OPEN.set_value(r)),
            ConvexLive.create(url=IndexState.convex_url, fn="generated:done_count", on_data=lambda r: DONE.set_value(r)),
        ),
    )


def task_row(task: rx.Var) -> rx.Component:
    return rx.hstack(
        rx.checkbox(
            checked=task["is_completed"],
            on_change=lambda _c: convex_mutation(IndexState.convex_url, "generated:toggle_task", id=task["_id"]),
            size="3",
        ),
        rx.text(
            task["text"],
            size="4",
            text_decoration=rx.cond(task["is_completed"], "line-through", "none"),
            color=rx.cond(task["is_completed"], "var(--gray-9)", "var(--gray-12)"),
            flex="1",
        ),
        rx.icon_button(
            rx.icon("trash-2", size=16),
            on_click=convex_mutation(IndexState.convex_url, "generated:remove_task", id=task["_id"]),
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
        TASKS, OPEN, DONE,
        live_data(),
        rx.color_mode.button(position="top-right"),
        rx.vstack(
            rx.hstack(
                rx.heading("Tasks", size="8"),
                rx.badge("live · convex", color_scheme="green", variant="soft"),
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
                stat("total", OPEN.value.to(int) + DONE.value.to(int)),
                stat("done", DONE.value),
                stat("remaining", OPEN.value),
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
                on_submit=lambda form: convex_mutation(IndexState.convex_url, "generated:add_task", text=form.to(dict[str, str])["text"]),
                reset_on_submit=True,
                width="100%",
            ),
            rx.vstack(
                rx.foreach(TASKS.value.to(list[dict[str, Any]]), task_row),
                width="100%",
                spacing="1",
            ),
            rx.cond(
                DONE.value > 0,
                rx.button(
                    "Clear completed",
                    on_click=convex_mutation(IndexState.convex_url, "generated:clear_completed"),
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
