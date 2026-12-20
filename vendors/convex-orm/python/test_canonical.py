from convex_orm.canonical import call_key, canonical_args

assert canonical_args({"a": 1, "b": None, "c": True, "d": (1, 2), "e": {"x": None, "y": 3}}) == {
    "a": 1.0, "c": True, "d": [1.0, 2.0], "e": {"y": 3.0}}
assert type(canonical_args({"a": 1})["a"]) is float and canonical_args({"c": True})["c"] is True
# equivalent spellings share one subscription key
k = call_key("generated:f", {"owner": "me", "n": 1})
assert k == call_key("generated:f", {"n": 1.0, "owner": "me", "skip": None})
assert k != call_key("generated:f", {"owner": "me", "n": 2})
assert k != call_key("generated:g", {"owner": "me", "n": 1})
assert call_key("generated:f", {}) == call_key("generated:f", {"x": None})
print("canonical ok")
