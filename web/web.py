from __future__ import annotations

import reflex as rx

from web.pages.index import page
from web.pages.index.page import IndexState

app = rx.App()
app.add_page(
    component=page,
    route="/",
    title="Convex × Reflex",
    description="Reflex frontend with Convex as the primary backend",
    image="favicon",
    on_load=IndexState.load,
    meta=[
        {
            "author": "elvis kahoro",
        },
    ],
)
