import {
  type Activity,
  type Alert,
  type Answer,
  ApiError,
  type Incident,
  type IncidentDetail,
  LISTED,
  type Review,
  type Status,
} from "./api";

export const DEMO = false;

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

export const EXAMPLES = [
  "Did anyone fall last night?",
  "Did anyone fall near a chair this week?",
  "Did the person get back up?",
  "What happened before the person fell?",
];

/** Addresses for <img> and <video>. */
export const media = {
  keyframe: (id: string) => `/api/incidents/${id}/keyframe`,
  clip: (id: string) => `/api/incidents/${id}/clip`,
};

export const api = {
  live: async (): Promise<Blob | null> => {
    const response = await fetch("/api/live.jpg");
    return response.status === 200 ? response.blob() : null;
  },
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
