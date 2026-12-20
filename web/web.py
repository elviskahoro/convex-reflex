from __future__ import annotations

import os

import reflex as rx

from web.components.auth import routes as auth_routes
from web.pages.account import AccountState, logged_out_page, page as account_page
from web.pages.index import page
from web.pages.index.page import IndexState
from web.pages.server_live import ServerLiveState, page as server_live_page
from web.sentry import (
    backend_exception_handler,
    head_components,
    init_sentry,
)

init_sentry()

app = rx.App(
    head_components=head_components(),
    backend_exception_handler=backend_exception_handler,
    stylesheets=[
        "https://fonts.googleapis.com/css2?family=Oxanium:wght@200..800&display=swap",
        "/globals.css",
    ],
)
app.add_page(
    component=page,
    route="/",
    title="Convex × Reflex",
    description="Reflex frontend with Convex as the primary backend",
    image="favicon",
    on_load=IndexState.load,
    meta=[{"author": "elvis kahoro"}],
)
app.add_page(
    component=account_page,
    route="/account",
    title="Account",
    on_load=AccountState.load,
)
app.add_page(
    component=server_live_page,
    route="/server-live",
    title="Server-subscribed tasks",
    on_load=ServerLiveState.start,
)
app.add_page(component=logged_out_page, route="/logged-out", title="Signed out")

# WorkOS AuthKit server routes (/auth/login, /auth/callback, /auth/logout).
if app._api is not None:  # no public Reflex hook to add Starlette routes
    app._api.routes.extend(auth_routes())

if os.environ.get("SENTRY_DEBUG_PAGE") == "1":
    from web.pages.sentry_debug import page as sentry_debug_page

    app.add_page(component=sentry_debug_page, route="/sentry-debug", title="Sentry debug")
