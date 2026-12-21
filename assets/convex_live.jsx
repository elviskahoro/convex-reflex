// Browser-side Convex subscription for Reflex. Renders nothing: it opens a live query on the Convex deployment
// directly from the browser (no Python process in the data path) and hands each result to `onData`.
import { useEffect } from "react";
import { ConvexClient } from "convex/browser";
import { makeFunctionReference } from "convex/server";

const clients = new Map(); // one websocket per deployment URL per tab

// Convex asks for a token when it connects and again before the current one expires. Ours comes from the
// Reflex server's /auth/token route (WorkOS session cookie -> short-lived access token JWT). Signed out => null,
// and the client stays unauthenticated.
async function fetchToken() {
  try {
    const res = await fetch("/auth/token", { credentials: "same-origin", cache: "no-store" });
    if (!res.ok) return null;
    return (await res.json()).token ?? null;
  } catch {
    return null;
  }
}

function clientFor(url) {
  if (!clients.has(url)) {
    const client = new ConvexClient(url);
    client.setAuth(async () => fetchToken());
    clients.set(url, client);
  }
  return clients.get(url);
}

// Payload guard at the browser boundary: subscription results can carry fields the UI never renders (and
// future schema additions would silently inflate every push). For row-list results ({rows, hasMore}) keep
// only the fields pages render; everything else (counts, scalars) passes through untouched.
const ROW_FIELDS = ["_id", "_creationTime", "text", "is_completed"];
function project(result) {
  if (!result || !Array.isArray(result.rows)) return result;
  return {
    ...result,
    rows: result.rows.map((row) => {
      const out = {};
      for (const k of ROW_FIELDS) if (k in row) out[k] = row[k];
      return out;
    }),
  };
}

export default function ConvexLive({ url, fn, args, onData, onError }) {
  const argsKey = JSON.stringify(args ?? {});
  useEffect(() => {
    if (!url || !fn) return undefined;
    const unsubscribe = clientFor(url).onUpdate(
      makeFunctionReference(fn),
      JSON.parse(argsKey),
      (result) => {
        onError && onError("");
        onData && onData(project(result));
      },
      (error) => {
        console.error("convex subscription error", fn, error);
        onError && onError(String(error));
      },
    );
    return () => unsubscribe();
  }, [url, fn, argsKey]); // onData is intentionally not a dependency: it is a fresh closure every render
  // Mutation failures (dispatched by window.convexCall) surface through onError too.
  useEffect(() => {
    if (!onError) return undefined;
    const handler = (e) => onError(e.detail);
    window.addEventListener("convex-error", handler);
    return () => window.removeEventListener("convex-error", handler);
  }, []);
  return null;
}

// Optimistic updates: patch the subscribed queries' cached results locally so the UI reacts within a frame
// instead of after the Cloud round-trip (~30-45 ms). Convex rolls the patch back if the mutation rejects,
// and replaces it with the real server result on confirmation. Keyed by mutation name (the part after the
// module prefix); unknown mutations run without an optimistic patch.
const LIST = makeFunctionReference("generated:list_tasks");
const OPEN = makeFunctionReference("generated:open_count");
const DONE = makeFunctionReference("generated:done_count");

function patchList(localStore, mutate) {
  const current = localStore.getQuery(LIST, {});
  if (!current) return undefined;
  const rows = mutate([...current.rows]);
  localStore.setQuery(LIST, {}, { ...current, rows });
  return rows;
}
function bumpCount(localStore, ref, delta) {
  const current = localStore.getQuery(ref, {});
  if (typeof current === "number") localStore.setQuery(ref, {}, Math.max(0, current + delta));
}

function optimisticFor(fn) {
  const name = String(fn).split(":").pop();
  switch (name) {
    case "add_task":
      return (localStore, args) => {
        patchList(localStore, (rows) => [
          // Placeholder row: the server result (real id) replaces it on confirmation. Never call
          // follow-up mutations with this id.
          { _id: `temp:${crypto.randomUUID()}`, _creationTime: Date.now(), text: args.text, is_completed: false },
          ...rows,
        ]);
        bumpCount(localStore, OPEN, +1);
      };
    case "toggle_task":
      return (localStore, args) => {
        const rows = patchList(localStore, (rs) =>
          rs.map((r) => (r._id === args.id ? { ...r, is_completed: !r.is_completed } : r)),
        );
        const row = rows?.find((r) => r._id === args.id);
        if (row) { // row is post-flip: now-completed decrements open, increments done
          bumpCount(localStore, OPEN, row.is_completed ? -1 : +1);
          bumpCount(localStore, DONE, row.is_completed ? +1 : -1);
        }
      };
    case "remove_task":
      return (localStore, args) => {
        const current = localStore.getQuery(LIST, {});
        const row = current?.rows?.find((r) => r._id === args.id);
        patchList(localStore, (rs) => rs.filter((r) => r._id !== args.id));
        if (row) bumpCount(localStore, row.is_completed ? DONE : OPEN, -1);
      };
    case "clear_completed":
      return (localStore) => {
        const current = localStore.getQuery(LIST, {});
        const cleared = current?.rows?.filter((r) => r.is_completed).length ?? 0;
        patchList(localStore, (rs) => rs.filter((r) => !r.is_completed));
        if (cleared) bumpCount(localStore, DONE, -cleared);
      };
    default:
      return undefined;
  }
}

// Browser-direct writes: `window.convexCall(url, fn, args, repeatWhile)` runs a Convex mutation from the tab
// (no Python hop), with an optimistic patch (see above) so the UI updates immediately. With `repeatWhile`,
// a truthy result re-runs it — only for server-capped batches (the mutation returns `has_more`); keep each
// call's server-side batch as large as the cap allows rather than looping per row.
if (typeof window !== "undefined") {
  window.convexCall = async (url, fn, args, repeatWhile) => {
    try {
      const optimisticUpdate = optimisticFor(fn);
      let again = true;
      let first = true;
      while (again) {
        const callArgs = args ?? {};
        const result = await clientFor(url).mutation(makeFunctionReference(fn), callArgs, {
          // Apply the optimistic patch once; repeat batches are the same logical operation.
          optimisticUpdate: first ? optimisticUpdate : undefined,
        });
        first = false;
        again = Boolean(repeatWhile && result);
      }
    } catch (error) {
      console.error("convex mutation failed", fn, error);
      window.dispatchEvent(new CustomEvent("convex-error", { detail: String(error) }));
    }
  };
}
