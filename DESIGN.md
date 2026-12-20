# convex-orm (placeholder name): design

An ORM-style library for Reflex projects with Convex's affordances (live queries, serializable transactions, typed schema) and **no JS written by the user**. Status: design only, nothing built.

## Decisions so far
- Server: stock Convex (self-hosted or cloud). **Generated TS only (decided):** each program is compiled from the IR to its own Convex function (`generated.ts`), so there is no JS written by the user and no generic interpreter. Convex's own engine provides read sets, OCC, the write log and subscriptions.
- Client: Python (convex-rs underneath via the `convex` package).
- **Mojo is required for the core (decided, no Python fallback):** evaluator, TS emitter and bridge are Mojo only. Apps that commit the generated TS (e.g. `convex-reflex`) need Mojo only to regenerate it and to run the differential tests.
- **Mutation route: expression DSL.** Python code is traced into a plan that executes atomically inside one Convex transaction. No client-side compare-and-set in v0.
- The **plan IR is the contract.** Generated TS on Convex is backend A (the generic interpreter built earlier was removed). A native engine could implement the same IR later without changing user code.
- Licensing: implement from public docs and the Apache-2.0 convex-rs types; do not copy `convex-backend` (FSL-1.1) code. Get written OK from the Convex team before publishing.

## Architecture
```
Reflex state ── live()/mutate() ──▶ Python API (schema, @query, @mutation)
                                      │ trace → Plan IR (canonical JSON)
                                      ▼
                     convex package (convex-rs) ──ws──▶ Convex deployment
                                                         convex/generated.ts (one function per program)
                                                           query    read-only programs
                                                           mutation programs that write
```

## Plan IR (v0)
Everything is JSON. Plans are canonicalised so identical plans share Convex's query cache and subscriptions.

- **Read:** `{table, index, eq: [Expr…], range: {lo?, hi?}, order, take, filter?: Expr}`. Index-range only. `take` is required and capped.
- **Expr:** literals, `arg(name)`, `field(ref, name)`, `+ - * /`, comparisons, `and/or/not`, `if(c, a, b)`, `coalesce`, `now()`.
- **Mutation program:** a straight-line list of statements run in one transaction:
  - `let x = get(id)` or `let rows = read(Read)`
  - `require(Expr, error)`: abort with a typed error
  - `insert(table, {field: Expr})`, `patch(ref, {field: Expr})`, `delete(ref)`
  - `foreach(rows, body)`: bounded by the read's `take`, no nesting (v1, hard cap)
- **Return:** an Expr over the lets.

Deliberately absent: general loops, user functions, string processing beyond concat, network. New operators need a written justification, because this is where DSLs rot.

## Python surface
```python
class Task(Table):
    text: str
    done: bool = False
    owner: Id[User]
    by_owner_done = Index("owner", "done")

@query
def open_tasks(q, owner: Id[User]):
    return q.table(Task).index("by_owner_done").eq(owner, False).order("desc").take(50)

@mutation
def toggle(m, id: Id[Task]):
    t = m.get(Task, id)
    m.require(t.exists, "not_found")
    m.patch(t, done=~t.done)          # ~ builds a Not expr; Python `if` on a symbolic value raises

class S(rx.State):
    tasks: list[Task] = live(open_tasks, owner=...)
    @rx.event
    async def flip(self, id: str): await mutate(toggle, id=id)
```
Tracing runs the function once at decoration time with symbolic values. Python control flow on symbols raises a clear error; use `m.when(...)` / `m.require(...)`.

## Risks to settle in the spike
1. **IR expressiveness:** can it cover real apps' mutations? Collect 10 realistic mutations (counters, inventory, kanban reorder, conditional insert) and see what falls out of the DSL.
2. **Escape hatch:** when the DSL isn't enough (v0: raise). v1 candidates: client-side compare-and-set on the same IR, or compile-to-TS.
3. **Authz:** generated functions are public Convex functions, but each one only does what its program does (the old any-table interpreter and its secret are gone). Args are validated from Python annotations (unannotated = `v.any()`); per-function auth/internal functions are next.
4. **Convex limits** (documents read per transaction, argument size) apply to plans.
5. **Performance:** benchmark hot-counter contention: native Convex mutation vs DSL plan, p50/p99, throughput.

## Phases
0. IR + pure-Python reference evaluator over an in-memory store (property tests: results equal naive evaluation).
1. TS interpreter + Python tracer + schema → `convex/schema.ts` codegen; run against a local deployment (`npx convex dev`).
2. Reflex `live()` / `mutate()`, wired into `projects/convex-reflex`.
3. Benchmarks and the 10-mutation expressiveness study.
4. Optional: Mojo for the compiler, native engine behind the same IR.
