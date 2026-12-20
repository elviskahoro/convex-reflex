"""`ConvexLive`: a Reflex wrapper around the Convex JS client (`assets/convex_live.jsx`).

The component subscribes to a Convex query from the browser and calls `on_data` with every result. Pair it with
`ClientStateVar` so the results live in the browser and never pass through the Python server:

    tasks = ClientStateVar.create("tasks", [])
    ConvexLive.create(url=..., fn="generated:list_tasks", on_data=lambda r: tasks.set_value(r))
"""

from __future__ import annotations

from typing import Any

import reflex as rx
from reflex.vars.function import FunctionVar
from reflex.event import EventHandler, passthrough_event_spec


class ConvexLive(rx.Component):
    library = "$/public/convex_live"
    lib_dependencies: list[str] = ["convex@^1.17.0"]
    tag = "ConvexLive"
    is_default = True

    url: rx.Var[str]
    fn: rx.Var[str]
    args: rx.Var[dict[str, Any]] = {}  # type: ignore[assignment]
    on_data: EventHandler[passthrough_event_spec(Any)]
    on_error: EventHandler[passthrough_event_spec(str)]


def convex_mutation(url: rx.Var, fn: str, repeat_while: bool = False, **args: Any) -> rx.event.EventSpec:
    """Client-side event: run Convex mutation `fn` from the browser (never reaches the Python server).

    Argument values may be Vars (e.g. a row field in `rx.foreach`). `repeat_while=True` re-runs the mutation while it
    returns truthy (batched deletes returning `has_more`)."""
    call = rx.Var("window.convexCall").to(FunctionVar).call(url, fn, rx.Var.create(args), repeat_while)
    return rx.run_script(call)
