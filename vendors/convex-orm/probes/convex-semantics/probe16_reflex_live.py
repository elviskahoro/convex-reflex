# GH77 Reflex-adapter test: real rx.State (via StateManagerMemory + BaseStateToken) driving
# convex_orm.live.reflex_live over a real Convex websocket (CONVEX_URL from a local backend
# started as in run_diff.sh, or any Convex deployment). Needs reflex installed, e.g.:
#   uv run --no-project --with reflex --with convex --with pydantic python3 probe16_reflex_live.py
import asyncio, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../python")); sys.path.insert(1, os.path.join(HERE, "../../golden"))
import reflex as rx
from convex_orm import Program
from convex_orm.runtime import Database
from convex_orm.live import reflex_live, UNSET
from programs import PROGRAMS

mine = Program("my_tasks", PROGRAMS["my_tasks"])
add = Program("add_task_for", PROGRAMS["add_task_for"])
db = Database(os.environ["CONVEX_URL"])
tasks_live = reflex_live(db, mine, owner=lambda s: s.owner)

class S(rx.State):
    owner: str = "me"
    rows: list[dict] = []

def texts(v):
    return [x["text"] for x in v["rows"]] if isinstance(v, dict) else None

async def main():
    await asyncio.to_thread(db._rpc.mutation, "diff:reset", {})
    await db.mutate(add, owner="me", text="one")
    await db.mutate(add, owner="you", text="yours")
    app = rx.App()
    print("reflex app created with state:", S.__name__)
    from reflex.istate.manager.memory import StateManagerMemory
    from reflex_base.state.token import BaseStateToken as StateToken
    mgr = StateManagerMemory()
    root = await mgr.get_state(StateToken(ident="test-token", cls=S))
    st = await root.get_state(S)
    print("state created via manager:", type(st).__name__, "owner=", st.owner)
    v = await tasks_live.sync(st)
    q = tasks_live._query_for(st)
    for _ in range(200):
        if texts(q.value) == ["one"]: break
        await asyncio.sleep(0.05)
    print("PASS initial sync over websocket:", texts(q.value), "channels:", len(db._channels), "subs:", db.subscribe_calls)
    assert texts(q.value) == ["one"] and db.subscribe_calls == 1
    st.owner = "you"
    await tasks_live.sync(st)
    print("after arg change value is UNSET:", q.value is UNSET)
    assert q.value is UNSET
    for _ in range(200):
        if texts(q.value) == ["yours"]: break
        await asyncio.sleep(0.05)
    print("PASS resubscribed on arg change:", texts(q.value), "channels:", len(db._channels), "subs:", db.subscribe_calls)
    assert texts(q.value) == ["yours"] and len(db._channels) == 1 and db.subscribe_calls == 2
    await db.mutate(add, owner="me", text="stale")
    await asyncio.sleep(0.5)
    print("PASS no stale pushes:", texts(q.value) == ["yours"])
    assert texts(q.value) == ["yours"]
    await tasks_live.aclose(st)
    print("PASS cleanup on session end, channels:", len(db._channels))
    assert len(db._channels) == 0
    print("REFLEX LIVE (GH77): ALL PASS")

asyncio.run(main())
