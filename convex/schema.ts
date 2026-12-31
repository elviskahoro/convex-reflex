import { defineSchema, defineTable } from "convex/server";
import { v } from "convex/values";

export default defineSchema({
  tasks: defineTable({
    text: v.string(),
    is_completed: v.boolean(),
  }).index("by_completed", ["is_completed"]),
  agg_by_status: defineTable({
    key: v.boolean(),
    n: v.number(),
    shard: v.optional(v.number()),
  }).index("by_key", ["key", "shard"]),
});
