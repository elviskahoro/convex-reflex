# Public API: structure proposal (nothing here is decided or built)

Status: **for your review**. `python/convex_orm/` already contains a first-draft tracer and runtime that I wrote *before* you asked to hold the API design. Treat that code as a prototype of the internals, not as the API; it can change freely.

## 1. What is stable underneath (not API, safe to build on)
```
user code ──▶ [API surface: undecided] ──▶ IR wire format (IR.md 8b)
                                              ├─▶ Mojo evaluator (tests, local engine)
                                              ├─▶ TS emitter  ──▶ generated Convex functions
                                              └─▶ generated TS (generated:<program>)
```
Everything below the API surface is verified (30/30 differential matches, 600/600 fuzz matches). The API only has to produce the IR dict.

## 2. Decisions that shape the API (each needs your input)

### A. How users declare tables
**DECIDED (user): `Table` is a pydantic `BaseModel` subclass** (A1 declaration style: annotations plus `Index` class attributes; `id`/`creation_time` aliased to `_id`/`_creationTime`; absent = never set, null = `None`). Findings below.

| Option | Sketch | Notes |
|---|---|---|
| A1 class + annotations (draft) | `class Task(Table): text: Optional[str]; by_owner = Index("owner")` | SQLModel-like; indexes are class attributes |
| A2 pydantic models | `class Task(BaseModel)` + a registry decorator | reuse validation, Reflex already pydantic-friendly |
| A3 Reflex `rx.Model`-compatible | table classes double as Reflex state row types | tightest Reflex fit, couples to Reflex versions |

**Findings so far on A (probe: `probes/reflex-table-model/probe_table_model.py`, Reflex 0.8.28.post1, pydantic 2.14.4; these are facts, not a decision):**
- A `Table(BaseModel)` base with `model_config = ConfigDict(ignored_types=(Index,), populate_by_name=True)` works: `by_owner = Index("owner")` stays a class attribute and is not a model field.
- pydantic's `model_fields_set` keeps absent and null apart: a missing key is "never set" and a `null` key is "set to None"; `model_dump(by_alias=True, exclude_unset=True)` reproduces the original Convex document exactly. Assigning `None` marks a field as set (no way to un-set by assignment).
- Convex system fields work as `id: str = Field(alias="_id")` and `creation_time: float = Field(alias="_creationTime")` (round trip verified).
- `list[Task]` as a Reflex state var works with `rx.foreach`: attribute vars (`t.text`, `t.id`, `rx.cond(t.done, ...)`) resolve, `page` compiles with `app._compile()`, and the state serializes to the frontend JSON as `{"id", "creation_time", "text", "owner": null, "done": true}`. In the frontend JSON an absent field and a null field are both `null` (the absent/null distinction exists on the Python side only).

**DECIDED (user): maintained aggregates, declared like indexes (option 2).** Not Chalk-style `_` fields.
```python
class Task(Table):
    owner: str; done: bool
    by_owner = Index("owner")
    open_per_owner = Aggregate(count, group_by="owner", where=Task.done == False)   # also sum(field)
```
The counter lives in a hidden system table keyed by the group value; the compiler injects `predicate(after) - predicate(before)` deltas into every write to the table (insert/patch/delete/upsert/bulk loops, group-key moves decrement the old group and increment the new one), in the same transaction, so counts are exact. First version: `count` and `sum`; `min/max` become ordered-index reads. Opt-in sharding (`shards=N`) for hot groups. Safety net: `verify` (recount vs maintained) and bounded-batch `rebuild`. Tested by fuzzing random writes and asserting maintained == fresh recount on the Mojo evaluator and on real Convex. Bounds analysis includes the extra read/write per affected write. **Reading (decided): a method on the table**: `Task.open_per_owner.get(key)` (0 if the group has no entry) and `.all().limit(n)`; usable in queries (live) and mutations (guards).

### B. How users write server logic
**DECIDED (user): verbs only** (dataframe style, Ibis/Narwhals-inspired): `Task.get(id).update(done=~_.done)`, `Task.where(done=True).limit(500).delete()`, guards via `require(cond, "code")`, multi-step logic as a sequence of verb calls. No AST transpiler. The B1 builder stays an internal IR layer only. Index choice: item C.

**Verb names frozen (GH80):** `get`, `insert`, `where`, `filter`, `order_by`, `limit`, `update`, `delete`, plus `require` and `.has_more`. No aliases; renaming after this point is a breaking change. **`_` semantics frozen (GH80):** `_` is always the current row, row-local only — the row being updated in `update(...)` values (bulk included), the candidate row in `filter(...)`, the row being aggregated in `Aggregate(where=...)`. `_` never binds another row or table, so it cannot express cross-row references; those use explicit bindings (`t = Task.get(id)`, then `t.field`), which work inside `update(...)` and `filter(...)`. `_` in `insert(...)` fields or `where(...)` values is a trace error.
 (mutations and queries)
| Option | Sketch | Notes |
|---|---|---|
| B1 builder object (draft) | `t = m.get(Task, id); m.patch(t, done=~t.done.coalesce(False))` | explicit, no magic; verbose |
| B2 SQLAlchemy-style expressions | `update(Task).where(Task.id == id).values(done=~Task.done)` | familiar; needs automatic index selection |
| B3 deferred `_` placeholders (Chalk/Ibis) | `Task.done = ~_.done` | compact; only fits simple updates |
| B4 plain Python via AST transpile | `def toggle(id): t = db.get(Task, id); t.done = not t.done` | most natural; biggest compiler, subset rules |
These are not exclusive: B1 is the IR-facing layer, B2/B4 could compile down to it.

### C. Reads: explicit index or inferred?
**DECIDED (user): inferred only, with `.explain()`** (matches Ibis/Narwhals/Malloy, which never name indexes). The compiler picks the index whose prefix binds the most `where(...)` equality fields (ties: shortest index, then declaration order). A `where(...)` no index prefix serves at all is an error naming the `Index(...)` to add; never a full scan. No `.using()` for now (can be added later without breaking users).

**Residual filters decided (GH79): post-index filter.** When the chosen index covers only a prefix of the equality fields, the leftover fields become a post-index filter on the scanned rows (the Convex model: everything scanned counts as read), and `.filter(cond)` conditions join the same filter. No exact-cover index is required. `limit(n)` bounds rows *scanned* (the index range), before filtering, so the read bound stays `limit + 1` and `.explain()` reports `filter_fields`/`has_filter` per read; `has_more` means the scan hit the limit. The one exception: `order_by(...)` still needs an index on exactly the `where(...)` fields. This needs no backend support beyond generated TS: the emitter collects the bounded scan and filters in JS, identical in the Mojo evaluator.

Convex only supports index ranges. `select(Task).where(Task.owner == x)` can be compiled to `by_owner.eq(x)` by index selection, or users name the index. Options: explicit only (honest, matches Convex), inferred with an error when no index fits (SQLAlchemy feel), or both.

### D. Runtime shape for Reflex
**DECIDED (user): D3, both.** `live(program, **args)` state-var descriptor built on explicit `db.watch/mutate` (D1, which stays available). D2 depends on Reflex internals. Partially checked (Reflex 0.8.28): state mixins (`mixin=True`) and `__init_subclass__` exist, so `live(...)` can expand into a normal state var plus a generated background handler started from `on_load` (what the demo does by hand). Not yet verified: resubscribing when an argument var changes, and cleanup when a session ends (Reflex has no per-state disconnect hook; the token manager's disconnect is internal). Needs a live socket test before promising D2.

| Option | Sketch |
|---|---|
| D1 explicit async calls (draft) | `await db.mutate(toggle, id=...)`, `async for rows in db.watch(mine, owner=...)` |
| D2 state-var descriptor | `tasks: list[Task] = live(mine, owner=lambda s: s.user)` auto-refreshing |
| D3 both | D2 built on D1 |
Dedupe and subscription sharing are already inside D1 and would be reused.

### E. Execution backend default
**Decided: generated TS only.** The generic interpreter was removed (benchmarks showed no clear difference, and generated functions don't expose every table). Cost: a codegen step (needs Mojo) and a deploy after each program change.

### F. Types and errors
**DECIDED (user): typed ids `Id[Task]`** (a validated `str` subclass; generated args use `v.id("tasks")`; serializes as a plain string in Reflex). Row results are the pydantic `Table` models (decision A). `Optional`/`Nullable`: unset = absent, `None` = null (decision A), so no separate `Nullable` spelling. **`require` errors: a class per code (decided)**: `class OutOfStock(Require): code = "out_of_stock"`, used as `require(cond, OutOfStock)`; the generated TS still throws the code string and the runtime maps it back to the class.

(Decided: no pure-Python fallback for the Mojo core; committed generated TS needs no Mojo at runtime.)
- Ids: `Id[Task]` typed vs plain `str`.
- Row results: raw dicts vs pydantic models built from the table class.
- `require(cond, "out_of_stock")`: surface as a Python exception class per code (`OutOfStock`) or one `Require` exception with `.code`.
- `Optional[T]` (absent) vs `Nullable[T]` (null) spellings as in IR.md section 2.

### G. Auth
**DECIDED (user): internal functions + admin key.** Generated functions become `internalMutation`/`internalQuery`, callable only with a deploy/admin key from the Reflex server; authorization lives in Reflex code. **Verified (probe13.py, local backend):** internal functions are rejected without a key ("Could not find public function"); `ConvexClient.set_admin_auth(key)` lets the Python client call internal queries and mutations and subscribe to internal queries; public functions still work with the key. The local key is in `.convex/local/default/config.json` (never print it). Hosted deployments use a deploy key; not tested.

### H. String operations
**DECIDED (user):** `length` = Unicode code points (Python-like; emitted as `[...s].length`); `starts_with`/`ends_with`/`contains` exact; `lower`/`upper` ASCII-only so the Mojo evaluator and generated TS always agree. Each is differential- and fuzz-tested before it ships.

## 3. Proposed module layout (to react to)
```
convex_orm/
  schema.py     Table, Index, schema_ir, schema_ts       (decision A)
  program.py    builder / tracer -> IR                     (decision B, C)
  runtime.py    Database: mutate, query, watch             (decision D, E)
  reflex.py     live() descriptor, state mixin             (decision D, optional import)
  errors.py     typed errors                               (decision F)
  cli.py        `convex-orm codegen|deploy|check`          (schema.ts, generated TS, differential self-check)
```

## 4. What I will keep doing without API input
Typecheck/effect/bound passes in Mojo, `now()` and more string functions, fuzzer coverage, benchmarks at larger scale, packaging the Mojo bridge. None of these change the surface above.

## 5. What I need from you
Pick or react to A–F (even "A1, B1+B2, C both, D3, F typed (E is decided: generated only)" is enough), or tell me which sketches to flesh out with fuller examples before choosing.

## Status of decisions (implemented in `python/convex_orm/model.py`)

| Decision | State |
| --- | --- |
| A: `Table(BaseModel)`, `Index`, aliased `id`/`creation_time` | built, traced + codegen tested |
| B: verbs `get/insert/where().filter().order_by().limit().update()/delete()`, `require`, `.has_more` | built, names frozen (GH80); `_` row-local only (updated/filtered/aggregated row), cross-row via explicit bindings, `_` in `insert`/`where` values is a trace error |
| C: index inference + `explain()` | built; most-bound prefix wins (ties: shortest, declaration order), error names the `Index(...)` to add; residual filters decided (GH79): post-index filter, `limit` bounds scanned rows, `explain()` shows `filter_fields`/`has_filter` |
| F1: `Id[Task]` | built; emits `v.id("tasks")` |
| F2: `Require` classes | built; `Database` maps `require:<code>` errors back to the class |
| G: internal functions + admin key | built (default; `public=True` opts out); `Database(admin_key=)`; hosted deploy-key behaviour untested |
| H: strings | built, fuzzed |
| Aggregates: declaration, `.get(key)`, count/sum | built |
| Aggregates: `verify` (GH73), bounded-batch `rebuild` (GH74), `shards=N` (GH75), `.all().limit(n)` (GH76) | built on a group+sum `fold` IR op (IR.md 8b), both evaluators; batch limits are traced constants chosen for Convex Cloud transaction limits |
| D2: `live(...)` | runtime built (`convex_orm/live.py`); resubscribe-on-arg-change + session cleanup verified over real websockets: `probe15.py` (LiveQuery vs local backend), `probe16_reflex_live.py` (real `rx.State` via Reflex's state manager, reflex 0.12.1), and unit tests (`python/test_live.py`); browser-UI e2e in a served Reflex app not done |

Rebuild protocol (GH74): trace `reset`/`apply` programs from `Aggregate.rebuild_reset(limit, cursor)` /
`rebuild_apply(limit, cursor)`, then `Database.rebuild_all(reset, apply)` loops bounded batches
(`{hasMore, last}` cursor over `_creationTime`) until done — one Convex transaction per batch.
Apply accumulates per batch (a group may span batches) after reset drains all counter rows.

Open: adopt `live()` (D2) in the demo once built — tracked in #77, not here. (Residual filters, verb names, and `_` semantics settled in GH79/GH80.)

Demo (`convex-reflex`, separate repo elviskahoro/convex-reflex): already on this layer — `web/tasks_model.py` defines `Task(Table)`, `Id[Task]` args, `where(...).limit(...).delete()`, maintained `Aggregate` counts, `Require` classes; reads are browser-direct Convex subscriptions and server-side paths use `Database.watch/query/mutate` (D1). Its vendored `vendors/convex-orm` is a git subtree of upstream elviskahoro/convex-orm; this monorepo copy is synced from that upstream (canononical args, `viewer()`/`auth=True`, native-client `Database`). Remaining demo item: adopt `live()` (D2) once built — tracked in #77, not here.
