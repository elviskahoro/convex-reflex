"""Task manager demo: Reflex UI, Convex backend.

Every piece of data on this page lives in Convex. Reads are live subscriptions opened by the browser directly
against Convex (`ConvexLive`), so no Python process sits in the data path. Mutations run from the browser too
(`convex_mutation`). Reflex state only tells the browser which deployment to use.
"""

from __future__ import annotations

import os
from typing import Any

import reflex as rx
from reflex.experimental.client_state import ClientStateVar

from web.components.convex_live import ConvexLive, convex_mutation
from web.services import is_configured


class IndexState(rx.State):
    """Server-side state holds only the deployment URL. Live data never touches it: the browser subscribes to
    Convex directly (`ConvexLive` + client state vars below)."""

    convex_configured: bool = True
    convex_url: str = ""

    @rx.event
    async def load(self):
        """on_load: tell the browser which Convex deployment to subscribe to."""
        self.convex_configured = is_configured()
        self.convex_url = os.getenv("CONVEX_URL", "") if self.convex_configured else ""


# Live Convex data, held in the browser (React state) and fed straight from Convex subscriptions.
TASKS = ClientStateVar.create("convex_tasks", [])
OPEN = ClientStateVar.create("convex_open", 0)
DONE = ClientStateVar.create("convex_done", 0)
ERROR = ClientStateVar.create("convex_error", "")


def live_data() -> rx.Component:
    """Browser-side subscriptions (no Python in the path). Rendered once the deployment URL is known."""
    return rx.cond(
        IndexState.convex_url != "",
        rx.fragment(
            ConvexLive.create(
                url=IndexState.convex_url,
                fn="generated:list_tasks",
                on_data=lambda r: TASKS.set_value(r.to(dict[str, Any])["rows"]),
                on_error=lambda e: ERROR.set_value(e),
            ),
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
        TASKS, OPEN, DONE, ERROR,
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
                ERROR.value.to(str) != "",
                rx.callout(
                    ERROR.value,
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
                on_submit=lambda form: convex_mutation(IndexState.convex_url, "generated:add_task", text=form.to(dict[str, str])["text"].to(str).strip()),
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
                    on_click=convex_mutation(IndexState.convex_url, "generated:clear_completed", repeat_while=True),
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
