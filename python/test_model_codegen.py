"""Model layer -> expand -> emit through the built Mojo bridge. Usage: python test_model_codegen.py <bridge dir>"""
import sys, os
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, os.path.dirname(__file__))
import convexcore
from test_model import Task, toggle, close_all, open_count, purge
from convex_orm.model import schema_ir, schema_ts

progs = {p.name: p.ir for p in (toggle, close_all, open_count, purge)}
x = convexcore.expand(progs, schema_ir(Task))
assert "agg_open_per_owner" in x["schema"]["tables"]
ts = convexcore.emit_module(x["programs"], x["schema"])
assert "v.id(\"tasks\")" in ts, "typed id validator missing"
assert "agg_open_per_owner" in ts
assert "agg_open_per_owner" in schema_ts(Task)
assert "internalMutation({" in ts and "internalQuery({" in ts and "export const toggle = internalMutation" in ts
print("MODEL CODEGEN: PASS")
