"""More WorkOS feature probes (batch 2). Same conventions as test_features.py: records FEATURE| lines, never fails.

Run with `pytest -s tests/test_features2.py`. Needs WORKOS_API_KEY; `--with bcrypt pyjwt`.
"""

from __future__ import annotations

import os
import uuid

import pytest
from workos.user_management import PasswordPlaintext

from tests.test_features import PW, _user, client, probe  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("WORKOS_API_KEY"), reason="WORKOS_API_KEY not set")


@probe("user import with a bcrypt password hash")
def test_import_hash(client):
    import bcrypt
    from workos.user_management import PasswordHashed

    h = bcrypt.hashpw(PW.encode(), bcrypt.gensalt()).decode()
    u = client.user_management.create_user(
        email=f"imp-{uuid.uuid4().hex[:8]}@bristol-live-test.dev",
        password=PasswordHashed(password_hash=h, password_hash_type="bcrypt"),
        email_verified=True,
    )
    try:
        client.user_management.authenticate_with_password(email=u.email, password=PW)
        return "imported user signs in with the original password"
    finally:
        client.user_management.delete_user(u.id)


@probe("change password via update_user")
def test_change_password(client):
    u = _user(client)
    try:
        new = "Changed-pw-7h2q9-abc"
        client.user_management.update_user(u.id, password=PasswordPlaintext(password=new))
        client.user_management.authenticate_with_password(email=u.email, password=new)
        try:
            client.user_management.authenticate_with_password(email=u.email, password=PW)
            return "new password works; OLD password STILL works"
        except Exception:  # noqa: BLE001
            return "new password works; old password rejected"
    finally:
        client.user_management.delete_user(u.id)


@probe("email verification flag toggle")
def test_email_verified(client):
    u = client.user_management.create_user(
        email=f"ev-{uuid.uuid4().hex[:8]}@bristol-live-test.dev", password=PasswordPlaintext(password=PW)
    )
    try:
        before = u.email_verified
        after = client.user_management.update_user(u.id, email_verified=True).email_verified
        return f"email_verified {before} -> {after} (unverified password users hit a verification step at sign-in)"
    finally:
        client.user_management.delete_user(u.id)


@probe("unverified user sign-in behaviour")
def test_unverified_signin(client):
    u = client.user_management.create_user(
        email=f"uv-{uuid.uuid4().hex[:8]}@bristol-live-test.dev", password=PasswordPlaintext(password=PW)
    )
    try:
        client.user_management.authenticate_with_password(email=u.email, password=PW)
        return "unverified user signed in without a verification step"
    except Exception as e:  # noqa: BLE001
        return f"blocked: {getattr(e, 'code', type(e).__name__)} ({str(e)[:80]})"
    finally:
        client.user_management.delete_user(u.id)


@probe("Vault: store, read, list, delete a secret")
def test_vault(client):
    name = f"probe-{uuid.uuid4().hex[:6]}"
    obj = client.vault.create_kv(name=name, value="s3cret", key_context={"probe": "true"})
    try:
        got = client.vault.get_kv(obj.id)
        return f"stored+read back; value={getattr(got, 'value', '?')!r}"
    finally:
        client.vault.delete_kv(obj.id)


@probe("audit logs: schema + event")
def test_audit(client):
    org = client.organizations.create_organization(name=f"al-{uuid.uuid4().hex[:6]}")
    try:
        action = f"probe.ran{uuid.uuid4().hex[:4]}"
        from workos.audit_logs import AuditLogSchemaTargetInput

        client.audit_logs.create_schema(action, targets=[AuditLogSchemaTargetInput(type="probe")])
        import datetime as dt

        from workos.audit_logs import AuditLogEvent, AuditLogEventActor, AuditLogEventContext, AuditLogEventTarget

        client.audit_logs.create_event(
            organization_id=org.id,
            event=AuditLogEvent(
                action=action,
                occurred_at=dt.datetime.now(dt.timezone.utc),
                actor=AuditLogEventActor(type="user", id="probe"),
                targets=[AuditLogEventTarget(type="probe", id="1")],
                context=AuditLogEventContext(location="127.0.0.1"),
            ),
        )
        return "schema registered and event accepted"
    finally:
        client.organizations.delete_organization(org.id)


@probe("feature flags list")
def test_flags(client):
    flags = list(client.feature_flags.list_feature_flags())
    return f"{len(flags)} flag(s)"


@probe("organization domain add + remove")
def test_org_domain(client):
    org = client.organizations.create_organization(name=f"d-{uuid.uuid4().hex[:6]}")
    try:
        d = client.organization_domains.create_organization_domain(organization_id=org.id, domain=f"{uuid.uuid4().hex[:6]}.example.org")
        return f"state={getattr(d, 'state', '?')}"
    finally:
        client.organizations.delete_organization(org.id)


@probe("admin portal link generation")
def test_portal(client):
    org = client.organizations.create_organization(name=f"p-{uuid.uuid4().hex[:6]}")
    try:
        l = client.admin_portal.generate_link(organization=org.id, intent="sso")
        return f"link returned={bool(getattr(l, 'link', None))}"
    finally:
        client.organizations.delete_organization(org.id)


@probe("organization groups")
def test_groups(client):
    org = client.organizations.create_organization(name=f"g-{uuid.uuid4().hex[:6]}")
    try:
        g = client.groups.create_organization_group(org.id, name="probe-group")
        return f"created group {getattr(g, 'id', '?')}"
    finally:
        client.organizations.delete_organization(org.id)


@probe("offline JWT verification with JWKS")
def test_jwks(client):
    import jwt as pyjwt

    u = _user(client)
    try:
        a = client.user_management.authenticate_with_password(email=u.email, password=PW)
        url = client.user_management.get_jwks_url(os.environ["WORKOS_CLIENT_ID"])
        key = pyjwt.PyJWKClient(url).get_signing_key_from_jwt(a.access_token).key
        claims = pyjwt.decode(a.access_token, key, algorithms=["RS256"], options={"verify_aud": False})
        return f"verified offline; sub matches={claims['sub'] == u.id}"
    finally:
        client.user_management.delete_user(u.id)


@probe("SSO connections + directories listing (paid features, read only)")
def test_sso_list(client):
    c = list(client.sso.list_connections())
    d = list(client.directory_sync.list_directories())
    return f"{len(c)} connection(s), {len(d)} directory(ies)"
