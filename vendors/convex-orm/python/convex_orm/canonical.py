"""Canonical call arguments, so equivalent calls share one Convex query cache entry and one subscription.

Convex keys its query cache and subscriptions on (function, args). Python call sites spell the same value several
ways (`1` vs `1.0`, an explicit `None` vs an omitted argument, a tuple vs a list), so arguments are normalised once
here, before they are sent and before they are used as a `Database.watch` key:

* `None` values are dropped. Convex has no `undefined` on the wire, an absent key is the representation, and sending
  `None` for a `v.optional(...)` argument is rejected.
* `int` becomes `float` (Python ints go over the wire as float64 anyway); `bool` is left alone.
* tuples become lists; dicts and lists are normalised recursively.
"""
from __future__ import annotations

import json
from typing import Any


def canonical_value(x: Any) -> Any:
    if isinstance(x, bool):
        return x
    if isinstance(x, int):
        return float(x)
    if isinstance(x, (list, tuple)):
        return [canonical_value(i) for i in x]
    if isinstance(x, dict):
        return {k: canonical_value(v) for k, v in x.items() if v is not None}
    return x


def canonical_args(args: dict[str, Any]) -> dict[str, Any]:
    return {k: canonical_value(v) for k, v in args.items() if v is not None}


def call_key(fn: str, args: dict[str, Any]) -> str:
    """Stable identity of a (function, canonical args) call: the dedupe key for subscriptions."""
    return json.dumps([fn, canonical_args(args)], sort_keys=True, default=str)
