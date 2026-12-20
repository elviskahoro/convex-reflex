// Browser-side Convex subscription for Reflex. Renders nothing: it opens a live query on the Convex deployment
// directly from the browser (no Python process in the data path) and hands each result to `onData`.
import { useEffect } from "react";
import { ConvexClient } from "convex/browser";
import { makeFunctionReference } from "convex/server";

const clients = new Map(); // one websocket per deployment URL per tab

function clientFor(url) {
  if (!clients.has(url)) clients.set(url, new ConvexClient(url));
  return clients.get(url);
}

export default function ConvexLive({ url, fn, args, onData }) {
  const argsKey = JSON.stringify(args ?? {});
  useEffect(() => {
    if (!url || !fn) return undefined;
    const unsubscribe = clientFor(url).onUpdate(
      makeFunctionReference(fn),
      JSON.parse(argsKey),
      (result) => onData && onData(result),
      (error) => console.error("convex subscription error", fn, error),
    );
    return () => unsubscribe();
  }, [url, fn, argsKey]); // onData is intentionally not a dependency: it is a fresh closure every render
  return null;
}

// Browser-direct writes: `window.convexCall(url, fn, args)` runs a Convex mutation from the tab (no Python hop).
if (typeof window !== "undefined") {
  window.convexCall = (url, fn, args) =>
    clientFor(url)
      .mutation(makeFunctionReference(fn), args ?? {})
      .catch((error) => {
        console.error("convex mutation failed", fn, error);
        window.dispatchEvent(new CustomEvent("convex-error", { detail: String(error) }));
      });
}
