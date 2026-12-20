# Learnings (convex-orm)

Running notes from the research and probing so far. Facts here are either verified (with the source named) or flagged. Decisions live in `DESIGN.md` and `IR.md`; raw probe tables in `PROBE-RESULTS.md`.

## How Convex works (read from `get-convex/convex-backend`, shallow clone, 2026-12-16)
- Backend is Rust (`crates/`); user functions are TypeScript run in V8 isolates embedded by the Rust code. The sync protocol, committer, write log and subscription manager are all Rust.
- **Reactivity and OCC are one mechanism.** A query runs as a transaction at a timestamp and records a **read set**: per index, a set of key intervals (`database/src/reads.rs`). A subscription is a `Token(read set, ts)` (`token.rs`) held by the `SubscriptionManager` (`subscription.rs`) with an interval map per index. Every commit appends the index keys it touched to a timestamped **write log** (`write_log.rs`). A subscription is invalidated when a written key falls inside a subscribed interval; the sync worker then re-runs the query and pushes the result. Mutations validate their read set against the same log at commit (`committer.rs`) and retry on conflict.
- Every read is an index range; a full scan is a range on `_creationTime`. That restriction is what makes precise read sets tractable (SQL predicates would not be).
- The JS engine is for multi-tenant sandboxing and determinism, not for reactivity. It is a design choice, not a requirement of the reactive mechanism.
- Not verified: how the cloud shares one cached query result across clients with identical function and args.

## Clients and protocol
- **convex-rs** (Apache-2.0) is pure Rust: `tokio` + `tokio-tungstenite` + `serde_json`, no V8/Deno. It speaks the sync protocol directly; the server is what runs JS. The Python `convex` package almost certainly wraps it (not confirmed from the README).
- The sync protocol is small and its types are published as the versioned `convex_sync_types` crate (0.11.x): client messages `Connect, ModifyQuerySet, Mutation, Action, Authenticate, Event`; server messages `Transition, TransitionChunk, MutationResponse, ActionResponse, AuthError, FatalError, Ping`. No prose spec found. A `Transition` carries query updates at one timestamp, which is the consistent-snapshot guarantee. Pre-1.0; pin versions.
- Python client pitfall (from `projects/convex-reflex`): sync `for` over a subscription holds the GIL and freezes the process; always `async for`. Numbers come back as floats.
- Licensing: `convex-backend` is FSL-1.1-Apache-2.0 (competing-use restriction). Implement from public docs and the Apache-2.0 client types; do not copy backend code. Ask the Convex team for written OK before publishing.

## Design conclusions
- "No JS" in the user's repo does not require porting the server. Compiling the IR to TS (committed, generated) gives Convex's engine with no user-written JS. A generic interpreter also worked but was dropped (below).
- Mutation route: expression DSL (one RTT, tiny conflict window). Client-side compare-and-set (2 RTT, conflict window = RTT + compute, hot documents retry badly, needs range-read validation and an idempotency key) and compile-to-TS are later escape hatches behind the same IR. SQLAlchemy has both shapes (Core expressions plus `version_id_col`).
- The IR is the contract; Convex-interpreter, TS codegen, native engine are interchangeable backends (Ibis lesson). Small familiar API surface, plugin backends, strict compatibility (Narwhals). Compile what you can, fall back to Python for the rest (Chalk).
- 12-mutation study: DSL covers counters, toggles, guards, transfers, running totals, rate limits; needs small additions for upsert, loop index, min/max, `has_more`; cannot do server-side sort/aggregate over unbounded data or atomic multi-batch bulk operations.
- Mojo's value is a typed shared core and fast evaluator, not codegen speed.

## Convex value semantics (verified on a local backend)
- Cross-type index order: `absent < null < int64 < float64 < false < true < string < bytes < array < object`; ties break on `_creationTime`.
- int64 and float64 are distinct, schema-enforced types, never numerically equal or interleaved. Python `int` goes over the wire as float64; `ConvexInt64` is rejected by `v.number()`.
- Floats: `-inf < ... < -0.0 < +0.0 < ... < +inf < NaN`; -0.0 and +0.0 are distinct; NaN is storable and matches itself.
- Strings sort by UTF-8 bytes (not UTF-16). Objects compare as sorted (key, value) pairs and field order is irrelevant.
- Absent and null are distinct everywhere: separate in indexes (absent first), `eq(f, undefined)` matches missing fields, `eq(f, null)` matches only nulls, `patch(f: undefined)` removes the field. `undefined` in an array errors; in an object it is dropped.
- Python client: missing key = absent, `None` = null. `None` into a `v.optional(v.number())` field is rejected, so `Optional[T]` fields must omit the key.
- Mutations read their own writes. Schema validation runs on every write.
- Limits: a single mutation wrote 9,000 docs; a single query read 29,000 docs (warning at 32,000). My remembered "8,192 / 16,384" figures were wrong. Hard limits not yet found.

## Mojo
- Mojo nightly installs from `https://whl.modular.com/nightly/simple/` (`1.4.0rc2` here); stable `mojo` on PyPI was `1.2.0`.
- Syntax has moved: `fn` is removed (use `def`); `@export` needs an explicit `abi("C")`.
- A Mojo shared library built with `mojo build --emit shared-lib` with a `PyInit_<name>` exported function imports from plain Python. A standalone `mojo run` using Python interop crashed (`symbol not found: PyRun_SimpleString`, no libpython), so Python-facing code must be an extension module.
- `Optional[Optional[T]]` keeps `Some(None)` distinct from `None`, which models Convex absent vs null directly (the basis for the per-field `None` mapping).
- Pure-Mojo code (no Python interop) runs fine with `mojo run -I . file.mojo`. A flat arena with integer node ids avoids recursive structs and worked first try.
- A deliberately broken int64 encoding makes the test suite fail, so the tests do detect codec errors.

## Evaluator (Mojo, `core/`)
- Built and tested in the RWX sandbox: `value.mojo` (arena values, ordering, key codec), `store.mojo` (documents, ordered indexes, range scans, undo log), `eval.mojo` (IR subset: let/get/read/require/insert/patch/delete/foreach/return). `run.sh` runs the three test files.
- Programs are transactions: any error (including `require`) rolls back every write via the store's undo log, including writes from earlier loop iterations.
- Snapshot semantics matter: my first tests re-read a patched document's field and got stale values. Convex's `db.get` returns a copy, so the evaluator now captures the object at get/read time. A real mismatch between "live handle" and "snapshot" would have been invisible without the tests, and the differential harness against Convex should target it explicitly.
- Mojo 1.4 gotchas: `ref` is a keyword (cannot be a field name), `fn` is a keyword-removed error even as a variable name, non-implicitly-copyable structs need `ref x = list[i]` or `.copy()`, `Optional[UInt8]` params do not accept int literals.

## Differential testing results
- `probes/convex-semantics/run_diff.sh` builds the Mojo bridge, emits TypeScript for every golden program, starts a local Convex backend, runs each scenario on both sides and compares call results, error codes and the final state per table. 15/15 match.
- Things the harness caught while being built (all in my harness or schema, not in the evaluator): users table not reset between scenarios, schema missing an index and a field the program used, `take` listed as an arg but not passed. Real evaluator bug found earlier by hand-written TS twins: live-handle vs snapshot semantics for `get`.
- Absent semantics: an expression that evaluates to absent is dropped on insert and removes the field on patch, as in Convex. Implemented in the evaluator and emitter, covered by the "absent field handling" scenario.

## Live queries
- Read-only programs are emitted as Convex queries (effect analysis: no insert/patch/delete/upsert means `query`). Subscribed with the Python client, they push a new snapshot when a write lands inside their read range, using Convex's own read sets. A read-only program is not callable as a mutation (checked).
- **Decision: generated TS only.** The generic interpreter (`interp:run`/`runQuery`, secret-guarded) was removed. Before removal it matched the generated TS on 30/30 scenarios and 600/600 fuzz comparisons; after removal: 15/15 scenarios, 60/60 fuzz, live and runtime checks pass.
- **The Python client yields an identical value after any write, even to an unrelated table** (control experiment, native hand-written queries, `probe6.py`). So live bindings must dedupe by comparing with the previous value; the Reflex `LiveQueryBroker` should do this before writing state. I did not determine whether the server or the client produces the duplicate.
- Python tracer: `@mutation` functions are traced once with symbolic args; traced programs equal the verified hand-written IR exactly (`python/test_tracer.py`). Traced functions may only take symbolic parameters (a default-valued Python parameter becomes a symbol too).

## Differential fuzzing
- `golden/fuzz.py` generates random programs (gets, lets, arithmetic incl. div/min/max, requires, patches, inserts, range reads with foreach) and scenarios; seeds 7, 11, 23 x 100 programs x 2 calls each, compared across Mojo evaluator, generated TS and (then still present) the generic interpreter: 600/600 match; after removing the interpreter a 60-program run matches 60/60. The only mismatch seen was my harness comparing `NaN != NaN` in Python (now normalised).
- Widened (this session): deletes (including delete-twice and patch-after-delete), re-`get` of a deleted doc, deletes inside `foreach`, string values and concat (ASCII, accents, CJK, emoji, U+D7FF, U+FFFF), string index ranges and `eq`, string comparisons. Seeds 7, 11, 23, 31, 99, 5, 77, 123 x 100 programs: all 100/100 match after the two fixes below.
- **Evaluator bug found: patch/delete of a document already deleted in the same transaction.** Convex errors ("Update on nonexistent document", delete twice); the evaluator silently accepted it. Fixed (alive check in `eval.mojo`).
- **Evaluator bug found: NaN ordering.** `0.0/0.0` is a *negative* NaN on x86, and the order-preserving float encoding put it below -inf, so `le(NaN, 0)` was true. Convex has one NaN that sorts above everything. Fixed by canonicalising every NaN in `_ord_f64` (also fixes index keys).
- **Harness bug found:** a NaN call *result* compared unequal because the NaN normaliser skipped tuples.
- **Convex quirk (probe10.py): strings with an embedded NUL behave inconsistently in indexes.** With owners `a`, `a\0`, `a\0b`, `ab`: `eq("a")` returns `a`, `a\0` and `a\0b`; `eq("a\0")` returns only `a\0`; the range `(a, ab)` returns nothing even though `a\0` and `a\0b` sort inside it by byte order. The evaluator follows byte order and does not reproduce this. The fuzzer avoids NUL; programs that index user-supplied strings should reject or escape NUL. Worth confirming with the Convex team.
- **Schema validation is now in the evaluator** (was a known gap). The schema IR carries field types (`fields: {name: {type: number|string|boolean, optional?}}`, produced by `schema_ir` from the Python annotations); every insert, patch and upsert re-validates the document (required fields present, declared types, no undeclared fields), as Convex does. The fuzzer now generates wrong-type and undeclared-field writes; 8 seeds x 100 programs match 800/800.
- Fuzz coverage now also includes `upsert`/`get_or_insert` on `users` (with duplicate seed emails, so tie order is tested), `has_more`, and nested `foreach` with an inner read bounded by the outer row. Seeds 7, 11, 23, 31, 99, 5, 77, 123, 42, 2024, 9 x 100 programs: all match. The Mojo compiler warnings (`has_upper`, `sym`) are gone.
- **Order of errors in `patch`** (found by that fuzzing, matches the generated TS `ctx.db.patch(rt.doc(b)._id, {f: expr})`): the binding must exist, then the value expression runs (its type errors come first), then Convex rejects a deleted document. Checking "deleted" before evaluating the value gave the wrong error class.

## Contention benchmark (one hot document, 300 increments, 16 concurrent clients, local backend, RWX sandbox)
| Path | Final value | Throughput | p50 | p99 |
|---|---|---|---|---|
| native hand-written mutation | 300 (no lost updates) | 357-406 ops/s | 2 ms | 53-65 ms |
| generated TS (emitter) | 300 | 386 ops/s | 2 ms | 60 ms |
| generic interpreter (`interp:run`, since removed) | 300 | 355 ops/s | 3 ms | 51 ms |
- Read as: all three paths are serializable under contention, and the interpreter was not measurably slower than native at this scale (differences are within run-to-run noise except a ~1 ms p50 gap). One short run each on a local single-node backend with no network latency; this does not show large-scale behaviour, bigger programs, or network-RTT effects. The original worry (interpreter overhead) is not borne out here, but it is not disproven.

## Integration into convex-reflex (done)
- `projects/convex-reflex` no longer has hand-written Convex TS for its data: `web/tasks_model.py` defines the table and five programs, `convex/schema.ts` and `convex/generated.ts` are generated and committed (`scripts/codegen.sh`, which needs Mojo, so it runs in an RWX sandbox). After switching to generated-only, `scripts/e2e.sh` still passes. `scripts/e2e.sh` (RWX sandbox) passes: list/add/toggle/remove/clear, server-side validation, live watcher with distinct snapshots, one shared subscription, page imports.
- The secret guard (`CONVEX_ORM_SECRET`) went away with the interpreter. Argument validators now come from Python annotations on the program's parameters (`str`->`v.string()`, `int`/`float`->`v.number()`, `bool`->`v.boolean()`, `Optional[...]`->`v.optional(...)`; the tracer records them as IR `arg_types`, an unannotated parameter stays `v.any()`, an unsupported annotation raises `TraceError`). Checked live: `add_task(123)` is rejected with `ArgumentValidationError`. Remaining gap: generated functions are public and have no per-function auth; no `Id[Table]` validator yet (ids are `v.string()`) because `Id` typing is an undecided API question (API.md F).
- Schema IR now includes the built-in `by_creation_time` index; the emitter needed it declared to emit a creation-order read.
- Things the integration surfaced: `from __future__ import annotations` turned annotations into strings and broke `schema_ts` (fixed with `get_type_hints`); `reflex==0.8.28.post1` imports need `greenlet`, which `sqlalchemy>=2.1` no longer pulls (added to the project's pyproject); `createdAt` is gone because Convex's `_creationTime` already orders documents (`by_creation_time` is a built-in index); `tasks_stats` is computed client-side from the list; clear-completed deletes in batches of 500 and loops while `has_more`.
- `rwx sandbox exec` can fail with `git apply failed` when files the sandbox pulled back (`convex/_generated/*`) differ from local; `--reset` fixes it.

## Tooling gotchas (RWX sandbox)
- `rwx sandbox exec` needs `.rwx/sandbox.yml` (`rwx sandbox init`); repo clone needs the `SANHEDRINTECH` token (org `isabelmay`). The `MARCHILI` token named in `CLAUDE.md` is not set in this environment. Uncommitted files are shipped as a git patch.
- The sandbox is persistent: a previous run's local Convex backend keeps port 3210. Kill it before re-running, and do not `pkill -f convex` (it matches the running script itself; use `[c]onvex dev`).
- `CONVEX_AGENT_MODE=anonymous npx convex dev` runs a local backend with no account. Wait for "functions ready" before calling functions.

## Still unknown
- Negative NaN and NaN payloads, invalid UTF-8, hard read/write/size/argument limits, retry-on-conflict behaviour, how the Python client returns int64, bytes and nested objects.
- Whether the DSL alone is enough in practice (paper study only) and its real contention behaviour versus native mutations (not benchmarked).

## Value round trips and document limits (probe11.py, live local backend)
- **Round trips through the Python client:** Python `int` is stored as float64 and reads back as `float` (5 -> 5.0); `ConvexInt64` round-trips as `ConvexInt64` (incl. 2**62); `bytes` round-trip as `bytes`; nested dict/list/None/bool/empty string/emoji strings/`[]`/`{}` round-trip exactly (numbers inside nested values come back float). `-0.0` and `inf` are preserved. Negative NaN and NaN-with-payload are accepted and read back as a plain `nan` (Python cannot show the payload, so the payload question is not settled; the evaluator canonicalises NaN, which matched Convex in all fuzzing).
- **Hard limits confirmed (error text from the server):** arrays max **8192** elements (8193 rejected); objects max **1024** fields (1025 rejected); a value is rejected above **1 MiB** (a 1,000,000-byte string stored, 1,100,000 rejected); nesting depth: a value nested 15 levels deep inside the document stored, 16 and deeper rejected (total depth including the document and field is 16 in Convex's terms).
- **Field names:** non-ASCII (e.g. `é`) or control characters are rejected ("Field names can only contain non-control ASCII characters"); names starting with `$` are rejected everywhere; a nested `_x` is fine, but a top-level `_x` (and `_id`, `_creationTime`) is rejected. `convex_orm` now raises `TraceError` for such field names at schema time (`schema_ir`/`schema_ts`) instead of on the first write.
- The 8192/1024/1 MiB figures above are *per-value* limits, not per-transaction limits.

## Per-transaction ceilings (probe12.py, local backend)
- **Writes: 16,000 per function execution** (an insert loop of 16,000 passed; 16,385 failed with "Too many writes in a single function execution (limit: 16000)"). **Reads: 32,000 documents** (`take(32000)` passed, `take(32001)` failed with "Too many documents read in a single function execution (limit: 32000)"). A single mutation rejects atomically, nothing is written.
- These are this backend's defaults. Hosted Convex documents lower numbers (16384 reads / 8192 writes in the docs I remembered), so treat the limits as configurable per deployment, not constants.
- **Static bound analysis** (`core/bounds.mojo`, `convexcore.analyze(programs)`): since every read has a `take` and loops run over rows from a read, an upper bound on reads and writes per execution is computable from the IR (model: get 1 read; read take n = n+1 reads because the emitter fetches one extra row for `has_more`; insert 1 write + 1 read; patch/delete 1 write; upsert/get_or_insert 2 reads + 1 write; foreach multiplies the body by the loop's take). Tested against hand-computed numbers for the golden programs; a `foreach` over rows not produced by a read is rejected. Only the read ceiling was checked against Convex's own counter; wiring the bounds into trace-time errors or warnings would be user-visible behaviour, so it is left for the API decisions.
- Not covered yet: retry-on-conflict behaviour (indirectly evidenced: 300 increments at concurrency 16 lost no updates), invalid UTF-8 (cannot be produced from Python `str`).

## Maintained aggregates, slice 1 (insert-only `count`)
- `core/aggregates.mojo` is an IR -> IR pass (`convexcore.expand(programs, schema)`): a table can declare `aggregates: {name: {kind: "count", group_by, where?}}`; every `insert` into it is followed by `get_or_insert` of the group's counter row in hidden table `agg_<name>` (fields `key`, `n`, index `by_key`) and a patch `n = n + (where ? 1 : 0)`, all in the writing transaction. The evaluator and TS emitter needed no aggregate knowledge; one small op was added (`id_of`, the id of a document binding) for the patch/delete slices.
- Verified differentially (17/17): counts per group, two inserts into one group in one transaction, and rollback (a failing program leaves both inserts and both counters undone). The harness also asserts, for every scenario and both sides, that each maintained counter equals a fresh recount of its table (`agg_problems`).
- The pass refuses (instead of silently drifting) what is not implemented yet: patching a field the aggregate depends on, deleting from a table with aggregates, upsert/get_or_insert into one, and `sum`.
- Known evaluator gap: it cannot return a row set (`return var(rows)`), which generated TS can (`{rows, hasMore}`), so the counter-read program `open_count` is only exercised through generated TS.
- Next slices: patch (old/new predicate via a fresh `get` by `id_of`), delete, group-key moves, `sum`, sharding, `verify`/`rebuild`, fuzzing random writes against recount.
- **Slice 2 (patch, delete, group moves) done.** A patch touching a field the aggregate depends on is preceded by a fresh `get` by `id_of` (current state, not the stale snapshot), then `counter[old group] -= old predicate`, `counter[new group] += new predicate`, then the patch (same group nets to the right delta; moving owners moves the count). Delete: fresh `get`, `counter[group] -= predicate`, delete. Patches that touch no dependent field get no maintenance. The fuzzer now seeds `notes` through `add_note` and generates inserts, `done`/owner patches (including group-key moves) and deletes against `notes`, with the harness asserting maintained counter == fresh recount on both sides for every scenario. Seeds 7, 11, 23, 31 x 100 programs: all match and the invariant held. (A zero counter row is valid for a group with no matching rows; the recount ignores zeros.)
- **`sum` done.** `{"kind": "sum", "group_by": g, "field": f, "where"?: ...}` contributes the field's value (0 when `where` is false); patch/delete/group moves use the same old/new contribution deltas, and the dependent fields now include `f`. Three aggregates on `notes` (count of open per owner, sum of points per owner, sum of points of open notes) are maintained together; seeds 7, 11, 23, 31 x 100 programs match and the recount invariant held on both sides.

## String ops (API.md H) and a flaky e2e

- `length` counts code points (`[...s].length` / count of non-continuation UTF-8 bytes); `lower`/`upper` are ASCII-only (`rt.lower`/`rt.upper`); `starts_with`/`ends_with`/`contains` are byte-exact. Fuzzed against real Convex (Mojo vs generated TS agree).
- The reflex-e2e live watcher test was flaky: a live subscription keeps only the latest value, so rapid writes legitimately skip snapshots. The test now waits for each expected snapshot before the next write.
