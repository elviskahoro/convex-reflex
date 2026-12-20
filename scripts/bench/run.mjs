// Latency of the production browser path (Convex JS client) against CONVEX_URL: mutation round trip and
// mutation -> subscription-update latency. Prints p50/p95 in ms.
import { ConvexClient } from "convex/browser";
const url = process.env.CONVEX_URL, N = +(process.env.N || 200);
const c = new ConvexClient(url);
const pct = (a, p) => a.slice().sort((x, y) => x - y)[Math.floor((a.length - 1) * p)].toFixed(1);
const report = (name, a) => console.log(`${name.padEnd(28)} p50=${pct(a, .5)}ms p95=${pct(a, .95)}ms n=${a.length}`);
const now = () => performance.now();
let waiter = null, last = 0;
c.onUpdate("bench:list", {}, (rows) => { last = rows.length; waiter?.(); });
await new Promise((r) => (waiter = r));
const mut = [], sub = [], q = [];
for (let i = 0; i < 20; i++) await c.mutation("bench:add", { text: "warm" });
for (let i = 0; i < N; i++) {
  const t0 = now();
  const id = await c.mutation("bench:add", { text: "x" + i });
  mut.push(now() - t0);
  const t1 = now();
  const seen = new Promise((r) => (waiter = r));
  await c.mutation("bench:toggle", { id });
  await seen; // next push after the write
  sub.push(now() - t1);
}
for (let i = 0; i < N; i++) { const t = now(); await c.query("bench:list", { n: 1 + (i % 90) }); q.push(now() - t); }
report("mutation round trip", mut);
report("mutation + sub update", sub);
report("one-shot query", q);
await c.close();
