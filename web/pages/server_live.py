"""`/server-live`: the task list subscribed from Python through the Mojo engine, pushed to the browser as row-level deltas.

Contrast with `/` (browser-direct subscriptions): here Reflex state carries only the latest delta, so one changed task
sends one row to the browser however long the list is. `full_bytes` vs `delta_bytes` show the saving."""

from __future__ import annotations

import json
import uuid
from typing import Any

import reflex as rx
from reflex.experimental.client_state import ClientStateVar

from web.components.delta_list import DeltaList
from web.services import native_feed

ROWS = ClientStateVar.create("server_live_rows", [])


class ServerLiveState(rx.State):
    available: bool = True
    run_id: str = ""      # the newest feed owns the state; an older one (e.g. before a page reload) exits
    seq: int = 0
    delta: str = ""
    full_bytes: int = 0   # what re-sending the whole list each time would have cost
    delta_bytes: int = 0  # what was actually sent

    @rx.event(background=True)
    async def start(self):
        me = uuid.uuid4().hex
        async with self:
            self.available = native_feed.available()
            if not self.available:
                return
            self.run_id = me
            self.delta_bytes = self.full_bytes = 0
        async for value, delta in native_feed.delta_feed("generated:list_tasks"):
            if delta is None:
                continue
            payload = json.dumps(delta)
            async with self:
                if self.run_id != me:
                    return
                self.seq += 1
                self.delta = payload
                self.full_bytes += len(json.dumps(value))
                self.delta_bytes += len(payload)


def page() -> rx.Component:
    return rx.container(
        ROWS,
        DeltaList.create(seq=ServerLiveState.seq, delta=ServerLiveState.delta, on_rows=lambda r: ROWS.set_value(r)),
        rx.vstack(
            rx.heading("Server-subscribed tasks", size="7"),
            rx.text("Subscribed from Python through the Mojo engine; the browser receives row-level deltas.", color="var(--gray-10)"),
            rx.cond(~ServerLiveState.available, rx.callout("Native engine not built: run scripts/build_native.sh", color_scheme="amber")),
            rx.hstack(
                rx.badge(f"sent {ServerLiveState.delta_bytes} B", color_scheme="green"),
                rx.badge(f"full-list resend would be {ServerLiveState.full_bytes} B", color_scheme="gray"),
            ),
            rx.foreach(ROWS.value.to(list[dict[str, Any]]), lambda t: rx.text(t["text"])),
            spacing="3",
            align="start",
            padding_top="2em",
        ),
    )
