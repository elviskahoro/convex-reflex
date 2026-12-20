"""Offline checks for web.auth: routes exist and a bad cookie is rejected without network."""

from __future__ import annotations

from web import auth


def test_routes_registered() -> None:
    assert {r.path for r in auth.routes()} == {"/auth/login", "/auth/callback", "/auth/logout"}


def test_no_cookie_is_signed_out() -> None:
    assert auth.identity_from_cookie_header("") is None
    assert auth.identity_from_cookie_header("other=1") is None
