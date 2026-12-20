"""`DeltaList`: rebuilds a list in the browser from row-level deltas pushed by the Reflex server (`assets/delta_list.jsx`)."""

from __future__ import annotations

from typing import Any

import reflex as rx
from reflex.event import EventHandler, passthrough_event_spec


class DeltaList(rx.Component):
    library = "$/public/delta_list"
    tag = "DeltaList"
    is_default = True

    seq: rx.Var[int]
    delta: rx.Var[str]
    on_rows: EventHandler[passthrough_event_spec(Any)]
