# Probe: internal functions + admin key from the Python client.
import glob, json, os
from convex import ConvexClient
url = os.environ["CONVEX_URL"]
c = ConvexClient(url)
def attempt(label, f):
    try: print(f"{label}: ok {f()!r}")
    except Exception as e: print(f"{label}: REJECTED {str(e).replace(chr(10), ' ')[:140]}")
attempt("internal query, no key", lambda: c.query("diff:secretPing", {}))
attempt("internal mutation, no key", lambda: c.mutation("diff:secretBump", {}))
key = None
for p in glob.glob(".convex/local/default/config.json"):
    key = json.load(open(p)).get("adminKey"); break
print("admin key found:", bool(key))
if key:
    a = ConvexClient(url); a.set_admin_auth(key)
    attempt("internal query, admin key", lambda: a.query("diff:secretPing", {}))
    attempt("internal mutation, admin key", lambda: a.mutation("diff:secretBump", {}))
    attempt("public query still fine with admin key", lambda: a.query("diff:countItems", {}))
    sub = a.subscribe("diff:secretPing", {})
    attempt("internal query subscription, admin key", lambda: next(iter(sub)))
