import { mutation, query } from "./_generated/server";
import { v } from "convex/values";
export const add = mutation({ args: { text: v.string() }, handler: async (ctx, { text }) => ctx.db.insert("items", { text, done: false }) });
export const toggle = mutation({ args: { id: v.id("items") }, handler: async (ctx, { id }) => { const d = await ctx.db.get(id); await ctx.db.patch(id, { done: !d!.done }); } });
export const list = query({ args: { n: v.optional(v.number()) }, handler: async (ctx, { n }) => ctx.db.query("items").order("desc").take(n ?? 100) });
