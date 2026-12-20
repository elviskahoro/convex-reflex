"""Live checks against a real WorkOS staging environment. Skipped unless WORKOS_API_KEY is set.

Creates a throwaway user (with password) and organization, signs in through the real API,
seals the session the same way the callback route does, and runs it through web.auth.
"""

from __future__ import annotations

import os
import time
import uuid

import pytest
from workos.user_management import PasswordPlaintext

pytestmark = pytest.mark.skipif(not os.environ.get("WORKOS_API_KEY"), reason="WORKOS_API_KEY not set")

PASSWORD = "Live-test-pw-9f3k2-xyz"


@pytest.fixture(scope="module")
def client():
    from web.auth import _client

    return _client()


@pytest.fixture(scope="module")
def user(client):
    tag = uuid.uuid4().hex[:8]
    u = client.user_management.create_user(
        email=f"live-{tag}@bristol-live-test.dev", password=PasswordPlaintext(password=PASSWORD), first_name="Live", last_name="Test", email_verified=True
    )
    yield u
    client.user_management.delete_user(u.id)


def _cookie(client, user, organization_id: str | None = None) -> str:
    from workos.session import seal_session_from_auth_response

    auth = client.user_management.authenticate_with_password(email=user.email, password=PASSWORD)
    if organization_id:  # org-scoped session: re-issue tokens for that organization
        auth = client.user_management.authenticate_with_refresh_token(
            refresh_token=auth.refresh_token, organization_id=organization_id
        )
    sealed = seal_session_from_auth_response(
        access_token=auth.access_token,
        refresh_token=auth.refresh_token,
        user=auth.user.to_dict(),
        cookie_password=os.environ["WORKOS_COOKIE_PASSWORD"],
    )
    return f"wos-session={sealed}"


def test_real_session_verifies(client, user) -> None:
    from web import auth

    cookie = _cookie(client, user)
    t0 = time.perf_counter()
    ident = auth.identity_from_cookie_header(cookie)
    print(f"workos verify (sealed cookie, no extra call): {time.perf_counter() - t0:.3f}s")
    assert ident is not None
    assert ident.user_id == user.id
    assert ident.name == "Live Test"
    assert ident.email == user.email


def test_tampered_cookie_rejected(client, user) -> None:
    from web import auth

    cookie = _cookie(client, user)
    assert auth.identity_from_cookie_header(cookie[:-4] + "AAAA") is None


def test_org_claim_in_session(client, user) -> None:
    from web import auth

    org = client.organizations.create_organization(name=f"live-{uuid.uuid4().hex[:6]}")
    try:
        client.organization_membership.create_organization_membership(user_id=user.id, organization_id=org.id)
        ident = auth.identity_from_cookie_header(_cookie(client, user, organization_id=org.id))
        print(f"workos org_id in session: {ident.organization_id!r}")
        assert ident is not None and ident.organization_id == org.id
    finally:
        client.organizations.delete_organization(org.id)
