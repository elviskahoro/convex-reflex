import { mutation, query } from "./_generated/server";
import { v } from "convex/values";

export const insertOpt = mutation({
  args: { doc: v.any() },
  handler: async (ctx, { doc }) => ctx.db.insert("opt", doc as any),
});

export const listOpt = query({
  args: { index: v.string() },
  handler: async (ctx, { index }) => {
    const rows = await ctx.db.query("opt").withIndex(index as any).collect();
    return rows.map(({ _id, _creationTime, ...r }) => r);
  },
});

export const eqUndef = query({
  args: { field: v.string() },
  handler: async (ctx, { field }) => {
    const idx = "by_" + field;
    const rows = await ctx.db.query("opt").withIndex(idx as any, (q: any) => q.eq(field, undefined)).collect();
    return rows.map((r) => r.k);
  },
});

export const eqNull = query({
  args: { field: v.string() },
  handler: async (ctx, { field }) => {
    const idx = "by_" + field;
    const rows = await ctx.db.query("opt").withIndex(idx as any, (q: any) => q.eq(field, null)).collect();
    return rows.map((r) => r.k);
  },
});

// patch with undefined removes the field; patch with null sets null
export const patchField = mutation({
  args: { k: v.string(), field: v.string(), mode: v.string() },
  handler: async (ctx, { k, field, mode }) => {
    const row = (await ctx.db.query("opt").collect()).find((r) => r.k === k)!;
    await ctx.db.patch(row._id, { [field]: mode === "undefined" ? undefined : null } as any);
    const { _id, _creationTime, ...after } = (await ctx.db.get(row._id))!;
    return after;
  },
});

export const seedVals = mutation({
  args: {},
  handler: async (ctx) => {
    const items: [string, any][] = [
      ["str", "hello"], ["obj", { a: 1 }], ["arr", [1, 2]], ["bytes", new ArrayBuffer(2)],
      ["true", true], ["false", false], ["f64", 1.5], ["int64", 7n], ["null", null],
    ];
    for (const [k, val] of items) await ctx.db.insert("vals", { k, v: val });
    await ctx.db.insert("vals", { k: "absent" });
  },
});

export const orderVals = query({
  args: {},
  handler: async (ctx) => (await ctx.db.query("vals").withIndex("by_v").collect()).map((r) => r.k),
});

export const numEq = query({
  args: {},
  handler: async (ctx) => {
    const out: Record<string, string[]> = {};
    for (const [name, val] of [["f64_7", 7], ["int64_7", 7n], ["f64_1.5", 1.5]] as [string, any][]) {
      out[name] = (await ctx.db.query("vals").withIndex("by_v", (q: any) => q.eq("v", val)).collect()).map((r) => r.k);
    }
    return out;
  },
});

export const arrUndef = mutation({
  args: {},
  handler: async (ctx) => {
    const res: Record<string, string> = {};
    for (const [name, doc] of [["array_with_undefined", { k: "x", v: [undefined] }], ["object_undefined_field", { k: "y", v: { a: undefined } }]] as [string, any][]) {
      try { const id = await ctx.db.insert("vals", doc); res[name] = "ok: " + JSON.stringify((await ctx.db.get(id))); }
      catch (e: any) { res[name] = "error: " + String(e.message).slice(0, 200); }
    }
    return res;
  },
});

export const ownWrites = mutation({
  args: {},
  handler: async (ctx) => {
    await ctx.db.insert("opt", { k: "own", n: null });
    const seen = (await ctx.db.query("opt").withIndex("by_n", (q) => q.eq("n", null)).collect()).some((r) => r.k === "own");
    return { sawOwnInsert: seen };
  },
});

export const insertBig = mutation({
  args: { from: v.number(), count: v.number() },
  handler: async (ctx, { from, count }) => { for (let i = 0; i < count; i++) await ctx.db.insert("big", { i: from + i }); },
});
export const readBig = query({ args: {}, handler: async (ctx) => (await ctx.db.query("big").collect()).length });

export const seed3 = mutation({
  args: { table: v.string(), items: v.array(v.object({ k: v.string(), v: v.any() })) },
  handler: async (ctx, { table, items }) => { for (const it of items) await ctx.db.insert(table as any, it as any); },
});
export const order3 = query({
  args: { table: v.string() },
  handler: async (ctx, { table }) => (await ctx.db.query(table as any).withIndex("by_v").collect()).map((r: any) => r.k),
});
export const eq3 = query({
  args: { table: v.string(), val: v.any() },
  handler: async (ctx, { table, val }) =>
    (await ctx.db.query(table as any).withIndex("by_v", (q: any) => q.eq("v", val)).collect()).map((r: any) => r.k),
});

// probe12: per-transaction limits
export const deleteBig = mutation({
  args: { n: v.number() },
  handler: async (ctx, { n }) => { let k = 0; for (const d of await ctx.db.query("big").take(n)) { await ctx.db.delete(d._id); k++; } return k; },
});
export const readBigN = query({ args: { n: v.number() }, handler: async (ctx, { n }) => (await ctx.db.query("big").take(n)).length });
export const countBig = query({ args: {}, handler: async (ctx) => (await ctx.db.query("big").take(1000)).length });
