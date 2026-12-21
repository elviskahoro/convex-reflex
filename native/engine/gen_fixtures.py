"""Generate differential fixtures for the Rust IR engine from the Mojo evaluator (which matches real Convex).

Each case: {"name", "spec": {schema, docs, calls: [{program, args}]}, "expected": {calls: [...], state: [...]}}.
Programs are aggregate-expanded plain IR. Non-finite floats are encoded as {"$f": "NaN"|"Infinity"|"-Infinity"}.
Usage: python native/engine/gen_fixtures.py <core dir with convexcore.so> <out.json>
"""
import json, math, os, sys

core = os.path.abspath(sys.argv[1])
sys.path.insert(0, core)
sys.path.insert(1, os.path.join(core, "..", "golden"))
import convexcore
from fuzz import build as build_fuzz
from programs import PROGRAMS, SCHEMA
from scenarios import SCENARIOS

SEEDS = [(7, 120), (11, 120), (23, 120)]


def enc(x):
    if isinstance(x, float) and not math.isfinite(x):
        return {"$f": "NaN" if x != x else ("Infinity" if x > 0 else "-Infinity")}
    if isinstance(x, dict):
        return {k: enc(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [enc(v) for v in x]
    return x


programs = dict(PROGRAMS)
scen = list(SCENARIOS)
for seed, n in SEEDS:
    fp, fs = build_fuzz(seed=seed, n=n)
    # fuzz program names are seed-scoped by the generator; keep first definition on collision
    for k, v in fp.items():
        programs.setdefault(k, v)
    scen += fs
x = convexcore.expand(programs, SCHEMA)
programs, schema = x["programs"], x["schema"]

cases = []
for i, s in enumerate(scen):
    name, docs, calls = s[0], s[1], s[2]
    spec = {"schema": schema, "docs": docs, "calls": [{"program": programs[c["program"]], "args": c["args"]} for c in calls]}
    exp = convexcore.run_case(spec)
    cases.append({"name": f"{i}: {name}", "spec": enc(spec), "expected": enc({"calls": list(exp["calls"]), "state": list(exp["state"])})})
json.dump(cases, open(sys.argv[2], "w"))
print(len(cases), "cases,", sum(len(c["spec"]["calls"]) for c in cases), "calls")
