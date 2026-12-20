"""WorkOS AuthKit backend: hosted sign-in, sealed session cookie, Python verification."""

from __future__ import annotations

from .identity import Identity
from .workos import identity_from_cookie_header, routes

__all__ = ["Identity", "identity_from_cookie_header", "routes"]
