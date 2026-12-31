"""Model layer -> expand -> emit through the built Mojo bridge. Usage: python test_model_codegen.py <bridge dir>"""
import sys, os
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, os.path.dirname(__file__))
import convexcore
from test_model import Task, ShardedTask, toggle, close_all, open_count, purge, add_sharded, sharded_count, drift, reset_agg, apply_agg, all_open
from convex_orm.model import schema_ir, schema_ts

progs = {p.name: p.ir for p in (toggle, close_all, open_count, purge)}
x = convexcore.expand(progs, schema_ir(Task))
assert "agg_open_per_owner" in x["schema"]["tables"]
ts = convexcore.emit_module(x["programs"], x["schema"])
assert "v.id(\"tasks\")" in ts, "typed id validator missing"
assert "agg_open_per_owner" in ts
assert "agg_open_per_owner" in schema_ts(Task)
assert "internalMutation({" in ts and "internalQuery({" in ts and "export const toggle = internalMutation" in ts

# GH73-76 emit: fold (Map group+sum), when+append (drift), mod (shard choice), enumeration
progs2 = {p.name: p.ir for p in (add_sharded, sharded_count, drift, reset_agg, apply_agg, all_open)}
x2 = convexcore.expand(progs2, schema_ir(Task, ShardedTask))
assert x2["schema"]["tables"]["agg_open_sharded"]["indexes"]["by_key"] == ["key", "shard"]
ts2 = convexcore.emit_module(x2["programs"], x2["schema"])
assert "new Map" in ts2 and ".push(" in ts2, "fold/append emit missing"
assert "export const drift = internalQuery" in ts2, ts2[:500]
assert "%" in ts2, "shard mod emit missing"
assert '#"shard"' not in ts2
print("MODEL CODEGEN: PASS")
