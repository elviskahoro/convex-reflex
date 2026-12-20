# Model layer end to end on real Convex: internal functions via Database(admin_key), aggregate reads, Require mapping.
import asyncio, glob, json, os, sys
sys.path.insert(0, "../../python"); sys.path.insert(0, ".")
from convex_orm.runtime import Database
from convex_orm.errors import Require
import model_live as M
url = os.environ["CONVEX_URL"]
key = json.load(open(glob.glob(".convex/local/default/config.json")[0]))["adminKey"]
bad = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: bad.append(m)

async def main():
    db = Database(url, admin_key=key)
    pub = Database(url)
    o = "p14"
    await db.mutate(M.m_add, owner=o, points=2.0); await db.mutate(M.m_add, owner=o, points=3.0)
    check(await db.query(M.m_open, owner=o) == 2, "aggregate read counts two open notes")
    await db.mutate(M.m_close, owner=o)
    check(await db.query(M.m_open, owner=o) == 0, "update via where().limit().update() keeps the counter exact")
    await db.mutate(M.m_add, owner=o, points=1.0)
    await db.mutate(M.m_purge, owner=o)
    check(await db.query(M.m_open, owner=o) == 0, "delete via where().limit().delete() keeps the counter exact")
    try: await db.mutate(M.m_guard, owner="boom"); check(False, "guard should fail")
    except M.Boom as e: check(e.code == "boom", "failed require raises the Require subclass")
    try: await pub.mutate(M.m_add, owner=o, points=1.0); check(False, "internal call without key must fail")
    except Exception as e: check("Could not find public function" in str(e), "internal function rejected without the admin key")
    try: await pub.mutate(M.m_public, owner=o); check(True, "public=True function callable without a key")
    except Exception as e: check(False, f"public function failed: {str(e)[:100]}")
    try: await db.mutate(M.m_add, owner=1, points=1.0); check(False, "bad arg type must fail")
    except Exception as e: check("ArgumentValidation" in str(e), "typed args validated")

asyncio.run(main())
print("MODEL LIVE: " + ("ALL PASS" if not bad else f"{len(bad)} FAIL"))
sys.exit(1 if bad else 0)
