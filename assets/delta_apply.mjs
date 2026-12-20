// Applies a row-level delta (see native/deltas.py) to a list of documents keyed by `_id`. Mirrors `apply_delta`.
export function applyDelta(rows, delta, key = "_id") {
  if (!delta || Object.keys(delta).length === 0) return rows;
  if (delta.reset) return delta.upsert ?? [];
  const by = new Map(rows.map((r) => [r[key], r]));
  for (const id of delta.remove ?? []) by.delete(id);
  for (const r of delta.upsert ?? []) by.set(r[key], r);
  if (delta.order) return delta.order.map((id) => by.get(id));
  const out = rows.map((r) => r[key]).filter((id) => by.has(id)).map((id) => by.get(id));
  for (const [index, row] of delta.insert ?? []) out.splice(index, 0, row);
  return out;
}
