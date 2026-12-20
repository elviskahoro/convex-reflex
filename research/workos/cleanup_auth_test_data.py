"""Delete leftover probe data from the Clerk dev and WorkOS staging test instances.

Only touches objects whose names/emails match what the probes create. Prints CLEANUP|... lines.
Env: CLERK_SECRET_KEY, WORKOS_API_KEY, WORKOS_CLIENT_ID.
"""

import os
import re
import sys

import httpx

DOM = "bristol-live-test.dev"
ORG_RE = re.compile(r"^(ag|k|d|p|al|o|org|probe|bv|t)-[0-9a-f]{4,8}$|^probe", re.I)


def say(msg):
    print(f"CLEANUP|{msg}", flush=True)


def clerk():
    sk = os.environ.get("CLERK_SECRET_KEY")
    if not sk:
        return say("clerk skipped: no key")
    h = {"Authorization": f"Bearer {sk}"}
    c = httpx.Client(base_url="https://api.clerk.com/v1", headers=h, timeout=30)

    def delete(path):
        r = c.delete(path)
        return r.status_code

    n = 0
    for off in range(0, 2000, 100):
        us = c.get("/users", params={"limit": 100, "offset": off}).json()
        if not isinstance(us, list) or not us:
            break
        for u in us:
            mails = [e["email_address"] for e in u.get("email_addresses", [])]
            if any(m.endswith("@" + DOM) for m in mails):
                n += delete(f"/users/{u['id']}") in (200, 204)
    say(f"clerk users deleted={n}")
    n = 0
    for o in c.get("/organizations", params={"limit": 100}).json().get("data", []):
        if ORG_RE.match(o["name"]):
            n += delete(f"/organizations/{o['id']}") in (200, 204)
    say(f"clerk orgs deleted={n}")
    n = 0
    for t in c.get("/jwt_templates").json() if c.get("/jwt_templates").status_code == 200 else []:
        if t["name"].startswith("agent") or t["name"].startswith("probe"):
            n += delete(f"/jwt_templates/{t['id']}") in (200, 204)
    say(f"clerk jwt templates deleted={n}")
    n = 0
    r = c.get("/oauth_applications", params={"limit": 100})
    for a in (r.json().get("data", []) if r.status_code == 200 else []):
        if a["name"].startswith(("agent", "probe")):
            n += delete(f"/oauth_applications/{a['id']}") in (200, 204)
    say(f"clerk oauth apps deleted={n}")
    say(f"clerk svix app delete={delete('/webhooks/svix')}")
    for kind, key in (("allowlist_identifiers", "identifier"), ("blocklist_identifiers", "identifier")):
        r = c.get(f"/{kind}")
        items = r.json() if r.status_code == 200 else []
        items = items.get("data", items) if isinstance(items, dict) else items
        n = sum(delete(f"/{kind}/{i['id']}") in (200, 204) for i in items if DOM in str(i.get(key, "")))
        say(f"clerk {kind} deleted={n}")
    say(f"clerk waitlist/other: left alone; remaining users={len(c.get('/users', params={'limit': 100}).json())}")


def workos():
    if not os.environ.get("WORKOS_API_KEY"):
        return say("workos skipped: no key")
    from workos import WorkOSClient

    w = WorkOSClient(api_key=os.environ["WORKOS_API_KEY"], client_id=os.environ["WORKOS_CLIENT_ID"])

    def sweep(label, items, match, remove):
        n = 0
        for i in items:
            if match(i):
                try:
                    remove(i)
                    n += 1
                except Exception as e:  # noqa: BLE001
                    say(f"workos {label} delete failed {getattr(i, 'id', '?')}: {type(e).__name__} {str(e)[:80]}")
        say(f"workos {label} deleted={n}")

    sweep("users", list(w.user_management.list_users(limit=100)), lambda u: (u.email or "").endswith("@" + DOM), lambda u: w.user_management.delete_user(u.id))
    sweep("orgs", list(w.organizations.list_organizations(limit=100)), lambda o: bool(ORG_RE.match(o.name)), lambda o: w.organizations.delete_organization(o.id))
    sweep("m2m apps", list(w.connect.list_applications(limit=100)), lambda a: a.name.startswith(("agent", "probe")), lambda a: w.connect.delete_application(a.id))
    sweep("webhook endpoints", list(w.webhooks.list_webhook_endpoints()), lambda e: "example.org" in e.endpoint_url, lambda e: w.webhooks.delete_webhook_endpoint(e.id))
    sweep("permissions", list(w.authorization.list_permissions(limit=100)), lambda p: p.slug == "docs:read" or bool(re.match(r"^(p[0-9a-f]{5}|p:r[0-9a-f]{6}):", p.slug)) or bool(re.match(r"^p:r", p.slug)), lambda p: w.authorization.delete_permission(p.slug))
    roles = w.authorization.list_environment_roles()
    roles = getattr(roles, "data", roles)
    sweep("env roles", list(roles), lambda r: bool(re.match(r"^r[0-9a-f]{6}$", r.slug)), lambda r: w.authorization.delete_environment_role(r.slug) if hasattr(w.authorization, "delete_environment_role") else None)


if __name__ == "__main__":
    for fn in (clerk, workos):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            say(f"{fn.__name__} aborted: {type(e).__name__} {str(e)[:200]}")
    sys.exit(0)
