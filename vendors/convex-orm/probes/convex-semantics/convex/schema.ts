import { defineSchema, defineTable } from "convex/server";
import { v } from "convex/values";

export default defineSchema({
  opt: defineTable({
    k: v.string(),
    a: v.optional(v.number()),
    n: v.union(v.number(), v.null()),
    t: v.optional(v.union(v.number(), v.null())),
  }).index("by_a", ["a"]).index("by_n", ["n"]).index("by_t", ["t"]),
  vals: defineTable({ k: v.string(), v: v.optional(v.any()) }).index("by_v", ["v"]),
  fl: defineTable({ k: v.string(), v: v.number() }).index("by_v", ["v"]),
  ss: defineTable({ k: v.string(), v: v.string() }).index("by_v", ["v"]),
  ob: defineTable({ k: v.string(), v: v.any() }).index("by_v", ["v"]),
  items: defineTable({ stock: v.number() }),
  accts: defineTable({ bal: v.number() }),
  tasks: defineTable({ text: v.optional(v.string()), done: v.optional(v.boolean()), owner: v.optional(v.string()), rank: v.optional(v.number()), flag: v.optional(v.boolean()) })
    .index("by_done", ["done"]).index("by_owner", ["owner"]).index("by_rank", ["rank"]),
  users: defineTable({ email: v.string(), visits: v.optional(v.number()) }).index("by_email", ["email"]),
  notes: defineTable({ owner: v.string(), done: v.boolean(), points: v.number() }).index("by_owner", ["owner"]),
  agg_open_per_owner: defineTable({ key: v.string(), n: v.number() }).index("by_key", ["key"]),
  agg_points_per_owner: defineTable({ key: v.string(), n: v.number() }).index("by_key", ["key"]),
  agg_open_points: defineTable({ key: v.string(), n: v.number() }).index("by_key", ["key"]),
  shnotes: defineTable({ owner: v.string(), done: v.boolean(), points: v.number() }).index("by_owner", ["owner"]),
  agg_open_sharded: defineTable({ key: v.string(), n: v.number(), shard: v.optional(v.number()) }).index("by_key", ["key", "shard"]),
  big: defineTable({ i: v.number() }),
});
