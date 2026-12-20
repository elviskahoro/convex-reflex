"""Python-side live subscription through the Mojo engine, yielding row-level deltas.

Used by pages that must stay Python-subscribed (the main page reads browser-direct). The engine is optional: when the
`convexnative` extension is not built, `available()` is False and callers show a notice."""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator
from typing import Any

_NATIVE_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "native")


def available() -> bool:
    return os.path.exists(os.path.join(os.environ.get("CONVEXNATIVE_PATH", _NATIVE_DIR), "convexnative.so"))


async def delta_feed(fn: str, args: dict | None = None) -> AsyncIterator[tuple[Any, dict | None]]:
    """Yield `(full_value, delta)` for each distinct result of query `fn` (identical re-pushes are dropped)."""
    if _NATIVE_DIR not in sys.path:
        sys.path.insert(0, _NATIVE_DIR)
    from convex_native import NativeClient  # noqa: PLC0415  (needs the built extension)
    from deltas import DeltaStream  # noqa: PLC0415

    client = await NativeClient.connect(os.environ["CONVEX_URL"])
    try:
        async for item in DeltaStream(client.watch(fn, args)):
            yield item
    finally:
        client.close()
