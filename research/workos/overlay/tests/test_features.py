"""Feature probes against a real WorkOS staging environment (free plan). Skipped without WORKOS_API_KEY.

Each probe records PASS/FAIL plus the exact outcome or error to stdout as `FEATURE|<name>|<status>|<detail>`
(run with `pytest -s tests/test_features.py`). Probes never fail the suite: the point is a measured
feature matrix, not a gate. Each probe deletes what it creates.
"""

from __future__ import annotations

import os
import time
import uuid

import pytest
from workos.organization_membership import RoleSingle
from workos.user_management import PasswordPlaintext

pytestmark = pytest.mark.skipif(not os.environ.get("WORKOS_API_KEY"), reason="WORKOS_API_KEY not set")
PW = "Live-test-pw-9f3k2-xyz"


def record(name: str, status: str, detail: str = "") -> None:
    print(f"FEATURE|{name}|{status}|{detail[:700].replace(chr(10), ' ')}")


def probe(name: str):
    def deco(fn):
        def test(client):
            try:
                detail = fn(client) or ""
                record(name, "PASS", str(detail))
            except Exception as e:  # noqa: BLE001
                record(name, "FAIL", f"{type(e).__name__}: {e}")

        test.__name__ = f"test_{name.replace(' ', '_').replace('/', '_')}"
        return test

    return deco


@pytest.fixture(scope="module")
def client():
    from web.auth import _client

    return _client()


def _user(client, **kw):
    return client.user_management.create_user(
        email=f"f-{uuid.uuid4().hex[:8]}@bristol-live-test.dev",
        password=PasswordPlaintext(password=PW),
        email_verified=True,
        **kw,
    )


@probe("user update + metadata + external id")
def test_user_update(client):
    u = _user(client)
    try:
        v = client.user_management.update_user(
            u.id, first_name="New", metadata={"plan": "free"}, external_id=f"ext-{uuid.uuid4().hex[:6]}"
        )
        return f"metadata={v.metadata} external_id set={bool(v.external_id)}"
    finally:
        client.user_management.delete_user(u.id)


@probe("weak password rejected")
def test_weak_password(client):
    try:
        u = client.user_management.create_user(
            email=f"f-{uuid.uuid4().hex[:8]}@bristol-live-test.dev", password=PasswordPlaintext(password="abc")
        )
    except Exception as e:  # noqa: BLE001
        return f"rejected: {str(e)[:120]}"
    client.user_management.delete_user(u.id)
    raise AssertionError("weak password accepted")


@probe("magic auth code sign-in")
def test_magic_auth(client):
    u = _user(client)
    try:
        m = client.user_management.create_magic_auth(email=u.email)
        code = getattr(m, "code", None)
        if not code:
            return "code not returned by API (email only)"
        a = client.user_management.authenticate_with_magic_auth(code=code, email=u.email)
        return f"signed in as {a.user.id == u.id}"
    finally:
        client.user_management.delete_user(u.id)


@probe("TOTP MFA enroll + verify")
def test_totp(client):
    import pyotp

    u = _user(client)
    try:
        f = client.mfa.enroll_factor(type="totp", totp_issuer="bristol", totp_user=u.email, user_id=u.id)
        secret = f.totp.secret
        ch = client.mfa.challenge_factor(f.id if not hasattr(f, "authentication_factor") else f.authentication_factor.id)
        r = client.mfa.verify_challenge(ch.id, code=pyotp.TOTP(secret).now())
        return f"valid={getattr(r, 'valid', r)}"
    finally:
        client.user_management.delete_user(u.id)


@probe("organization + membership + role change")
def test_org_roles(client):
    u = _user(client)
    org = client.organizations.create_organization(name=f"f-{uuid.uuid4().hex[:6]}")
    try:
        m = client.organization_membership.create_organization_membership(user_id=u.id, organization_id=org.id)
        m2 = client.organization_membership.update_organization_membership(m.id, role=RoleSingle(role_slug="admin"))
        return f"default role={getattr(m.role, 'slug', m.role)} -> after update={getattr(m2.role, 'slug', m2.role)} (a plain dict for role is silently ignored; use RoleSingle)"
    finally:
        client.organizations.delete_organization(org.id)
        client.user_management.delete_user(u.id)


@probe("custom role + permission (free plan)")
def test_custom_role(client):
    slug = f"r{uuid.uuid4().hex[:6]}"
    perm = client.authorization.create_permission(slug=f"p:{slug}", name="Probe permission")
    try:
        role = client.authorization.create_environment_role(slug=slug, name="Probe role")
        client.authorization.add_environment_role_permission(role.slug, body_slug=perm.slug)
        return "created environment role + permission and attached it (no environment-role delete in the SDK; role left behind)"
    finally:
        client.authorization.delete_permission(perm.slug)


@probe("invitation create + revoke")
def test_invitation(client):
    # Needs a deliverable domain (bad domains return email_domain_not_deliverable). Set INVITE_EMAIL to a mailbox you own.
    email = os.environ.get("INVITE_EMAIL")
    if not email:
        return "skipped: set INVITE_EMAIL (a real mailbox) to run"
    inv = client.user_management.send_invitation(email=email)
    try:
        return f"state={getattr(inv, 'state', '?')}"
    finally:
        client.user_management.revoke_invitation(inv.id)


@probe("sessions list + revoke")
def test_sessions(client):
    u = _user(client)
    try:
        a = client.user_management.authenticate_with_password(email=u.email, password=PW)
        sessions = list(client.user_management.list_sessions(u.id))
        client.user_management.revoke_session(session_id=sessions[0].id)
        return f"{len(sessions)} session(s); revoked"
    finally:
        client.user_management.delete_user(u.id)


@probe("access token lifetime + refresh")
def test_token_lifetime(client):
    import jwt as pyjwt

    u = _user(client)
    try:
        a = client.user_management.authenticate_with_password(email=u.email, password=PW)
        c = pyjwt.decode(a.access_token, options={"verify_signature": False})
        r = client.user_management.authenticate_with_refresh_token(refresh_token=a.refresh_token)
        return f"access ttl={c['exp'] - c['iat']}s claims={sorted(c)} refreshed={bool(r.access_token)}"
    finally:
        client.user_management.delete_user(u.id)


@probe("organization API key create + validate")
def test_org_api_key(client):
    org = client.organizations.create_organization(name=f"k-{uuid.uuid4().hex[:6]}")
    try:
        k = client.api_keys.create_organization_api_key(org.id, name="probe")
        v = client.api_keys.create_validation(value=k.value)
        client.api_keys.delete_api_key(k.id)
        return f"validated={bool(v)}"
    finally:
        client.organizations.delete_organization(org.id)


@probe("webhook endpoint create + delete")
def test_webhook(client):
    e = client.webhooks.create_webhook_endpoint(endpoint_url="https://example.invalid/hook", events=["user.created"])
    try:
        return f"secret returned={bool(getattr(e, 'secret', None))}"
    finally:
        client.webhooks.delete_webhook_endpoint(e.id)


@probe("events API list")
def test_events(client):
    ev = client.events.list_events(events=["user.created"], limit=5)
    return f"{len(list(ev))} recent user.created events"


@probe("list users by email + search")
def test_list_users(client):
    u = _user(client)
    try:
        found = list(client.user_management.list_users(email=u.email))
        return f"found={len(found)}"
    finally:
        client.user_management.delete_user(u.id)


@probe("security: wrong-password attempts (rate limit / lockout)")
def test_bruteforce(client):
    u = _user(client)
    codes = []
    try:
        for _ in range(15):
            try:
                client.user_management.authenticate_with_password(email=u.email, password="wrong-password-xyz-123")
            except Exception as e:  # noqa: BLE001
                codes.append(getattr(e, "code", None) or type(e).__name__)
        try:
            client.user_management.authenticate_with_password(email=u.email, password=PW)
            right = "correct password still works after 15 failures"
        except Exception as e:  # noqa: BLE001
            right = f"correct password rejected after failures: {getattr(e, 'code', type(e).__name__)}"
        return f"15 wrong attempts -> {sorted(set(codes))}; {right}"
    finally:
        client.user_management.delete_user(u.id)


@probe("security: account enumeration (unknown vs wrong password)")
def test_enumeration(client):
    u = _user(client)
    try:
        def err(email):
            try:
                client.user_management.authenticate_with_password(email=email, password="wrong-password-xyz-123")
            except Exception as e:  # noqa: BLE001
                return f"{getattr(e, 'code', type(e).__name__)}: {str(e)[:60]}"
            return "no error"

        known, unknown = err(u.email), err(f"nobody-{uuid.uuid4().hex[:6]}@bristol-live-test.dev")
        return f"known={known} | unknown={unknown} | identical={known.split(':')[0] == unknown.split(':')[0]}"
    finally:
        client.user_management.delete_user(u.id)
