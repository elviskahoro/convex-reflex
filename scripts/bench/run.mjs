// Latency of the Convex JS client (the browser-direct path) against CONVEX_URL: mutation round trip and
// mutation -> subscription-update latency. Function names via env (defaults: the scratch bench project).
import { ConvexClient } from "convex/browser";
const url = process.env.CONVEX_URL, N = +(process.env.N || 200);
const F = { add: process.env.FN_ADD || "bench:add", toggle: process.env.FN_TOGGLE || "bench:toggle", remove: process.env.FN_REMOVE || "", list: process.env.FN_LIST || "bench:list" };
const c = new ConvexClient(url);
if (process.env.ADMIN_KEY) c.client.setAdminAuth(process.env.ADMIN_KEY, { subject: "bench", issuer: "https://bench", tokenIdentifier: "https://bench|bench" });
const pct = (a, p) => a.slice().sort((x, y) => x - y)[Math.floor((a.length - 1) * p)].toFixed(1);
const report = (name, a) => console.log(`${("js  " + name).padEnd(30)} p50=${pct(a, .5)}ms p95=${pct(a, .95)}ms n=${a.length}`);
const now = () => performance.now();
let waiter = null;
c.onUpdate(F.list, {}, () => waiter?.());
await new Promise((r) => (waiter = r));
const mut = [], sub = [], ids = [];
for (let i = 0; i < 10; i++) ids.push(await c.mutation(F.add, { text: "warm" }));
for (let i = 0; i < N; i++) {
  const t0 = now();
  const id = await c.mutation(F.add, { text: "x" + i });
  mut.push(now() - t0); ids.push(id);
  const t1 = now();
  const seen = new Promise((r) => (waiter = r));
  await c.mutation(F.toggle, { id });
  await seen;
  sub.push(now() - t1);
}
report("mutation round trip", mut);
report("mutation + sub update", sub);
if (F.remove) for (const id of ids) await c.mutation(F.remove, { id });
await c.close();
