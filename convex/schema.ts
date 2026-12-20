import { defineSchema, defineTable } from "convex/server";
import { v } from "convex/values";

export default defineSchema({
  tasks: defineTable({
    text: v.string(),
    is_completed: v.boolean(),
  }).index("by_completed", ["is_completed"]),
});
