import type { Alert, Incident, Status } from "./api";

/** Numbers stay on one line with their units. */
export function duration(seconds: number): string {
  if (seconds < 59.95) return `${seconds.toFixed(1)}\u00a0s`;
  const whole = Math.round(seconds);
  if (whole < 3600) return `${Math.floor(whole / 60)}\u00a0min ${whole % 60}\u00a0s`;
  const minutes = Math.round(whole / 60);
  return `${Math.floor(minutes / 60)}\u00a0h ${minutes % 60}\u00a0min`;
}

/** For a glance: whole minutes, so that the text does not flicker. */
export function roughly(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 1) return "less than a minute";
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? "" : "s"}`;
  return `${Math.floor(minutes / 60)}\u00a0h ${minutes % 60}\u00a0min`;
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

/** "Today", "Yesterday" or a date. */
export function day(unix: number, now = Date.now() / 1000): string {
  const start = (t: number) => new Date(t * 1000).setHours(0, 0, 0, 0);
  const days = Math.round((start(now) - start(unix)) / 86_400_000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return new Date(unix * 1000).toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" });
}

/** What an incident is called: a person's word first, then the vision model's. */
export function label(i: Incident): string {
  if (i.review === "real") return "Real fall";
  if (i.review === "false_alarm") return "False alarm";
  if (i.verification === "rejected") return "Dismissed";
  return i.verification === "confirmed" ? "Likely fall" : "Possible fall";
}

/** The time of a live incident; the place in the video for a recording. */
export function at(i: Incident): string {
  return i.live ? clock(i.wall) : i.when;
}

export function outcome(i: Incident): { text: string; tone: "alert" | "good" } {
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
      return "The vision model agrees that it was a fall";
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
