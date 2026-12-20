"""Landing page after sign-out."""

from __future__ import annotations

import reflex as rx


def page() -> rx.Component:
    return rx.el.main(
        rx.el.h1("You are signed out", class_name="text-2xl font-semibold", id="signed-out"),
        rx.el.button("Sign in again", on_click=rx.call_script("window.location.assign('/auth/login')"), class_name="underline"),
        class_name="mx-auto max-w-xl space-y-4 p-8",
    )
