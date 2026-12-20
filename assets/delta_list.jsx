// Keeps a list in the browser in sync from row-level deltas pushed by the Reflex server (`delta` JSON + `seq`),
// so a one-row change costs one row on the wire. Renders nothing; calls `onRows` with the full list.
import { useEffect, useRef } from "react";
import { applyDelta } from "./delta_apply.mjs";

export default function DeltaList({ seq, delta, onRows }) {
  const rows = useRef([]);
  const last = useRef(-1);
  const synced = useRef(false); // false until a full snapshot (reset) arrives: persisted server state may hold a stale delta
  useEffect(() => {
    if (!delta || seq === last.current) return;
    last.current = seq;
    const d = JSON.parse(delta);
    if (d.reset) synced.current = true;
    if (!synced.current) return;
    rows.current = applyDelta(rows.current, d);
    onRows && onRows(rows.current);
  }, [seq]);
  return null;
}
