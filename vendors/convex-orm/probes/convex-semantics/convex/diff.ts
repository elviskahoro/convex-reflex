// TS twins of the programs in core/test_eval.mojo. Same scenarios, run on real Convex.
import { mutation, query } from "./_generated/server";
import { v } from "convex/values";

const DEFAULT_TABLES = ["items", "accts", "tasks", "users"];
export const reset = mutation({
  args: { tables: v.optional(v.array(v.string())) },
  handler: async (ctx, { tables }) => {
    for (const t of tables ?? DEFAULT_TABLES)
      for (const d of await ctx.db.query(t as any).collect()) await ctx.db.delete(d._id);
  },
});

export const mk = mutation({
  args: { table: v.string(), doc: v.any() },
  handler: async (ctx, { table, doc }) => ctx.db.insert(table as any, doc),
});

export const decrement = mutation({
  args: { id: v.id("items"), qty: v.number() },
  handler: async (ctx, { id, qty }) => {
    const i = (await ctx.db.get(id))!;
    if (!(i.stock >= qty)) throw new Error("require:out_of_stock");
    await ctx.db.patch(id, { stock: i.stock - qty });
    return i.stock - qty;
  },
});

export const transfer = mutation({
  args: { from: v.id("accts"), to: v.id("accts"), amt: v.number() },
  handler: async (ctx, { from, to, amt }) => {
    const a = (await ctx.db.get(from))!, b = (await ctx.db.get(to))!;
    await ctx.db.patch(from, { bal: a.bal - amt });
    await ctx.db.patch(to, { bal: b.bal + amt });
    if (!(a.bal - amt >= 0)) throw new Error("require:overdraft");
  },
});

export const toggle = mutation({
  args: { id: v.id("tasks") },
  handler: async (ctx, { id }) => {
    const t = (await ctx.db.get(id))!;
    const flipped = !(t.done ?? false);
    await ctx.db.patch(id, { done: flipped });
    return flipped;
  },
});

export const insertThenFail = mutation({
  args: {},
  handler: async (ctx) => { await ctx.db.insert("tasks", { text: "ghost" }); throw new Error("require:boom"); },
});

export const snapshotAfterPatch = mutation({
  args: { id: v.id("items") },
  handler: async (ctx, { id }) => {
    const i = (await ctx.db.get(id))!;
    await ctx.db.patch(id, { stock: 1000 });
    return i.stock; // old snapshot value
  },
});

export const rankAll = mutation({
  args: { owner: v.string(), failAt: v.optional(v.number()) },
  handler: async (ctx, { owner, failAt }) => {
    const rows = await ctx.db.query("tasks").withIndex("by_owner", (q) => q.eq("owner", owner)).take(10);
    let i = 0;
    for (const r of rows.slice(0, 3)) {
      await ctx.db.patch(r._id, { rank: failAt === undefined ? i : 99 });
      if (failAt !== undefined && i >= failAt) throw new Error("require:too_many");
      i++;
    }
  },
});

export const dump = query({
  args: {},
  handler: async (ctx) => ({
    items: (await ctx.db.query("items").collect()).map((d) => d.stock),
    accts: (await ctx.db.query("accts").collect()).map((d) => d.bal),
    tasks: (await ctx.db.query("tasks").collect()).map((d) => ({ text: d.text, done: d.done, owner: d.owner, rank: d.rank })),
    notDone: (await ctx.db.query("tasks").withIndex("by_done", (q) => q.eq("done", false)).collect()).length,
  }),
});

export const dumpAll = query({
  args: { tables: v.optional(v.array(v.string())) },
  handler: async (ctx, { tables }) => {
    const out: Record<string, any[]> = {};
    for (const t of tables ?? DEFAULT_TABLES)
      out[t] = (await ctx.db.query(t as any).collect()); // creation order
    return out;
  },
});

// Controls for push precision: a hand-written query with the same read range as the interpreter's.
export const myTasksNative = query({
  args: { owner: v.string() },
  handler: async (ctx, { owner }) =>
    (await ctx.db.query("tasks").withIndex("by_owner", (q) => q.eq("owner", owner)).take(51)).map((d) => ({ text: d.text })),
});
export const countItems = query({ args: {}, handler: async (ctx) => (await ctx.db.query("items").collect()).length });

export const bumpNative = mutation({
  args: { id: v.id("items") },
  handler: async (ctx, { id }) => { const i = (await ctx.db.get(id))!; await ctx.db.patch(id, { stock: i.stock + 1 }); },
});

// probe10: string index equality/range with embedded NUL
export const ownerEq = query({
  args: { owner: v.string() },
  handler: async (ctx, { owner }) => (await ctx.db.query("tasks").withIndex("by_owner", (q: any) => q.eq("owner", owner)).collect()).map((d: any) => d.owner),
});
export const ownerRange = query({
  args: { lo: v.string(), hi: v.string() },
  handler: async (ctx, { lo, hi }) => (await ctx.db.query("tasks").withIndex("by_owner", (q: any) => q.gt("owner", lo).lt("owner", hi)).collect()).map((d: any) => d.owner),
});

// probe11: generic table dump for value round-trip and limits probes
export const dumpTable = query({
  args: { table: v.string() },
  handler: async (ctx, { table }) => (await ctx.db.query(table as any).collect()).map((d: any) => { const { _id, _creationTime, ...rest } = d; return rest; }),
});
export const clearTable = mutation({
  args: { table: v.string() },
  handler: async (ctx, { table }) => { for (const d of await ctx.db.query(table as any).collect()) await ctx.db.delete(d._id); },
});

// probe13: internal functions are not callable by clients without the admin key
import { internalMutation, internalQuery } from "./_generated/server";
export const secretPing = internalQuery({ args: {}, handler: async () => "pong" });
export const secretBump = internalMutation({ args: {}, handler: async (ctx) => ctx.db.insert("items", { stock: 1 }) });
