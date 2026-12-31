# Differential harness: every scenario runs on (a) the Mojo evaluator and (b) generated TS on real Convex.
import os, sys, json
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../core")); sys.path.insert(1, os.path.join(HERE, "../../golden"))
import convexcore
from convex import ConvexClient
from programs import PROGRAMS, SCHEMA
from scenarios import SCENARIOS
from fuzz import build as _build_fuzz
_FP, FUZZ_SCENARIOS = _build_fuzz(seed=int(os.environ.get('FUZZ_SEED', 7)), n=int(os.environ.get('FUZZ_N', 60)))
PROGRAMS.update(_FP)
# Maintained aggregates: expand programs and schema (core/aggregates.mojo) before anything runs or is emitted.
_x = convexcore.expand(PROGRAMS, SCHEMA)
PROGRAMS, SCHEMA = _x["programs"], _x["schema"]
# Programs with no writes are emitted as Convex queries (effect analysis in core/emit.mojo); the harness mirrors that rule.
def _writes(stmts):
    return any(k in s for s in stmts for k in ("insert", "patch", "delete", "upsert", "get_or_insert")) or any(
        ("foreach" in s and _writes(s["foreach"]["body"])) or ("when" in s and _writes(s["when"]["body"])) for s in stmts)
READ_ONLY = {n for n, p in PROGRAMS.items() if not _writes(p["body"])}

c = ConvexClient(os.environ["CONVEX_URL"])
TABLES = list(SCHEMA["tables"])

def norm(x):
    if isinstance(x, dict) and "hasMore" in x and "last" in x:
        x = {**x, "last": "<cursor>"}   # _creationTime cursor: opaque, differs by construction (counter vs epoch ms)
    if isinstance(x, dict): return {k: norm(v) for k, v in sorted(x.items())}
    if isinstance(x, (list, tuple)): return [norm(v) for v in x]
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return "NaN" if x != x else float(x)   # NaN != NaN in Python; compare as a token
    return x

def canon_err(code):
    """Error category: require:<code> exactly; everything else compared by class (type / runtime), since Mojo and
    Convex word their native errors differently. Convex's own 'nonexistent document' and schema-validation ('Failed to insert or update') errors count as runtime
    errors. The evaluator does not validate field types, so a schema failure only matches if it errors anyway."""
    if code.startswith("require:"): return code
    if code.startswith("type"): return "type:"
    if code.startswith("runtime") or "nonexistent" in code or "Failed to insert or update" in code: return "runtime:"
    return code

def mojo_side(docs, calls):
    r = convexcore.run_case({"schema": SCHEMA, "docs": docs, "calls": [{"program": PROGRAMS[k["program"]], "args": k["args"]} for k in calls]})
    state = {t: [] for t in TABLES}
    for row in r["state"]: state[row["table"]].append(row["fields"])
    return [("error", canon_err(x["error"])) if "error" in x else ("ok", x["ok"]) for x in r["calls"]], state

def convex_side(docs, calls):
    c.mutation("diff:reset", {"tables": TABLES})
    for t in TABLES: pass
    refs = {}
    for d in docs:
        _id = c.mutation("diff:mk", {"table": d["table"], "doc": d["fields"]})
        if "ref" in d: refs[d["ref"]] = _id
    out = []
    for k in calls:
        args = {a: refs.get(v, v) if isinstance(v, str) else v for a, v in k["args"].items()}
        try:
            fn = "generated:" + k["program"]
            out.append(("ok", c.query(fn, args) if k["program"] in READ_ONLY else c.mutation(fn, args)))
        except Exception as e:
            m = str(e)
            code = next((w for w in m.replace("\n", " ").split() if w.startswith(("require:", "runtime:", "type:"))), m[:80])
            out.append(("error", canon_err(m.replace("\n", " ") if ("nonexistent" in m or "Failed to insert or update" in m) else code.rstrip(".,"))))
    dump = c.query("diff:dumpAll", {"tables": TABLES})
    return out, {t: [{k: v for k, v in r.items() if not k.startswith("_")} for r in dump[t]] for t in TABLES}

def agg_problems(state):
    """Invariant: every maintained counter equals a fresh recount of its table (both sides' final states)."""
    bad = []
    for t, tdef in SCHEMA["tables"].items():
        for name, a in tdef.get("aggregates", {}).items():
            want = {}
            for row in state[t]:
                g = row.get(a["group_by"])
                ok = True
                if "where" in a:   # only the shape used by golden: eq(row.f, literal)
                    w = a["where"]["args"]; ok = row.get(w[0]["field"]["name"]) == w[1]["lit"]
                contrib = row[a["field"]] if a["kind"] == "sum" else 1
                want[g] = want.get(g, 0) + (contrib if ok else 0)
            got = {}
            for r in state["agg_" + name]:
                got[r["key"]] = got.get(r["key"], 0) + r["n"]   # shards: several rows per key, sum them
            want = {k: v for k, v in want.items() if v != 0}; got = {k: v for k, v in got.items() if v != 0}   # a zero counter row is valid
            if want != got:
                bad.append(f"{t}.{name}: recount {want} != maintained {got}")
    return bad

def run_all(scenarios, label=""):
  bad = []
  for name, docs, calls in scenarios:
      m_res, m_state = mojo_side(docs, calls)
      x_res, x_state = convex_side(docs, calls)
      # scenarios named "corrupt" intentionally break counters; their verify_* calls assert the drift instead
      problems = [] if "corrupt" in name else agg_problems(m_state) + agg_problems(x_state)
      def collapse(st):   # shard placement is unobservable: compare agg sums, not shard rows
          out = {}
          for t2, rows in st.items():
              if rows and all("shard" in r for r in rows):
                  sums = {}
                  for r in rows: sums[r["key"]] = sums.get(r["key"], 0) + r["n"]
                  out[t2] = [{"key": k, "n": v} for k, v in sorted(sums.items())]
              else:
                  out[t2] = rows
          return out
      ok = norm(m_res) == norm(x_res) and norm(collapse(m_state)) == norm(collapse(x_state)) and not problems
      if problems: print("   AGGREGATE INVARIANT BROKEN:", problems)
      print(("MATCH    " if ok else "MISMATCH ") + name)
      if not ok:
          bad.append(name)
          print("   mojo  :", json.dumps(m_res, default=str), json.dumps(m_state, default=str))
          print("   convex:", json.dumps(x_res, default=str), json.dumps(x_state, default=str))
          print("   docs  :", json.dumps(docs, default=str)); print("   calls :", json.dumps(calls, default=str))
          if calls and calls[0]["program"] in PROGRAMS: print("   prog  :", json.dumps(PROGRAMS[calls[0]["program"]]["body"], separators=(",", ":")))
  print(f"\n{label}DIFFERENTIAL: {len(scenarios) - len(bad)}/{len(scenarios)} match (Mojo evaluator vs generated TS on real Convex)")
  return bad
if __name__ == "__main__":
  sys.exit(1 if run_all(SCENARIOS) else 0)
