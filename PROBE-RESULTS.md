# Convex semantics probe results

Run in an RWX sandbox against an anonymous local Convex backend (`npx convex dev`, `convex` npm latest, Python `convex` client). Source: `probes/convex-semantics/`. One run, 2026-12-18; re-run with
`RWX_ACCESS_TOKEN="$(printenv RWX_ACCESS_TOKEN_SANHEDRINTECH)" rwx sandbox exec -- bash projects/convex-orm/probes/convex-semantics/run.sh`

| Question | Result |
|---|---|
| Absent vs null at the Python client | Missing dict key arrives as absent; `None` arrives as null. Results omit absent keys and return `None` for null. |
| `None` for a `v.optional(v.number())` field | Rejected by schema validation (null is not a number). The frontend must omit the key for `Optional` fields. |
| Python `int` | Sent and returned as float64 (`1` comes back `1.0`). |
| `ConvexInt64` into a `v.number()` field | Rejected. int64 and float64 are distinct, schema-enforced types. |
| Cross-type index order | `absent < null < int64 < float64 < false < true < string < bytes < array < object`. |
| int64 vs float64 equality | Not numerically equal: `eq(7)` does not match `7n` and vice versa. |
| Index ties | Broken by `_creationTime` (every index implicitly ends in it). |
| `eq(field, undefined)` | Matches documents where the field is missing. |
| `eq(field, null)` | Matches only explicit nulls, not absent fields. |
| Optional field in an index | Absent documents are indexed and sort first, before null. |
| `patch(field: undefined)` | Removes the field. `patch(field: null)` stores null (if the schema allows it). |
| `undefined` in an array | Error: "undefined is not a valid Convex value". |
| `undefined` in an object field | Silently dropped; the field is absent. |
| Read your own writes | Yes: an index query in a mutation sees that mutation's insert. |
| Limits | One mutation inserted 9,000 docs without error. One query read 29,000 docs, with a warning "actual: 29000, limit: 32000". Hard limits later found in probe12: 16,000 writes and 32,000 documents read per execution (LEARNINGS.md); the earlier "8,192 writes / 16,384 reads" figures from memory were wrong for this backend version. |
| Schema validation | Enforced on every insert and patch, so generated `schema.ts` is a real guard. |

## Consequences for the IR
- The key codec and evaluator comparisons must follow the order above, including int64 sorting before float64 (not numerically merged).
- `Optional[T]` fields: omit on write, `is_absent` on read, `eq(undefined)` for index lookups. `Nullable[T]` fields: `eq(null)`.
- Bound analysis should treat 32,000 documents read as a soft ceiling for now; probe the hard limit before enforcing numbers.
- Python `int` defaults to float64; i64 needs an explicit `I64` field type and `ConvexInt64` on the wire.

## Second probe: floats, strings, objects
| Question | Result |
|---|---|
| Float order | `-inf < -1.5 < -5e-324 < -0.0 < +0.0 < 5e-324 < 1.5 < 1e308 < +inf < NaN` |
| -0.0 vs +0.0 | Distinct: `eq(0.0)` matches only `+0.0`, `eq(-0.0)` only `-0.0` |
| NaN | Stored, sorts last (above +inf), and `eq(NaN)` matches NaN |
| String order | UTF-8 byte order: `"" < "\0" < A < B < Z < a < "a\0" < ab < b < z < é < U+E000 < U+FFFF < U+1F600`. UTF-16 code-unit order would put U+1F600 before U+E000, so Convex is not UTF-16. |
| Object order | Sorted (key, value) pairs, shorter prefix first: `{} < {a:null} < {a:1} < {a:1,b:0} < {a:1,b:2} < {a:2} < {a:[1]} < {aa:0} < {b:0}` |
| Object field order | Irrelevant: `eq({b:2,a:1})` matches `{a:1,b:2}` |

All three assumptions made in `core/value.mojo` held, and golden tests for them are in `core/test_value.mojo`.

## Not yet probed
Hard read/write/size limits, argument size limit, mutation retry-on-conflict behaviour, negative NaN and NaN payloads, invalid UTF-8, how the Python client returns int64, bytes and nested objects.
