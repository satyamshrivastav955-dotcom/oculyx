// Everything the pages need to know about the server: the shapes here, the requests in `backend.ts`.
// The online demo is the same build with `demo/backend.ts` in its place (vite.config.ts).
export { DEMO, EXAMPLES, api, media } from "./backend";

export type Review = "" | "real" | "false_alarm";

export interface Problem {
  kind: string;
  text: string;
  since: number;
}

export interface Status {
  state: "idle" | "loading" | "connecting" | "watching" | "reconnecting" | "stopping";
  source: string;
  vlm: boolean;
  error: string;
  problems: Problem[];
  vision: string;
  push: string;
  confirm_from: number;
  reject_below: number;
  watched_s: number | null;
  frames: number | null;
  fps: number | null;
  frame_ms_p50: number | null;
  frame_ms_p95: number | null;
  ram_used_mb: number | null;
  ram_total_mb: number | null;
  gpu_used_mb: number | null;
  gpu_total_mb: number | null;
}

export interface Incident {
  id: string;
  person: number;
  wall: number;
  ts_start: number;
  ts_detect: number;
  outcome: "down" | "recovered" | "lost";
  outcome_ts: number | null;
  last_seen_ts: number;
  verification: "pending" | "confirmed" | "rejected" | "unconfirmed";
  probability: number | null;
  dismissed: boolean;
  description: string;
  note: string;
  review: Review;
  source: string;
  live: boolean;
  when: string;
  keyframe: boolean;
  clip: boolean;
}

export interface TimelineEntry {
  ts: number;
  offset: number;
  when: string;
  kind: string;
  text: string;
}

export interface IncidentDetail extends Incident {
  timeline: TimelineEntry[];
}

export interface Answer {
  text: string;
  incidents: Incident[];
}

export interface Alert {
  id: number;
  incident_id: string | null;
  kind: string;
  severity: "info" | "notice" | "warning" | "critical";
  title: string;
  body: string;
  created: number;
  delivery: "local" | "queued" | "sent" | "failed";
  error: string;
  acknowledged: number | null;
}

export interface Activity {
  start: number;
  end: number;
  watched: { start: number; end: number; source: string }[];
  incidents: { id: string; wall: number; dismissed: boolean }[];
}

/** How many incidents the list shows. Older ones are found by a question or in the day bar. */
export const LISTED = 100;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export function message(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong";
}
