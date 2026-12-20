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

export default function ConvexLive({ url, fn, args, onData, onError }) {
  const argsKey = JSON.stringify(args ?? {});
  useEffect(() => {
    if (!url || !fn) return undefined;
    const unsubscribe = clientFor(url).onUpdate(
      makeFunctionReference(fn),
      JSON.parse(argsKey),
      (result) => {
        onError && onError("");
        onData && onData(result);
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

// Browser-direct writes: `window.convexCall(url, fn, args, repeatWhile)` runs a Convex mutation from the tab (no
// Python hop). With `repeatWhile`, a truthy result re-runs it (batched deletes return `has_more`).
if (typeof window !== "undefined") {
  window.convexCall = async (url, fn, args, repeatWhile) => {
    try {
      let again = true;
      while (again) {
        const result = await clientFor(url).mutation(makeFunctionReference(fn), args ?? {});
        again = Boolean(repeatWhile && result);
      }
    } catch (error) {
      console.error("convex mutation failed", fn, error);
      window.dispatchEvent(new CustomEvent("convex-error", { detail: String(error) }));
    }
  };
}
