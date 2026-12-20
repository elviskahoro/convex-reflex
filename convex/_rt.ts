// Runtime helpers for generated programs (emitted by core/emit.mojo). Implements Convex value order
// (verified in PROBE-RESULTS.md) and the evaluator's operator semantics.
const RANK = (x: any): number => {
  if (x === undefined) return 0;
  if (x === null) return 1;
  if (typeof x === "bigint") return 2;
  if (typeof x === "number") return 3;
  if (typeof x === "boolean") return 4;
  if (typeof x === "string") return 5;
  if (x instanceof ArrayBuffer) return 6;
  if (Array.isArray(x)) return 7;
  return 8;
};
const utf8 = (s: string) => new TextEncoder().encode(s);
const cmpBytes = (a: Uint8Array, b: Uint8Array) => {
  const n = Math.min(a.length, b.length);
  for (let i = 0; i < n; i++) if (a[i] !== b[i]) return a[i] < b[i] ? -1 : 1;
  return a.length === b.length ? 0 : a.length < b.length ? -1 : 1;
};
const cmpNum = (a: number, b: number) => {
  if (Number.isNaN(a) || Number.isNaN(b)) return Number.isNaN(a) ? (Number.isNaN(b) ? 0 : 1) : -1;
  if (a === b) return a === 0 ? (Object.is(a, b) ? 0 : Object.is(a, -0) ? -1 : 1) : 0;
  return a < b ? -1 : 1;
};
/** Date.now() is fixed for the whole function execution in Convex, so repeated calls agree. */
export const now = () => Date.now();

export function cmp(a: any, b: any): number {
  const ra = RANK(a), rb = RANK(b);
  if (ra !== rb) return ra < rb ? -1 : 1;
  switch (ra) {
    case 0: case 1: return 0;
    case 2: return a === b ? 0 : a < b ? -1 : 1;
    case 3: return cmpNum(a, b);
    case 4: return a === b ? 0 : a ? 1 : -1;
    case 5: return cmpBytes(utf8(a), utf8(b));
    case 6: return cmpBytes(new Uint8Array(a), new Uint8Array(b));
    case 7: {
      const n = Math.min(a.length, b.length);
      for (let i = 0; i < n; i++) { const c = cmp(a[i], b[i]); if (c) return c; }
      return a.length === b.length ? 0 : a.length < b.length ? -1 : 1;
    }
    default: {
      const ea = Object.keys(a).filter((k) => a[k] !== undefined).sort((x, y) => cmpBytes(utf8(x), utf8(y)));
      const eb = Object.keys(b).filter((k) => b[k] !== undefined).sort((x, y) => cmpBytes(utf8(x), utf8(y)));
      const n = Math.min(ea.length, eb.length);
      for (let i = 0; i < n; i++) {
        let c = cmpBytes(utf8(ea[i]), utf8(eb[i])); if (c) return c;
        c = cmp(a[ea[i]], b[eb[i]]); if (c) return c;
      }
      return ea.length === eb.length ? 0 : ea.length < eb.length ? -1 : 1;
    }
  }
}
export const num = (x: any): number => { if (typeof x !== "number") throw new Error("type: expected number"); return x; };
export const bool = (x: any): boolean => { if (typeof x !== "boolean") throw new Error("type: expected bool"); return x; };
export const str = (x: any): string => { if (typeof x !== "string") throw new Error("type: concat expects strings"); return x; };
export const min = (a: number, b: number) => (a < b ? a : b);
export const max = (a: number, b: number) => (a > b ? a : b);
export const lower = (s: string): string => s.replace(/[A-Z]/g, (c) => String.fromCharCode(c.charCodeAt(0) + 32));
export const upper = (s: string): string => s.replace(/[a-z]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 32));
export const doc = (d: any) => { if (d === undefined || d === null) throw new Error("runtime: missing document"); return d; };
export function rows(found: any[], take: number): any[] & { __more?: boolean } {
  const out: any = found.slice(0, take);
  out.__more = found.length > take;
  return out;
}
export const out = (x: any) => (x === undefined ? null : x);
// Program results: a returned read becomes {rows, hasMore}; undefined becomes null.
export const ret = (x: any) => (Array.isArray(x) ? { rows: [...x], hasMore: (x as any).__more === true } : out(x));
