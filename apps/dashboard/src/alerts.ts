import type { Alert } from "./api";

const LOUD = new Set(["warning", "critical"]);

/** One alert per incident that still needs someone: its newest, unless that one is good news. */
export function needAttention(alerts: Alert[]): Alert[] {
  const newest = new Map<string, Alert>();
  for (const a of alerts)
    if (a.incident_id !== null && !newest.has(a.incident_id)) newest.set(a.incident_id, a);
  return [...newest.values()].filter((a) => a.acknowledged === null && LOUD.has(a.severity));
}

/** Alerts that arrived since the last look and are worth a sound. `last` is null on the first look, so
 * that opening the page does not replay old alarms. */
export function toAnnounce(alerts: Alert[], last: number | null): Alert[] {
  if (last === null) return [];
  return alerts.filter((a) => a.id > last && (LOUD.has(a.severity) || a.kind === "test"));
}
