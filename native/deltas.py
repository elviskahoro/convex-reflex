"""Row-level deltas between consecutive subscription results (#8).

`diff_rows(old, new)` returns the minimal change set for a list of documents keyed by `_id`; `apply_delta`
rebuilds `new` from `old` + delta. Order is sent only when it changed, as the id sequence, so a one-row edit in a
large list is O(changed rows) plus (only on reorder/insert/delete) the id list.
"""
from __future__ import annotations

from typing import Any

KEY = "_id"


def diff_rows(old: list[dict], new: list[dict], key: str = KEY) -> dict[str, Any]:
    """Delta from `old` to `new`: `remove` ids, `upsert` changed existing rows, `insert` [[index, row], ...] for new rows
    (ascending final positions). If surviving rows were reordered, `order` (the full id list) is sent instead."""
    if old == new:
        return {}
    old_by = {r[key]: r for r in old}
    new_set = {r[key] for r in new}
    removed = [i for i in old_by if i not in new_set]
    delta: dict[str, Any] = {}
    if removed:
        delta["remove"] = removed
    upsert = [r for r in new if r[key] in old_by and old_by[r[key]] != r]
    if upsert:
        delta["upsert"] = upsert
    survivors_old = [r[key] for r in old if r[key] in new_set]
    survivors_new = [r[key] for r in new if r[key] in old_by]
    if survivors_old == survivors_new:
        inserts = [[i, r] for i, r in enumerate(new) if r[key] not in old_by]
        if inserts:
            delta["insert"] = inserts
    else:
        delta["upsert"] = [r for r in new if old_by.get(r[key]) != r]
        delta["order"] = [r[key] for r in new]
    return delta


def apply_delta(old: list[dict], delta: dict[str, Any], key: str = KEY) -> list[dict]:
    if not delta:
        return list(old)
    if delta.get("reset"):  # full snapshot: ignore whatever the receiver had
        return list(delta.get("upsert", []))
    rows = {r[key]: r for r in old}
    for i in delta.get("remove", []):
        rows.pop(i, None)
    for r in delta.get("upsert", []):
        rows[r[key]] = r
    if "order" in delta:
        return [rows[i] for i in delta["order"]]
    out = [rows[r[key]] for r in old if r[key] in rows]
    for index, row in delta.get("insert", []):
        out.insert(index, row)
    return out


class DeltaStream:
    """Wrap a watch() stream: yields (full_value, delta) pairs; non-list values pass through with delta None."""

    def __init__(self, source):
        self._src, self._last = source, None

    async def __aiter__(self):
        async for value in self._src:
            rows = value.get("rows") if isinstance(value, dict) else value
            if not isinstance(rows, list) or (rows and not isinstance(rows[0], dict)):
                yield value, None
                continue
            if self._last is not None and value == self._last:
                continue  # identical re-push: nothing changed
            delta = diff_rows(self._last_rows(), rows) if self._last is not None else {"reset": True, "order": [r[KEY] for r in rows], "upsert": rows}
            self._last = value
            yield value, delta

    def _last_rows(self):
        v = self._last
        return v.get("rows") if isinstance(v, dict) else v
