# IR design (draft 1)

Goal: one typed, backend-neutral program format. Frontends (Python tracer, Python-AST transpiler, Mojo tracer) produce it; backends (TS codegen, Mojo evaluator, later a native engine; a JSON-plan interpreter existed and was removed) consume it. Status: design only. Items marked **[verify]** are from memory and must be checked against Convex docs or a live deployment before they are relied on.

## 1. Principles
- **Structured control flow only:** `let`, `if`, bounded `for`. No goto, no recursion, no user functions. TS emission and static analysis stay trivial.
- **Include `if` and `for` from day one.** The v0 tracer emits only straight-line code plus primitives, but the IR must not need a breaking change when richer frontends arrive.
- **Profiles instead of dialects:** one IR, several validators.
  - `plan` profile: what the removed generic interpreter supported (straight-line, `get_or_insert`/`upsert` primitives, one bounded `foreach`).
  - `ts` profile: adds `if`, `for`, early `return`, `let` rebinding. Used by compile-to-TS.
- **Convex is the semantic oracle.** Where our evaluator and real Convex disagree, Convex wins and we fix the evaluator.

## 2. Types
`Null, Bool, F64, I64, Str, Bytes, Id[Table], List[T], Obj{field: T}, Optional[T]`, plus `Doc[Table]` (an `Obj` with `_id: Id[Table]` and `_creationTime: F64`).

- Numbers: Convex's default number is float64, and int64 is a distinct type **[verified: PROBE-RESULTS.md]**; the Python client sends `int` as float64, and an int64 value is rejected by a `v.number()` field. Python `int` maps to `F64` unless the schema field is declared `i64`. Integer-valued F64 above 2^53 is a compile error, not silent rounding.
- **Absent vs null (decided, modelled on Mojo):** the IR mirrors Mojo's `Optional[T]`. `Optional[T]` means "absent or a `T`" (Convex `undefined` / `v.optional`). `Null` is an ordinary value type, so a nullable field is `T | Null` and "absent or null or T" is `Optional[T | Null]`, the analogue of Mojo's `Optional[Optional[T]]` (verified there to keep `Some(None)` distinct from `None`).
  - Python frontend, per field: `T` = required; `Optional[T]` = absent when `None` (the default); `Nullable[T]` = null when `None` (interop escape hatch). `None` is never ambiguous because the field's declared type decides.
  - Access on an `Optional` without `coalesce`/guard is a typecheck error (as in Mojo and Rust). `x is None` lowers to `is_absent` or `is_null` by field type; `==`/`is` use two-valued logic, never SQL three-valued.
  - `patch(t, f=None)` on an `Optional` field lowers to `Unset`; omitting `f` leaves it alone.
  - Arrays cannot hold `undefined` **[verified]** (an object field set to `undefined` is silently dropped, i.e. becomes absent), so `List[Optional[T]]` is rejected (use `List[Nullable[T]]`).
  - Wire boundary: Mojo core sees a missing dict key as absent and a key set to `None` as null (verified via a Mojo extension module). Python `convex` client: a missing key is absent and `None` is null **[verified]**, so for `Optional` fields the frontend must omit the key, not send `None` (the schema rejects null there).
- No implicit coercions between numeric types or between `Id` of different tables.
- Cross-type ordering for comparisons and index ranges must follow Convex's total order over values **[verified]**: `absent < null < int64 < float64 < boolean (false<true) < string < bytes < array < object`. int64 and float64 are not numerically interleaved (`eq(7)` does not match `7n`). Index ties break on `_creationTime`. The evaluator and the key codec depend on this.

## 3. Nodes
Flat arena: nodes stored in an array and referenced by integer id. This serialises cleanly, hashes cheaply, and is the natural Mojo representation.

**Expr**
- Literals: `null, bool, f64, i64, str, bytes`.
- `Arg(name)`, `Var(name)`, `Field(expr, name)`, `Index(list, i)`, `Len(list)`.
- Arithmetic: `add sub mul div mod neg`, `min max floor ceil abs`.
- Compare and logic: `eq ne lt le gt ge`, `and or not` (short-circuit), `if_expr(c, a, b)`, `coalesce(a, b)`, `is_null`, `is_absent`.
- Strings: `concat`, `lower`, `contains` (small fixed library; each addition needs a justifying mutation).
- `Now()`: fixed per transaction. No other nondeterminism in v0.
- `ObjLit{field: expr}`, `ListLit[expr]`.

**Read** (an Expr yielding `List[Doc]`)
`Read{table, index, eq: [Expr], lo?: (Expr, inclusive), hi?: (Expr, inclusive), order: asc|desc, take: const, filter?: Expr}`
- `index` must exist in the schema; `eq` is a prefix of its fields; at most one range, on the next field.
- `take` is a required constant (bounds the read set and Convex's per-transaction limits; the local backend warns at 32,000 documents read and allowed 9,000 writes and 29,000 reads in one function, so hard limits are still **[unverified]**).
- Result carries `has_more` (read hit `take`), exposed through `HasMore(read_var)`.
- `filter` is applied after the index range and after `take`: `take` bounds rows scanned, the filter then drops non-matching scanned rows, and every scanned document counts as read (the static bound stays `take + 1`). `has_more` reports whether the scan exceeded `take`, before filtering. Inside `filter`, `Field($row, name)` is the candidate row (GH79/GH80: `_` in the Python layer); other field refs use ordinary bindings.

**Stmt**
- `Let(name, expr)`, `Get(name, table, id_expr)` (yields `Optional[Doc]`).
- `Require(cond, error_code)`: abort the transaction, roll back, surface `error_code`.
- `Insert(name?, table, ObjLit)` → `Id`.
- `Patch(ref, ObjLit)`: shallow merge; `Unset` removes a field. `Replace(ref, ObjLit)`, `Delete(ref)`.
- `GetOrInsert(name, table, index, eq, defaults)` and `Upsert(...)`: primitives, not branches.
- `If(cond, then, else)`, `For(var, list_expr, body)` with `list_expr` always a `Read` or a bounded list, so iteration counts are statically capped.
- `Return(expr)`.

**Program**: `{args: {name: Type}, body: [Stmt], returns: Type}`.

## 4. Semantics (to pin down)
- **Evaluation order:** left-to-right, statements sequential. `and`/`or` short-circuit.
- **Errors:** `Require` failure, type error at runtime, or limit exceeded aborts the whole transaction. No partial writes.
- **`get` and `read` return snapshots (decided, matches Convex's `db.get`):** a document bound by `get` or iterated by `foreach` does not change when the program later patches it. A program that wants the new value must use the expression it computed, not re-read a field of the old binding. The evaluator captures the object node at get/read time and tests cover it.
- **Reads see own writes** within the program (**[verified]**: an index query inside a mutation sees the mutation's own insert).
- **Patch on a missing field with `Unset`** is a no-op; patching a deleted document is a runtime error.
- **Division:** F64 division; division by zero yields `Inf`/`NaN` as in JS. The Python evaluator must reproduce that (Python raises), so it routes through an explicit helper. This is a classic semantic-gap site.
- **Modulo and integer division on negatives:** use JS semantics; the Python evaluator must not use `%` or `//` directly.
- **String functions:** operate on UTF-16 code units in JS and on code points in Python. v0 restricts `lower/contains/concat` to well-defined cases and tests on non-BMP text.

## 5. Passes
1. **Typecheck** against the schema (tables, fields, indexes, Id tables).
2. **Profile check** (`plan` vs `ts`).
3. **Effect analysis:** tables and indexes read and written, giving per-function authorization and "which live queries can this invalidate".
4. **Bound analysis:** worst-case documents read/written from `take` caps and loop bounds, compared against Convex's limits (hard limits still unprobed).
5. **Canonicalisation + hash:** sorted keys, normalised literals, constant folding. The hash is the plan id and the cache key.

## 6. Mojo / Python boundary
- **IR crosses the boundary as data** (a dict or JSON), not as fine-grained object calls. Python frontends build dicts; `compile(ir, schema)` in Mojo parses into the arena and returns `{typed, effects, bounds, hash, ts_source | plan_json}`. This avoids a fragile PyObject-per-node API.
- A Mojo-native tracer later builds the arena directly with no serialisation.
- What lives in Mojo: arena + parser, typecheck, passes, TS emitter, fast evaluator, key codec.
- What stays Python: the tracer, Python-AST transpiler, schema declaration, Reflex bindings, the **reference evaluator**.
- Per the earlier finding, Mojo's value is a typed shared core and a fast evaluator, not codegen speed.

## 7. Verification strategy
**Decision: the evaluator is written in Mojo only.** There is no separate Python reference evaluator. Real Convex is the independent oracle, which is stronger than a second hand-written implementation.

Differential testing, driven from Python (Hypothesis generates programs and stores):
1. **Mojo evaluator** (in-memory store, sorted indexes, key codec) runs each program.
2. **Real Convex** (local deployment in an RWX sandbox) runs the same program via generated TS.
3. Results and final store state must match exactly. A divergence is a Mojo bug or a documented semantic gap.

Layers, in build order: value model + cross-type ordering (matches `PROBE-RESULTS.md`), key codec, evaluator, then the TS emitter. The generator targets known danger zones: float edge cases, negative modulo, non-BMP strings, int64 boundaries, empty reads, index ties, absent vs null.

Risk: Mojo is pre-1.0 and its syntax moves (`fn` was removed in favour of `def`), so pin the nightly version in CI and expect churn.

## 8. Open questions
1. **Value ordering and int64:** confirm Convex's cross-type order and int64/float64 rules against the docs and a live deployment before the key codec and comparisons are written.
2. ~~`Optional` vs `Null`~~ **Decided:** follow Mojo's `Optional` model; per-field mapping from the Python schema (see section 2). Remaining verification: index/ordering of absent fields, `eq(undefined)` behaviour, Python client serialisation.
3. **Id representation:** opaque string typed as `Id[Table]`, with a runtime table check in the evaluator.
4. **Where `plan` and `ts` profiles diverge in behaviour** (if at all): should they be guaranteed identical on the shared subset? I'd say yes, and the differential tests enforce it.
5. **Error model:** typed error codes only (`Require`), or also user-defined error payloads.

## 8b. Wire format (data crossing the Python/Mojo boundary)
Plain dicts/lists/scalars (JSON-compatible). Variables are named; the lowering assigns slots.

```
Program  = {"args": [name...], "arg_types"?: {name: {"type": "number"|"string"|"boolean", "optional"?: true}}, "body": [Stmt...]}
Expr     = {"lit": scalar}            # number | string | bool | null  (absent: {"absent": true})
         | {"arg": name} | {"var": name} | {"field": {"of": var, "name": str}}
         | {"obj": {field: Expr}} | {"list": [Expr...]}
         | {"op": opname, "args": [Expr...]}   # add sub mul div mod eq ne lt le gt ge and or not if coalesce is_absent min max concat has_more list_len first_field last_field now id_of length lower upper starts_with ends_with contains
Stmt     = {"let": {"as": name, "expr": Expr}}
         | {"get": {"as": name, "table": t, "id": Expr}}
         | {"read": {"as": name, "table": t, "index": ix, "eq": [Expr], "lo"?: Expr, "hi"?: Expr, "lo_incl"?: bool, "hi_incl"?: bool, "desc"?: bool, "take": int}}
         | {"require": {"cond": Expr, "code": str}}
         | {"insert": {"as": name, "table": t, "fields": {field: Expr}}}
         | {"patch": {"doc": var, "set": {field: Expr}, "unset": [field]}}
         | {"delete": var}
         | {"upsert" | "get_or_insert": {"as": name, "table": t, "index": ix, "eq": [Expr], "fields": {field: Expr}}}
         | {"foreach": {"in": var, "as": name, "index"?: name, "body": [Stmt...]}}
         | {"fold": {"in": var, "as": name, "key": Expr, "value": Expr, "into": name}}   # group+sum over a read's rows -> sorted [{key, value}]
         | {"append": {"to": var, "value": Expr}}
         | {"when": {"cond": Expr, "body": [Stmt...]}}
         | {"return": Expr}
Schema   = {"tables": {t: {"indexes": {ix: [field...]}, "fields"?: {name: {"type": "number"|"string"|"boolean", "optional"?: true}}}}}
```
When a table declares `fields`, every insert/patch/upsert is validated against them (required present, declared type, no undeclared fields). `arg_types` becomes Convex argument validators in the generated TS (absent = `v.any()`).

`upsert`/`get_or_insert` look up the first document matching `eq` on `index` (whose fields must be the first `len(eq)` index fields), else insert `fields`; `upsert` also patches `fields` onto an existing row. Golden programs live in `golden/programs.py`.

## 9. Next steps
1. ~~Verify value semantics against a live Convex deployment~~ done (`PROBE-RESULTS.md`).
2. ~~Mojo value model, ordering, key codec~~ done (`core/value.mojo`).
3. ~~Mojo indexed store and evaluator~~ done (`core/store.mojo`, `core/eval.mojo`): let/get/read/require/insert/patch/delete/foreach/upsert/get_or_insert/return, has_more, concat.
4. ~~Dict wire format, Python-importable bridge, Mojo TS emitter, automatic differential harness~~ done: `core/bridge.mojo`, `core/emit.mojo`, `golden/`, `probes/convex-semantics/run_diff.sh`. **15/15 scenarios match real Convex** (results, error codes, final database state), including all 8 combinations of range bounds and order.
5. ~~Python tracer (`@mutation`, `Table` schema classes, `schema_ts` codegen)~~ done in `python/convex_orm`; traced golden programs equal the verified hand-written IR exactly. Generated TS matches the Mojo evaluator on 15/15 scenarios. Read-only programs are emitted as Convex queries (effect analysis), so `watch` can subscribe.
6. `now()` done as an IR op (`{"op": "now", "args": []}`, epoch milliseconds, fixed for the whole execution as in Convex; the evaluator takes it from the run spec's `now`, default 1.7e12; differential-tested as stable-within-execution only, since wall-clock values can't be compared across the two sides; no Python tracer method yet, that is API surface). Evaluator gaps: more string functions, i64 arithmetic, index-field type checks.
7. ~~Effect analysis~~ (read-only -> query) and ~~static read/write bound analysis~~ (`core/bounds.mojo`) done; ~~scenario generation by fuzzing~~ done (`golden/fuzz.py`, 1,100 programs). Still open: a typecheck pass over the IR, and surfacing bounds as trace-time diagnostics (a user-visible choice, see API.md).
8. Reflex bindings (`live()`, `mutate()`) via the Python `convex` client calling generated functions.
