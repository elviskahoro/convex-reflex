# Probe: how does Convex treat index equality / ranges for strings containing NUL? (found by the string fuzzer)
import os
from convex import ConvexClient
c = ConvexClient(os.environ["CONVEX_URL"])
c.mutation("diff:reset", {})
for o in ["a", "a\u0000", "a\u0000b", "ab", "b", ""]:
    c.mutation("diff:mk", {"table": "tasks", "doc": {"owner": o}})
rows = c.query("diff:dumpAll", {})["tasks"]
print("stored owners:", [r["owner"] for r in rows])
show = lambda xs: [x.encode("unicode_escape").decode() for x in xs]
for lit in ["a", "a\u0000", "a\u0000b", "ab", ""]:
    print("eq", show([lit]), "->", show(c.query("diff:ownerEq", {"owner": lit})))
print("range (a, ab) ->", show(c.query("diff:ownerRange", {"lo": "a", "hi": "ab"})))
print("range (a, a\\u0000b) ->", show(c.query("diff:ownerRange", {"lo": "a", "hi": "a\u0000b"})))
