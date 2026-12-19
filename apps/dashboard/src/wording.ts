import type { Incident } from "./api";

export function duration(seconds: number): string {
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)} min ${whole % 60} s`;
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
      return "The vision model agreed it was a fall";
    case "rejected":
      return "The vision model judged it was not a fall";
    case "pending":
      return "Waiting for the vision model";
    case "unconfirmed":
      return `Unconfirmed: ${i.note || "no clear verdict"}`;
  }
}

export function dismissed(i: Incident): boolean {
  return i.review ? i.review === "false_alarm" : i.verification === "rejected";
}
