# Expressiveness study: can the v0 DSL express real mutations?

Method: write 12 realistic mutations against the IR in `DESIGN.md` (reads, `let`, `require`, `insert/patch/delete`, bounded `foreach`, Expr set) and mark where it breaks. Paper study only: nothing here has been run, and Convex's per-transaction limits are quoted from memory, not re-verified.

Legend: ✅ fits as designed, 🟡 fits after a small IR change, ❌ does not fit.

## 1. Counter increment ✅
```python
@mutation
def bump(m, id: Id[Counter]):
    c = m.get(Counter, id); m.patch(c, n=c.n + 1)
```

## 2. Toggle ✅
`m.patch(t, done=~t.done)`

## 3. Inventory decrement with guard ✅
```python
i = m.get(Item, id); m.require(i.stock >= qty, "out_of_stock"); m.patch(i, stock=i.stock - qty)
```

## 4. Transfer between accounts ✅
Two `get`s, `require(a.balance >= amt)`, two `patch`es. OCC handles ordering, so no lock order is needed.

## 5. Maintained aggregate (order + running total) ✅
`insert(Order, ...)` then `patch(summary, total=summary.total + amt, count=summary.count + 1)`. This is also how Convex itself recommends counting: denormalize.

## 6. Token-bucket rate limit 🟡
Needs `now()` (present) and `min`, `max`, `floor`:
```python
b = m.get(Bucket, key)
tokens = min(b.cap, b.tokens + (m.now() - b.last) * b.rate)
m.require(tokens >= 1, "rate_limited")
m.patch(b, tokens=tokens - 1, last=m.now())
```
**Change:** add `min/max/floor/abs` to Expr.

## 7. Upsert / get-or-insert by unique key 🟡
```python
rows = m.read(User).index("by_email").eq(email).take(1)
# need: if rows empty → insert, else → patch
```
v0 has `require` but no conditional statements, so this does not fit.
**Change options:** (a) a `when(cond, then=[...], else_=[...])` statement, or (b) first-class primitives `m.get_or_insert(...)` and `m.upsert(...)`.
**Recommendation: (b).** Branching statements need branch-local variables and conditional return values (see 8), which is how DSLs become languages.

## 8. Idempotent insert returning the existing id 🟡
Same shape as 7: `return existing._id if exists else new_id`. With `get_or_insert` returning the id, it fits. Without it, you'd need conditional bindings, which is the first sign of language growth.

## 9. Kanban move (fractional indexing) 🟡
```python
prev = m.read(Card).index("by_col_pos").eq(col).range(hi=target_pos).order("desc").take(1)
nxt  = m.read(Card).index("by_col_pos").eq(col).range(lo=target_pos).take(1)
m.patch(card, col=col, pos=(prev.pos + nxt.pos) / 2)   # needs "missing neighbour" defaults
```
Fits with `coalesce` for the first and last card. Float precision eventually forces a rebalance, which is a `foreach` over the column assigning `pos = i * 1024`.
**Change:** `foreach` must expose the loop index `i`. The rebalance is capped by `take`, so a column larger than the cap cannot rebalance atomically.

## 10. Cascade delete (project and its tasks) 🟡
`foreach(read(Task).index("by_project").eq(p).take(CAP), delete)` then `delete(project)`.
Fits only up to `CAP` rows. Beyond that the transaction must be split into batches (Convex's own advice: schedule follow-up batches). Atomicity across batches is lost, so use a tombstone flag in the first transaction plus batched deletes.

## 11. Bulk update: mark all tasks done for an owner 🟡
Same shape and cap as 10. The client loops: call `apply` repeatedly while the result says `more=true`. This needs the interpreter to return a `has_more` flag when a read hits its `take`.

## 12. Leaderboard / rank recompute ❌
Sort a large set by a computed score, assign ranks, and write them back. The DSL has no server-side sort or aggregate, and `foreach` is bounded and non-nesting. Same class: percentile, median, "top K of a computed expression" over more than `CAP` rows.
Options: maintain the ordering incrementally with an index on the score (fits as a read; the ranking is just index order), or fall back to an escape hatch.

## Also considered: not DSL problems
- **External data in a transaction** (price lookup, LLM call): compute in Python first and pass the result as an `arg`. Re-check it with `require` inside the transaction, since the value may be stale.
- **String processing** (slugs, regex): compute in Python, pass as an arg.
- **Count queries:** `take`-bounded reads can't count past the cap. Prefer maintained counters (see 5).

## Findings
- **Clean fits:** 1–5, plus most of 6, 9, 10 and 11 after small additions. That covers the bulk of what apps do: single and few-document atomic updates with guards.
- **Required IR changes:** `min/max/floor/abs`, `get_or_insert` and `upsert` primitives, `foreach` loop index, a `has_more` result flag when a read hits `take`.
- **Not adopting:** general `when` branches, mutable variables, nested loops. Primitives are cheaper than a language.
- **Genuine misses:** server-side sort or aggregate over unbounded data (12) and atomic multi-batch bulk operations (10, 11). These are real but rare. They confirm the escape hatch is needed eventually: client-side compare-and-set on the same IR, or compile-to-TS. Not for v0.
- **Design pressure to watch:** every primitive added should come with a mutation from a real app that needs it. If the primitive list passes about 20, revisit the language-vs-escape-hatch decision.
