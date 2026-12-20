"""Account page: shows the WorkOS AuthKit user, with sign-in / sign-out links."""

from __future__ import annotations

import reflex as rx

from web.auth import identity_from_cookie_header


class AccountState(rx.State):
    signed_in: bool = False
    email: str = ""
    name: str = ""
    organization_id: str = ""

    @rx.event
    def sign_in(self) -> rx.event.EventSpec:
        # A plain <a href="/auth/..."> is handled by Reflex's client-side router, which 404s: these
        # are server routes, so force a full-page navigation.
        return rx.call_script("window.location.assign('/auth/login')")

    @rx.event
    def sign_out(self) -> rx.event.EventSpec:
        return rx.call_script("window.location.assign('/auth/logout')")

    @rx.event
    def load(self) -> None:
        cookie = self.router.headers.cookie or ""
        who = identity_from_cookie_header(cookie)
        self.signed_in = who is not None
        self.email = who.email if who else ""
        self.name = who.name if who else ""
        self.organization_id = who.organization_id if who else ""


def page() -> rx.Component:
    return rx.el.main(
        rx.el.h1("Account (WorkOS AuthKit)", class_name="text-2xl font-semibold"),
        rx.cond(
            AccountState.signed_in,
            rx.el.div(
                rx.el.p("Signed in as ", AccountState.email, id="who"),
                rx.el.p("Name: ", AccountState.name),
                rx.el.p("Organization: ", AccountState.organization_id),
                rx.el.button("Sign out", on_click=AccountState.sign_out, id="sign-out", class_name="underline"),
                class_name="space-y-2",
            ),
            rx.el.button("Sign in", on_click=AccountState.sign_in, id="sign-in", class_name="underline"),
        ),
        class_name="mx-auto max-w-xl space-y-4 p-8",
    )
