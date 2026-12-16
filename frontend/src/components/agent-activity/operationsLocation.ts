import type { TracePreset } from "@/hooks/useActivityTraceViewModel";

export type CentralTab = "map" | "messages" | "routines";

export function readOperationsLocation(userId: string, central = false) {
  const params = new URLSearchParams(location.search);
  const tab = params.get("central");
  let period = params.get("period");
  if (!period && (tab || central)) {
    try { period = localStorage.getItem(periodKey(userId)); } catch { /* Optional preference. */ }
  }
  const preset: TracePreset = period === "1h" || period === "6h" || period === "24h" ? period : "2h";
  const anchor = Number(params.get("anchor"));
  const at = Number(params.get("at"));
  const now = Date.now();
  const validAnchor = anchor > 0 && anchor <= now ? anchor : undefined;
  const start = (validAnchor ?? now) + 60_000 - parseInt(preset) * 3_600_000;
  const cursor = at >= start && at <= Math.min((validAnchor ?? now) + 60_000, now) ? at : null;
  return {
    active: tab === "map" || tab === "messages" || tab === "routines",
    tab: (tab === "messages" || tab === "routines" ? tab : "map") as CentralTab,
    preset, cursor, anchor: cursor === null ? undefined : validAnchor,
    agent: params.get("agent"), record: params.get("record"),
  };
}

export const periodKey = (userId: string) => `forgehub:operations-period:${userId}`;

/** Keep the existing route and React Router history metadata intact. */
export function writeOperationsLocation(values: Record<string, string | number | null>) {
  const url = new URL(location.href);
  for (const [key, value] of Object.entries(values)) {
    if (value === null) url.searchParams.delete(key);
    else url.searchParams.set(key, String(value));
  }
  if (url.href !== location.href) history.replaceState(history.state, "", url);
}
