"""Against a self-hosted backend with the app's real (auth-gated) functions deployed. Env: CONVEX_URL, ADMIN_KEY."""
import asyncio, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from convex_native import ConvexError, NativeClient

bad = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        bad.append(msg)


USER = {"subject": "user_e2e", "issuer": "https://e2e.example", "tokenIdentifier": "https://e2e.example|user_e2e"}


async def main():
    url, key = os.environ["CONVEX_URL"], os.environ["ADMIN_KEY"]
    anon = await NativeClient.connect(url)
    check((await anon.query("generated:list_tasks"))["rows"] == [], "anonymous read works on the self-hosted backend")
    try:
        await anon.mutation("generated:add_task", {"text": "nope"})
        check(False, "anonymous add rejected")
    except ConvexError as e:
        check("unauthenticated" in str(e), "anonymous add rejected (unauthenticated)")
    me = await NativeClient.connect(url, admin_key=key, act_as=USER)
    seen = []

    async def watcher():
        async for v in anon.watch("generated:list_tasks"):
            seen.append([(r["text"], r["is_completed"]) for r in v["rows"]])

    t = asyncio.create_task(watcher())
    await asyncio.sleep(0.5)
    first = await me.mutation("generated:add_task", {"text": "first"})
    await me.mutation("generated:add_task", {"text": "second"})
    check(isinstance(first, str) and len(first) > 8, "signed-in add returns the new id")
    check(await me.mutation("generated:toggle_task", {"id": first}) is True, "toggle returns the new value")
    await asyncio.sleep(0.5)
    check(seen[-1] == [("second", False), ("first", True)], f"live watcher saw writes in order {seen[-1]}")
    check((await anon.query("generated:open_count")) == 1 and (await anon.query("generated:done_count")) == 1, "maintained counts match")
    try:
        await me.mutation("generated:add_task", {"text": ""})
        check(False, "empty text rejected")
    except ConvexError as e:
        check("empty_text" in str(e), "empty text rejected server-side")
    check((await me.mutation("generated:clear_completed")) is False, "clear_completed done in one pass")
    await asyncio.sleep(0.3)
    rows = (await anon.query("generated:list_tasks"))["rows"]
    check([r["text"] for r in rows] == ["second"], "clear_completed removed only completed")
    await me.mutation("generated:remove_task", {"id": rows[0]["_id"]})
    await asyncio.sleep(0.3)
    check(seen[-1] == [], "remove deletes the last task")
    t.cancel(); anon.close(); me.close()
    sys.exit(1 if bad else 0)


asyncio.run(main())
