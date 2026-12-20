"""WorkOS AuthKit login for the Reflex app: hosted sign-in, sealed-session cookie, no frontend SDK.

Flow: /auth/login redirects to AuthKit; AuthKit redirects to /auth/callback?code=...; the
callback exchanges the code, seals the session into the `wos-session` cookie and redirects to
/account. The Reflex state reads that cookie from the websocket handshake headers.

Env: WORKOS_API_KEY, WORKOS_CLIENT_ID, WORKOS_COOKIE_PASSWORD (a Fernet key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`; arbitrary 32+ char strings fail), WORKOS_REDIRECT_URI
(defaults to <request origin>/auth/callback).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from http.cookies import SimpleCookie

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route
from workos import WorkOSClient
from workos.session import seal_session_from_auth_response

COOKIE = "wos-session"


def _client() -> WorkOSClient:
    return WorkOSClient(
        api_key=os.environ["WORKOS_API_KEY"],
        client_id=os.environ["WORKOS_CLIENT_ID"],
    )


def _password() -> str:
    return os.environ["WORKOS_COOKIE_PASSWORD"]


def _redirect_uri(request: Request) -> str:
    return os.environ.get("WORKOS_REDIRECT_URI") or str(request.base_url).rstrip("/") + "/auth/callback"


@dataclass(frozen=True)
class Identity:
    user_id: str
    email: str
    name: str
    organization_id: str


def identity_from_cookie_header(cookie_header: str) -> Identity | None:
    """Return the signed-in user from a raw Cookie header, or None."""
    jar: SimpleCookie = SimpleCookie()
    jar.load(cookie_header or "")
    morsel = jar.get(COOKIE)
    if morsel is None:
        return None
    result = _client().user_management.authenticate_with_session_cookie(
        session_data=morsel.value,
        cookie_password=_password(),
    )
    if not getattr(result, "authenticated", False):
        return None
    user = getattr(result, "user", None) or {}
    if not isinstance(user, dict):  # the SDK returns a plain dict here; tolerate an object too
        user = {k: getattr(user, k, None) for k in ("id", "email", "first_name", "last_name")}
    return Identity(
        user_id=user.get("id") or "",
        email=user.get("email") or "",
        name=" ".join(filter(None, [user.get("first_name"), user.get("last_name")])),
        organization_id=getattr(result, "organization_id", None) or "",
    )


async def login(request: Request) -> RedirectResponse:
    url = _client().user_management.get_authorization_url(
        provider="authkit",
        redirect_uri=_redirect_uri(request),
    )
    return RedirectResponse(url)


async def callback(request: Request) -> RedirectResponse:
    code = request.query_params.get("code")
    if not code:
        return RedirectResponse("/account?error=missing_code")
    auth = _client().user_management.authenticate_with_code(code=code)
    sealed = seal_session_from_auth_response(
        access_token=auth.access_token,
        refresh_token=auth.refresh_token,
        user=auth.user.to_dict(),
        cookie_password=_password(),
    )
    response = RedirectResponse("/account")
    response.set_cookie(COOKIE, sealed, httponly=True, secure=request.url.scheme == "https", samesite="lax", path="/")
    return response


def _origin(request: Request) -> str:
    """Public origin of the app; WORKOS_REDIRECT_URI wins because proxies hide https."""
    configured = os.environ.get("WORKOS_REDIRECT_URI")
    if configured:
        return configured.removesuffix("/auth/callback")
    return str(request.base_url).rstrip("/")


async def logout(request: Request) -> RedirectResponse:
    """Clear our cookie AND end the AuthKit session; clearing the cookie alone leaves the hosted
    session alive, so the next /auth/login would sign the user straight back in."""
    return_to = _origin(request) + "/logged-out"
    target = return_to
    morsel = SimpleCookie(request.headers.get("cookie", "")).get(COOKIE)
    if morsel is not None:
        try:
            result = _client().user_management.authenticate_with_session_cookie(
                session_data=morsel.value, cookie_password=_password()
            )
            session_id = getattr(result, "session_id", None)
            if getattr(result, "authenticated", False) and session_id:
                target = _client().user_management.get_logout_url(session_id=session_id, return_to=return_to)
        except Exception:  # noqa: BLE001  # a bad or expired cookie should still log out locally
            target = return_to
    response = RedirectResponse(target)
    response.delete_cookie(COOKIE, path="/")
    return response


def routes() -> list[Route]:
    return [
        Route("/auth/login", login),
        Route("/auth/callback", callback),
        Route("/auth/logout", logout),
    ]
