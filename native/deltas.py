"""Row-level deltas between consecutive subscription results (#8).

`diff_rows(old, new)` returns the minimal change set for a list of documents keyed by `_id`; `apply_delta`
rebuilds `new` from `old` + delta. Order is sent only when it changed, as the id sequence, so a one-row edit in a
large list is O(changed rows) plus (only on reorder/insert/delete) the id list.
"""
from __future__ import annotations

from typing import Any

KEY = "_id"


def diff_rows(old: list[dict], new: list[dict], key: str = KEY) -> dict[str, Any]:
    if old == new:
        return {}
    old_by = {r[key]: r for r in old}
    new_ids = [r[key] for r in new]
    delta: dict[str, Any] = {}
    upserts = [r for r in new if old_by.get(r[key]) != r]
    removed = [i for i in old_by if i not in set(new_ids)]
    if upserts:
        delta["upsert"] = upserts
    if removed:
        delta["remove"] = removed
    if new_ids != [r[key] for r in old if r[key] in set(new_ids)] or any(r[key] not in old_by for r in new):
        delta["order"] = new_ids
    return delta


def apply_delta(old: list[dict], delta: dict[str, Any], key: str = KEY) -> list[dict]:
    if not delta:
        return list(old)
    rows = {r[key]: r for r in old}
    for i in delta.get("remove", []):
        rows.pop(i, None)
    for r in delta.get("upsert", []):
        rows[r[key]] = r
    order = delta.get("order") or [r[key] for r in old if r[key] in rows]
    return [rows[i] for i in order]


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
            delta = diff_rows(self._last_rows(), rows) if self._last is not None else {"order": [r[KEY] for r in rows], "upsert": rows}
            self._last = value
            yield value, delta

    def _last_rows(self):
        v = self._last
        return v.get("rows") if isinstance(v, dict) else v
