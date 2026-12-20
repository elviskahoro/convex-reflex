"""Integration test for convex_native against the scratch bench project (scripts/bench): CONVEX_URL=http://host:port"""
import asyncio, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from convex_native import ConvexError, NativeClient

bad = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        bad.append(msg)


async def main():
    c = await NativeClient.connect(os.environ["CONVEX_URL"])
    before = await c.query("bench:list", {"n": 100})
    check(isinstance(before, list), "query returns the value")
    updates = []

    async def watcher():
        async for v in c.watch("bench:list", {"n": 100}):
            updates.append(len(v))

    t = asyncio.create_task(watcher())
    await asyncio.sleep(0.5)
    a = await c.mutation("bench:add", {"text": "py"})
    check(isinstance(a, str) and len(a) > 8, "mutation returns the new id")
    b = await c.mutation("bench:add", {"text": "py2"})
    check(a != b, "second mutation is not deduplicated against the first")
    await asyncio.sleep(0.5)
    check(updates[-1] == len(before) + 2, f"live watch saw both writes {updates}")
    try:
        await c.mutation("bench:add", {"text": 5})
        check(False, "bad args rejected")
    except ConvexError as e:
        check("ArgumentValidation" in str(e) or "Validator" in str(e) or "text" in str(e), "bad args rejected")
    c2 = await NativeClient.connect(os.environ["CONVEX_URL"])
    check(len(await c2.query("bench:list", {"n": 100})) == len(before) + 2, "a second client sees the data")
    t.cancel(); c.close(); c2.close()
    sys.exit(1 if bad else 0)


asyncio.run(main())
