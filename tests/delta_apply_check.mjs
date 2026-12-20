import { applyDelta } from "../assets/delta_apply.mjs";
import fs from "node:fs";
const cases = JSON.parse(fs.readFileSync(0, "utf8"));
let bad = 0;
for (const c of cases) if (JSON.stringify(applyDelta(c.old, c.delta)) !== JSON.stringify(c.new)) bad++;
console.log(bad === 0 ? "ok" : `mismatch ${bad}`);
process.exit(bad ? 1 : 0);
