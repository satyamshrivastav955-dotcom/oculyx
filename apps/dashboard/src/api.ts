export type Review = "" | "real" | "false_alarm";

export interface Status {
  state: "idle" | "loading" | "watching" | "stopping";
  source: string;
  vlm: boolean;
  error: string;
  watched_s?: number;
  frames?: number;
  frame_ms_p50?: number;
  frame_ms_p95?: number;
  ram_used_mb: number;
  ram_total_mb: number;
  gpu_used_mb?: number;
  gpu_total_mb?: number;
}

export interface Incident {
  id: string;
  person: number;
  ts_start: number;
  outcome: "down" | "recovered" | "lost";
  outcome_ts: number | null;
  last_seen_ts: number;
  verification: "pending" | "confirmed" | "rejected" | "unconfirmed";
  rule_score: number;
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

export const api = {
  status: () => call<Status>("status"),
  incidents: () => call<Incident[]>("incidents"),
  incident: (id: string) => call<IncidentDetail>(`incidents/${id}`),
  review: (id: string, review: Review) =>
    call<IncidentDetail>(`incidents/${id}/review`, "PUT", { review }),
  start: (source: string, vlm: boolean) => call<Status>("monitor", "POST", { source, vlm }),
  stop: () => call<Status>("monitor", "DELETE"),
  ask: (question: string) => call<Answer>("ask", "POST", { question }),
  login: (token: string) => call<{ ok: boolean }>("login", "POST", { token }),
};

export function message(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong";
}
