import type { Alert, Incident, Status } from "./api";

export function duration(seconds: number): string {
  if (seconds < 59.95) return `${seconds.toFixed(1)} s`;
  const whole = Math.round(seconds);
  if (whole < 3600) return `${Math.floor(whole / 60)} min ${whole % 60} s`;
  const minutes = Math.round(whole / 60);
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

export function clock(unix: number): string {
  const options = { hour: "2-digit", minute: "2-digit", hourCycle: "h23" } as const;
  return new Date(unix * 1000).toLocaleTimeString([], options); // 24 hours, like the server's texts
}

/** The time alone for today, otherwise with its date. */
export function moment(unix: number, now = Date.now() / 1000): string {
  const at = new Date(unix * 1000);
  const today = at.toDateString() === new Date(now * 1000).toDateString();
  return today
    ? clock(unix)
    : `${at.toLocaleDateString([], { day: "numeric", month: "short" })}, ${clock(unix)}`;
}

export function outcome(i: Incident): { text: string; tone: "alert" | "good" | "soft" } {
  if (i.outcome === "recovered" && i.outcome_ts !== null)
    return { text: `Upright again after ${duration(i.outcome_ts - i.ts_start)}`, tone: "good" };
  const down = duration(i.last_seen_ts - i.ts_start);
  if (i.outcome === "lost") return { text: `Lost from view after ${down} down`, tone: "alert" };
  return { text: `Still down when last seen (${down})`, tone: "alert" };
}

export function verdict(i: Incident): string {
  if (i.review === "real") return "You marked this as a real fall";
  if (i.review === "false_alarm") return "You marked this as a false alarm";
  switch (i.verification) {
    case "confirmed":
      return "The vision model thinks it was a fall";
    case "rejected":
      return "The vision model thinks it was not a fall";
    case "pending":
      return "Waiting for the vision model";
    case "unconfirmed":
      return `Unconfirmed: ${i.note || "no clear verdict"}`;
  }
}

export function delivery(a: Alert): string {
  switch (a.delivery) {
    case "local":
      return "Shown here only";
    case "queued":
      return a.error ? `Not delivered yet: ${a.error}. Trying again` : "On its way to your phone";
    case "sent":
      return "Sent to your phone";
    case "failed":
      return `Did not reach your phone: ${a.error}`;
  }
}

export function visionModel(s: Status): string {
  switch (s.vision) {
    case "off":
      return "Turned off in the settings";
    case "not loaded":
      return "Loads when watching starts";
    case "loading":
      return "Loading";
    case "ready":
      return "Ready";
    default:
      return "Could not be loaded. Falls stay unconfirmed, and are still alerted";
  }
}
