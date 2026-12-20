"""Agent-credential probes against a real WorkOS staging environment. Prints FEATURE|name|status|detail; never fails the suite."""

from __future__ import annotations

import os
import uuid

import httpx
from workos.user_management import PasswordPlaintext
import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("WORKOS_API_KEY"), reason="WORKOS_API_KEY not set")


def record(name, status, detail=""):
    print(f"FEATURE|{name}|{status}|{str(detail)[:700].replace(chr(10), ' ')}")


def probe(name):
    def deco(fn):
        def test(client):
            try:
                record(name, "PASS", fn(client) or "")
            except Exception as e:  # noqa: BLE001
                record(name, "FAIL", f"{type(e).__name__}: {e}")

        test.__name__ = "test_" + name.replace(" ", "_").replace("/", "_")
        return test

    return deco


@pytest.fixture(scope="module")
def client():
    from web.auth import _client

    return _client()


SLUG = "docs:read"


def _perm(client):
    try:
        client.authorization.create_permission(slug=SLUG, name="Docs read")
        print("FEATURE|agent: create permission|PASS|created")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"FEATURE|agent: create permission|FAIL|{type(e).__name__}: {str(e)[:300]}")
        return False


def _unperm(client, made):
    if made:
        try:
            client.authorization.delete_permission(SLUG)
        except Exception:  # noqa: BLE001
            pass


def _org(client):
    return client.organizations.create_organization(name=f"ag-{uuid.uuid4().hex[:6]}")


@probe("agent: org API key with permissions, validate, revoke, re-validate")
def test_api_key_perms(client):
    made = _perm(client)
    org = _org(client)
    try:
        k = client.api_keys.create_organization_api_key(org.id, name="agent", permissions=["docs:read"])
        out = f"created perms={getattr(k, 'permissions', None)}"
        v = client.api_keys.create_validation(value=k.value)
        out += f"; valid={bool(v)} perms={getattr(getattr(v, 'api_key', v), 'permissions', None)}"
        client.api_keys.delete_api_key(k.id)
        try:
            v2 = client.api_keys.create_validation(value=k.value)
            out += f"; after-revoke validation returned api_key={getattr(v2, 'api_key', None) is not None}"
        except Exception as e:  # noqa: BLE001
            out += f"; after-revoke rejected: {type(e).__name__}"
        return out
    finally:
        client.organizations.delete_organization(org.id)
        _unperm(client, made)


@probe("agent: M2M application + client_credentials token + offline JWT verify")
def test_m2m(client):
    import jwt

    made = _perm(client)
    org = _org(client)
    app = None
    try:
        app = client.connect.create_m2m_application(name="agent-m2m", organization_id=org.id, scopes=["docs:read"])
        cid = app.client_id
        sec = client.connect.create_application_client_secret(app.id)
        secret = getattr(sec, "secret", None)
        out = f"app created; secret={'yes' if secret else 'no'}"
        r = httpx.post(
            "https://api.workos.com/user_management/authenticate",
            json={"grant_type": "client_credentials", "client_id": cid, "client_secret": secret},
            timeout=30,
        )
        out += f"; um/authenticate={r.status_code} {r.text[:120]}"
        if r.status_code >= 400:
            d = httpx.post("https://api.workos.com/user_management/authorize/device", data={"client_id": os.environ["WORKOS_CLIENT_ID"]}, timeout=30).json()
            from urllib.parse import urlparse

            host = urlparse(d["verification_uri"]).netloc
            out += f"; authkit host={host}"
            r = httpx.post(f"https://{host}/oauth2/token", data={"grant_type": "client_credentials", "client_id": cid, "client_secret": secret, "scope": "docs:read"}, timeout=30)
            out += f"; oauth2/token={r.status_code} {r.text[:100]}"
        if r.status_code < 400:
            tok = r.json().get("access_token")
            jwks = jwt.PyJWKClient(f"https://api.workos.com/sso/jwks/{os.environ['WORKOS_CLIENT_ID']}")
            claims = jwt.decode(tok, jwks.get_signing_key_from_jwt(tok).key, algorithms=["RS256"], options={"verify_aud": False})
            out += f"; offline-verified claims={sorted(claims)} scope={claims.get('scope')} org={claims.get('org_id')}"
        return out
    finally:
        if app:
            client.connect.delete_application(app.id)
        client.organizations.delete_organization(org.id)
        _unperm(client, made)


@probe("agent: agent blueprint create/get/delete + enum values")
def test_blueprint(client):
    import workos.agents as a

    enums = {n: [m.value for m in getattr(a, n)] for n in dir(a) if n.startswith("AgentBlueprints") and hasattr(getattr(a, n), "__members__")}
    b = client.agents.create_blueprint(name=f"probe-{uuid.uuid4().hex[:5]}", description="probe", permissions=["docs:read"])
    try:
        return f"created id={b.id} fields={sorted(k for k in vars(b) if not k.startswith('_'))[:12]} enums={enums}"
    finally:
        client.agents.delete_blueprint(b.id)


@probe("agent: user-delegated token (client_api.create_token) signature")
def test_client_api(client):
    import inspect

    return str(inspect.signature(client.client_api.create_token))[:300]


@probe("agent: device-code flow available (authenticate_with_device_code)")
def test_device(client):
    r = httpx.post("https://api.workos.com/user_management/authorize/device", data={"client_id": os.environ["WORKOS_CLIENT_ID"]}, timeout=30)
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    return f"status={r.status_code} keys={sorted(j)}"


@probe("agent: OAuth resource / MCP discovery metadata")
def test_mcp_meta(client):
    out = []
    for h in ("https://api.workos.com",):
        for p in ("/.well-known/oauth-authorization-server", "/.well-known/openid-configuration"):
            r = httpx.get(f"{h}{p}/{os.environ['WORKOS_CLIENT_ID']}", timeout=20)
            out.append(f"{p.split('/')[-1]}={r.status_code}")
    try:
        out.append(f"resources={len(list(client.user_management.list_authkit_oauth_resources()))}")
    except Exception as e:  # noqa: BLE001
        out.append(f"resources err {type(e).__name__}")
    return "; ".join(out)


def _authkit_host():
    from urllib.parse import urlparse

    d = httpx.post("https://api.workos.com/user_management/authorize/device", data={"client_id": os.environ["WORKOS_CLIENT_ID"]}, timeout=30).json()
    return urlparse(d["verification_uri"]).netloc


@probe("agent2: OAuth/MCP discovery on the AuthKit domain")
def test_authkit_discovery(client):
    h = _authkit_host()
    out = [h]
    for p in ("/.well-known/oauth-authorization-server", "/.well-known/openid-configuration", "/.well-known/oauth-protected-resource"):
        r = httpx.get(f"https://{h}{p}", timeout=20)
        j = r.json() if r.status_code == 200 else {}
        out.append(f"{p.split('/')[-1]}={r.status_code} dcr={'registration_endpoint' in j} cimd={j.get('client_id_metadata_document_supported')} pkce={j.get('code_challenge_methods_supported')} grants={j.get('grant_types_supported')}")
    return "; ".join(out)


@probe("agent2: org API key create (no permissions), validate, delete, re-validate")
def test_key_lifecycle(client):
    org = _org(client)
    try:
        k = client.api_keys.create_organization_api_key(org.id, name="agent")
        v = client.api_keys.create_validation(value=k.value)
        out = f"validate ok, api_key={getattr(v, 'api_key', None) is not None}"
        client.api_keys.delete_api_key(k.id)
        for wait in (0, 5):
            import time

            time.sleep(wait)
            try:
                v2 = client.api_keys.create_validation(value=k.value)
                out += f"; +{wait}s after-delete api_key={getattr(v2, 'api_key', None) is not None}"
            except Exception as e:  # noqa: BLE001
                out += f"; +{wait}s after-delete rejected {type(e).__name__}"
        return out
    finally:
        client.organizations.delete_organization(org.id)


@probe("agent2: client_api.create_token for a user in an org")
def test_client_api_token(client):

    u = client.user_management.create_user(email=f"ag-{uuid.uuid4().hex[:8]}@bristol-live-test.dev", email_verified=True)
    org = _org(client)
    try:
        client.user_management.create_organization_membership(user_id=u.id, organization_id=org.id) if hasattr(client.user_management, "create_organization_membership") else client.organization_membership.create_organization_membership(user_id=u.id, organization_id=org.id)
        t = client.client_api.create_token(organization_id=org.id, user_id=u.id)
        return f"token_prefix={str(getattr(t, 'token', ''))[:6]}"
    finally:
        client.user_management.delete_user(u.id)
        client.organizations.delete_organization(org.id)


@probe("agent2: M2M token claims after scope change + wrong secret rejected")
def test_m2m_negative(client):
    made = _perm(client)
    org = _org(client)
    app = None
    try:
        app = client.connect.create_m2m_application(name="agent-neg", organization_id=org.id, scopes=[SLUG])
        sec = client.connect.create_application_client_secret(app.id)
        h = _authkit_host()
        bad = httpx.post(f"https://{h}/oauth2/token", data={"grant_type": "client_credentials", "client_id": app.client_id, "client_secret": "wrong"}, timeout=30)
        over = httpx.post(f"https://{h}/oauth2/token", data={"grant_type": "client_credentials", "client_id": app.client_id, "client_secret": sec.secret, "scope": "admin:all"}, timeout=30)
        ok = httpx.post(f"https://{h}/oauth2/token", data={"grant_type": "client_credentials", "client_id": app.client_id, "client_secret": sec.secret}, timeout=30)
        return f"wrong-secret={bad.status_code}; over-scope={over.status_code} {over.text[:80]}; default-scope={ok.status_code} expires_in={ok.json().get('expires_in') if ok.status_code == 200 else ''}"
    finally:
        if app:
            client.connect.delete_application(app.id)
        client.organizations.delete_organization(org.id)
        _unperm(client, made)


@probe("agent3: RFC 8693 token exchange (agent acts for a user) + client_api token shape")
def test_token_exchange(client):
    import jwt
    pw = "Zq9!x-" + uuid.uuid4().hex
    u = client.user_management.create_user(email=f"ag-{uuid.uuid4().hex[:8]}@bristol-live-test.dev", password=PasswordPlaintext(password=pw), email_verified=True)
    org = _org(client)
    app = None
    out = ""
    try:
        client.organization_membership.create_organization_membership(user_id=u.id, organization_id=org.id)
        try:
            t = client.client_api.create_token(organization_id=org.id, user_id=u.id)
            out += f"client_api ok type={type(t).__name__} dump={str(t.model_dump() if hasattr(t, 'model_dump') else t)[:160]}"
        except Exception as e:  # noqa: BLE001
            out += f"client_api err {type(e).__name__}: {str(e)[:120]}"
        app = client.connect.create_m2m_application(name="agent-xchg", organization_id=org.id, scopes=[])
        sec = client.connect.create_application_client_secret(app.id)
        h = _authkit_host()
        auth = client.user_management.authenticate_with_password(email=u.email, password=pw, client_id=os.environ["WORKOS_CLIENT_ID"]) if False else None
        r = httpx.post(
            "https://api.workos.com/user_management/authenticate",
            json={"grant_type": "password", "client_id": os.environ["WORKOS_CLIENT_ID"], "client_secret": os.environ["WORKOS_API_KEY"], "email": u.email, "password": pw},
            timeout=30,
        )
        out += f"; password-login={r.status_code}"
        if r.status_code == 200:
            at = r.json()["access_token"]
            for label, data in (
                ("user-token+client-auth", {"grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "subject_token": at, "subject_token_type": "urn:ietf:params:oauth:token-type:access_token", "client_id": app.client_id, "client_secret": sec.secret}),
                ("user-token+userclient", {"grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "subject_token": at, "subject_token_type": "urn:ietf:params:oauth:token-type:access_token", "client_id": os.environ["WORKOS_CLIENT_ID"]}),
            ):
                x = httpx.post(f"https://{h}/oauth2/token", data=data, timeout=30)
                out += f"; xchg[{label}]={x.status_code} {x.text[:110]}"
                if x.status_code == 200 and "access_token" in x.json():
                    c = jwt.decode(x.json()["access_token"], options={"verify_signature": False})
                    out += f" claims={sorted(c)} act={c.get('act')}"
        return out
    finally:
        if app:
            client.connect.delete_application(app.id)
        client.user_management.delete_user(u.id)
        client.organizations.delete_organization(org.id)


@probe("agent4: client_api token claims + offline verify; org key permission variants")
def test_claims_and_perms(client):
    import jwt

    u = client.user_management.create_user(email=f"ag-{uuid.uuid4().hex[:8]}@bristol-live-test.dev", email_verified=True)
    org = _org(client)
    out = ""
    try:
        client.organization_membership.create_organization_membership(user_id=u.id, organization_id=org.id)
        t = client.client_api.create_token(organization_id=org.id, user_id=u.id).token
        un = jwt.decode(t, options={"verify_signature": False})
        out += f"claims={ {k: (v if k in ('aud','iss','scope','org_id','role','sub') else '..') for k, v in un.items()} } ttl={un.get('exp', 0) - un.get('iat', 0)}s"
        try:
            jwks = jwt.PyJWKClient(f"https://api.workos.com/sso/jwks/{os.environ['WORKOS_CLIENT_ID']}")
            jwt.decode(t, jwks.get_signing_key_from_jwt(t).key, algorithms=["RS256"], options={"verify_aud": False})
            out += "; verified offline with client JWKS"
        except Exception as e:  # noqa: BLE001
            out += f"; offline verify failed {type(e).__name__}: {str(e)[:80]}"
        for rts in (None, "organization_api_key", "api_key"):
            slug = f"p{uuid.uuid4().hex[:5]}:read"
            try:
                kw = {"resource_type_slug": rts} if rts else {}
                client.authorization.create_permission(slug=slug, name="p", **kw)
                try:
                    k = client.api_keys.create_organization_api_key(org.id, name="p", permissions=[slug])
                    out += f"; perm[{rts}] key OK"
                    client.api_keys.delete_api_key(k.id)
                except Exception as e:  # noqa: BLE001
                    out += f"; perm[{rts}] key rejected {str(e)[:70]}"
                client.authorization.delete_permission(slug)
            except Exception as e:  # noqa: BLE001
                out += f"; perm[{rts}] create failed {str(e)[:70]}"
        return out
    finally:
        client.user_management.delete_user(u.id)
        client.organizations.delete_organization(org.id)


@probe("agent5: audit an agent action (actor type agent, on-behalf-of metadata), export it")
def test_audit_agent(client):
    import datetime as dt
    import time

    from workos.audit_logs import AuditLogEvent, AuditLogEventActor, AuditLogEventContext, AuditLogEventTarget, AuditLogSchemaTargetInput

    org = _org(client)
    try:
        action = f"agent.acted{uuid.uuid4().hex[:4]}"
        client.audit_logs.create_schema(action, targets=[AuditLogSchemaTargetInput(type="doc")])
        t0 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
        client.audit_logs.create_event(
            organization_id=org.id,
            event=AuditLogEvent(
                action=action,
                occurred_at=dt.datetime.now(dt.timezone.utc),
                actor=AuditLogEventActor(type="agent", id="m2m_client_probe", name="probe agent", metadata={"on_behalf_of": "user_x", "scope": "docs:read", "run_id": "r1"}),
                targets=[AuditLogEventTarget(type="doc", id="d1")],
                context=AuditLogEventContext(location="10.0.0.1", user_agent="agent/1.0"),
            ),
        )
        ex = None
        waited = 0
        for _ in range(10):
            try:
                ex = client.audit_logs.create_export(organization_id=org.id, range_start=t0, range_end=dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=1), actions=[action])
                break
            except Exception:  # noqa: BLE001
                time.sleep(6)
                waited += 6
        if ex is None:
            return f"event accepted; export still found no events after {waited}s"
        out = f"event accepted; export available after ~{waited}s, state={ex.state}"
        for _ in range(8):
            time.sleep(3)
            ex = client.audit_logs.get_export(ex.id)
            if str(ex.state).endswith("ready") or getattr(ex, "url", None):
                break
        out += f" -> {ex.state} url={'yes' if getattr(ex, 'url', None) else 'no'}"
        if getattr(ex, "url", None):
            csv = httpx.get(ex.url, timeout=30).text
            out += f"; csv has actor type agent={'agent' in csv} on_behalf_of={'on_behalf_of' in csv}"
        return out
    finally:
        client.organizations.delete_organization(org.id)


@probe("agent6: events API polling (no public endpoint) + webhook endpoint CRUD + signature verify")
def test_events_webhooks(client):
    import hashlib
    import hmac
    import json
    import time

    u = client.user_management.create_user(email=f"ag-{uuid.uuid4().hex[:8]}@bristol-live-test.dev", email_verified=True)
    out = ""
    try:
        seen = None
        t0 = time.time()
        for _ in range(10):
            evs = list(client.events.list_events(events=["user.created"], limit=20))
            if any(getattr(getattr(e, "data", None), "id", None) == u.id for e in evs):
                seen = round(time.time() - t0, 1)
                break
            time.sleep(3)
        out += f"events poll user.created seen after {seen}s" if seen is not None else "events poll: user.created not seen in 30s"
        ep = client.webhooks.create_webhook_endpoint(endpoint_url=f"https://example.org/hook/{uuid.uuid4().hex[:6]}", events=["user.created"])
        out += f"; endpoint created secret={'yes' if getattr(ep, 'secret', None) else 'no'}"
        body = json.dumps({"id": "event_x", "event": "user.created", "data": {"id": "u"}, "created_at": "2026-01-01T00:00:00Z"})
        ts = str(int(time.time() * 1000))
        sig = hmac.new(ep.secret.encode(), f"{ts}.{body}".encode(), hashlib.sha256).hexdigest()
        try:
            client.webhooks.verify_event(event_body=body.encode(), event_signature=f"t={ts}, v1={sig}", secret=ep.secret)
            out += "; signature verified"
        except Exception as e:  # noqa: BLE001
            out += f"; verify err {type(e).__name__}: {str(e)[:80]}"
        client.webhooks.delete_webhook_endpoint(ep.id)
        return out
    finally:
        client.user_management.delete_user(u.id)


@probe("agent7: rate limit under a 120-call read burst")
def test_rate_limit(client):
    import time

    codes, hdrs, t0 = {}, set(), time.time()
    for _ in range(120):
        r = httpx.get("https://api.workos.com/organizations?limit=1", headers={"Authorization": f"Bearer {os.environ['WORKOS_API_KEY']}"}, timeout=30)
        codes[r.status_code] = codes.get(r.status_code, 0) + 1
        hdrs |= {h for h in r.headers if "rate" in h.lower() or "retry" in h.lower()}
        if r.status_code == 429:
            hdrs.add(f"retry-after={r.headers.get('retry-after')}")
            break
    return f"codes={codes} in {time.time() - t0:.1f}s headers={sorted(hdrs)}"


@probe("agent7: events API poll, longer window, by organization")
def test_events_poll2(client):
    import time

    org = _org(client)
    try:
        seen = None
        t0 = time.time()
        for _ in range(20):
            evs = list(client.events.list_events(events=["organization.created"], limit=50))
            if any(getattr(getattr(e, "data", None), "id", None) == org.id for e in evs):
                seen = round(time.time() - t0, 1)
                break
            time.sleep(6)
        return f"organization.created seen after {seen}s" if seen is not None else "organization.created not seen in 120s"
    finally:
        client.organizations.delete_organization(org.id)
