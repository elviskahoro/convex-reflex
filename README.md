# convex-orm (working name)

Convex's affordances for a Reflex app, with no JS written by the user: reactive queries, serializable
mutations, a typed schema. Python tracer -> IR -> {Mojo evaluator, generated TS} on a stock Convex backend.

Status: research prototype. **Public API is not decided: see `API.md`.** Nothing is published; read `LEARNINGS.md` first, then `DESIGN.md` and `IR.md`.

| Piece | Where | Verified by |
|---|---|---|
| Convex semantics (value order, absent/null, floats, strings, objects, limits) | `PROBE-RESULTS.md`, `probes/convex-semantics/probe*.py` | live local Convex backend |
| Value model, ordering, key codec (Mojo) | `core/value.mojo` | `core/test_value.mojo` + golden orders |
| Indexed in-memory store + range scans + undo log (Mojo) | `core/store.mojo` | `core/test_store.mojo` |
| IR evaluator (Mojo) | `core/eval.mojo` | `core/test_eval.mojo`, differential run |
| Python-importable bridge + TS emitter (Mojo) | `core/bridge.mojo`, `core/emit.mojo` | differential run, `golden/run_golden.py` |
| Static read/write bound analysis (Mojo) | `core/bounds.mojo` | `golden/run_golden.py` (hand-computed bounds) |
| Codegen: `schema.ts`, `generated.ts`, `_rt.ts` | `python/convex_orm/codegen.py` | `convex-reflex/scripts/codegen.sh --check`, differential run |
| Python tracer, schema classes, `schema_ts`, argument types | `python/convex_orm/__init__.py` | `python/test_tracer.py` (traced == verified IR) |
| Runtime: mutate / query / shared deduplicated `watch` | `python/convex_orm/runtime.py` | `probes/convex-semantics/probe7.py` |
| Golden programs and scenarios | `golden/` | 16/16 differential matches |
| Random programs (fuzz: arithmetic, deletes, strings, schema violations, upsert, nested loops) | `golden/fuzz.py`, `probes/convex-semantics/probe9.py` | 1,100/1,100 matches over 11 seeds x 100 programs |
| Schema field-type validation on every write | `core/store.mojo` (`validate`) | fuzz (wrong-type and undeclared-field writes) |
| CI | `../../.rwx/convex-orm.yml` | `rwx run .rwx/convex-orm.yml --wait` |

## Run it (RWX sandbox; needs `RWX_ACCESS_TOKEN` for the isabelmay workspace)
```bash
RWX_ACCESS_TOKEN="$(printenv RWX_ACCESS_TOKEN_SANHEDRINTECH)" rwx sandbox exec -- bash projects/convex-orm/core/run.sh                       # Mojo unit tests
RWX_ACCESS_TOKEN="$(printenv RWX_ACCESS_TOKEN_SANHEDRINTECH)" rwx sandbox exec -- bash projects/convex-orm/probes/convex-semantics/run_diff.sh  # differential + live + runtime + benchmark
python3 projects/convex-orm/python/test_tracer.py                                                                                           # tracer, runs anywhere
```

## Using it (Python)
```python
class Task(Table):
    text: Optional[str]; owner: Optional[str]; done: Optional[bool]
    by_owner = Index("owner")

@mutation
def mine(m, owner):                       # traced once; symbolic args
    return m.read(Task).index("by_owner").eq(owner).take(50)

@mutation
def toggle(m, id):
    t = m.get(Task, id)
    flipped = m.let(~t.done.coalesce(False))
    m.patch(t, done=flipped)               # None would remove the field
    return flipped

db = Database(CONVEX_URL)
await db.mutate(toggle, id=task_id)
async for result in db.watch(mine, owner="me"):   # deduplicated; one Convex subscription shared by all watchers
    ...
```
**Mojo is required for the core; there is no Python fallback** (apps that commit the generated TS, like `convex-reflex`, need no Mojo at runtime, only to regenerate). Used in `convex-reflex`, which vendors this repo at `vendors/convex-orm`.

Execution is **generated TS only** (decided): `python -m convex_orm.codegen --module <your models> --bridge <core dir>` writes `schema.ts`, `generated.ts` (one Convex function per program: read-only ones are queries, the rest mutations) and `_rt.ts`; deploy them with `npx convex dev`/`deploy`. `Database(url)` then calls `generated:<program>`. There is no generic interpreter and no shared secret.

## CI
`rwx run .rwx/convex-orm.yml --wait --fail-fast` (repo root) runs every check on RWX, one filtered task each: Mojo unit tests, bridge + golden programs + static bounds, the Python tracer test, the differential run (evaluator vs generated TS on a real local Convex backend, with fuzzing, live subscriptions and the contention benchmark), and for `convex-reflex` the generated-files staleness check and the end-to-end service test. It runs on pushes to `main` and is not a required check, because Mojo is a nightly build.
