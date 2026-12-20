"""Sentry smoke-test page. Only registered when SENTRY_DEBUG_PAGE=1 (see web/web.py)."""

from __future__ import annotations

import reflex as rx


class SentryDebugState(rx.State):
    def raise_backend_error(self):
        raise RuntimeError("sentry-debug: error inside a Reflex event handler")


def page() -> rx.Component:
    return rx.vstack(
        rx.heading("Sentry debug"),
        rx.button(
            "Raise in event handler",
            id="backend-error",
            on_click=SentryDebugState.raise_backend_error,
        ),
        rx.button(
            "Raise in browser",
            id="browser-error",
            on_click=rx.call_script(
                "setTimeout(() => { throw new Error('sentry-debug: uncaught browser error') }, 0)"
            ),
        ),
        padding="2em",
    )
