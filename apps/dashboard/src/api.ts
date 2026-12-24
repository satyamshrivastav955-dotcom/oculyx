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

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "X-Oculyx": "1" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Oculyx is not responding. Is it still running in the terminal?");
  }
  if (!response.ok) {
    const problem: unknown = await response.json().catch(() => null);
    const detail =
      problem && typeof problem === "object" && "detail" in problem ? problem.detail : null;
    throw new ApiError(
      response.status,
      typeof detail === "string" ? detail : `Request failed (${response.status})`,
    );
  }
  return (await response.json()) as T;
}

/** How many incidents the list shows. Older ones are found by a question or in the activity strip. */
export const LISTED = 100;

export const api = {
  status: () => call<Status>("status"),
  incidents: () => call<Incident[]>(`incidents?limit=${LISTED}`),
  incident: (id: string) => call<IncidentDetail>(`incidents/${id}`),
  review: (id: string, review: Review) =>
    call<IncidentDetail>(`incidents/${id}/review`, "PUT", { review }),
  remove: (id: string) => call<{ ok: boolean }>(`incidents/${id}`, "DELETE"),
  alerts: () => call<Alert[]>("alerts"),
  acknowledge: (id: number) => call<{ ok: boolean }>(`alerts/${id}/acknowledge`, "POST"),
  testAlert: () => call<{ ok: boolean }>("alerts/test", "POST"),
  activity: (start: number, end: number) => call<Activity>(`activity?start=${start}&end=${end}`),
  start: (source: string, vlm: boolean) => call<Status>("monitor", "POST", { source, vlm }),
  stop: () => call<Status>("monitor", "DELETE"),
  ask: (question: string) => call<Answer>("ask", "POST", { question }),
  login: (token: string) => call<{ ok: boolean }>("login", "POST", { token }),
};

export function message(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong";
}
