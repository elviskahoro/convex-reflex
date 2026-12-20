"""Probe (not API): does a pydantic-BaseModel `Table` base work as typed Reflex state? Run inside projects/convex-reflex: PYTHONPATH=. uv run python <this file> (needs node for the final app._compile)."""
import json
from typing import Any, Optional
import pydantic, reflex as rx
from pydantic import BaseModel, ConfigDict, Field
import importlib.metadata as md; print("reflex", md.version("reflex"), "pydantic", pydantic.VERSION)

class Index:
    def __init__(self, *f): self.fields = f

class Table(BaseModel):
    model_config = ConfigDict(ignored_types=(Index,), populate_by_name=True)
    id: str = Field(alias="_id")                       # Convex system fields exposed without the underscore
    creation_time: float = Field(alias="_creationTime")

class Task(Table):
    text: str
    owner: Optional[str] = None
    done: Optional[bool] = None
    by_owner = Index("owner")

docs = [{"_id": "j1", "_creationTime": 1.5, "text": "a"},                       # owner/done absent
        {"_id": "j2", "_creationTime": 2.5, "text": "b", "owner": None, "done": True}]  # owner null
rows = [Task.model_validate(d) for d in docs]
assert rows[0].id == "j1" and rows[0].creation_time == 1.5
assert "owner" not in rows[0].model_fields_set and "owner" in rows[1].model_fields_set
back = rows[1].model_dump(by_alias=True, exclude_unset=True)
assert back == {"_id": "j2", "_creationTime": 2.5, "text": "b", "owner": None, "done": True}, back
print("PASS alias round trip, absent vs null kept:", rows[0].model_dump(by_alias=True, exclude_unset=True))
assert Task.by_owner.fields == ("owner",) and "by_owner" not in Task.model_fields
print("PASS Index class attribute kept, not a field")

class S(rx.State):
    tasks: list[Task] = []
    @rx.event
    def load(self):
        self.tasks = [Task.model_validate(d) for d in docs]

def row(t: Task):
    return rx.hstack(rx.text(t.text), rx.text(t.id), rx.cond(t.done, rx.text("done"), rx.text("todo")), key=t.id)

comp = rx.vstack(rx.foreach(S.tasks, row))
rendered = str(comp.render())
assert "text" in rendered and "id" in rendered
print("PASS rx.foreach over list[Table subclass] builds and renders, attribute vars resolve")

s = S(_reflex_internal_init=True)
S.load.fn(s)
d = s.dict()
print("state.dict() top-level keys:", list(d)[:4])
def find(x, key="tasks_rx_state_"):
    if isinstance(x, dict):
        for k, v in x.items():
            if k == key: return v
            r = find(v, key)
            if r is not None: return r
print("RAW", json.dumps(d, default=str)[:600])
tasks = find(d)
print("state.dict() tasks:", json.dumps(tasks, default=str)[:400])
assert len(tasks) == 2, tasks
from reflex.utils import format as rfmt
js = rfmt.json_dumps(d)
print("PASS state serializes for the frontend; json:", js[:300])
from reflex.utils.serializers import serialize
print("serialize(row):", serialize(rows[1]))

app = rx.App()
def page(): return rx.container(rx.foreach(S.tasks, row))
app.add_page(page, route="/t")
print("PASS app.add_page with the foreach page")
from reflex.compiler import compiler
from reflex.components.component import Component
out = app._compile() if hasattr(app, "_compile") else None
print("app._compile ->", type(out).__name__)
print("SCRATCH DONE")
