/** Plays back what the real Oculyx answered while it watched acted clips (experiments/demo.py). Nothing here is
 * invented: only the times move, so that the recording happens now. Answers, reviews and deletions of a visitor
 * are kept until the page is reloaded. */
import {
  type Activity,
  type Alert,
  type Answer,
  ApiError,
  type Incident,
  type IncidentDetail,
  type Review,
  type Status,
} from "../api";
import { type Move, moveAll } from "./times";

export const DEMO = true;

interface Step {
  t: number;
  incidents: Incident[];
  alerts: Alert[];
  details: Record<string, IncidentDetail>;
}

interface Film {
  started: number;
  offset: number;
  length: number;
  statuses: { t: number; status: Status }[];
  /** Incidents from before; they do not change. */
  older: IncidentDetail[];
  steps: Step[];
  activity: Activity;
  asks: { t: number; question: string; answer: Answer }[];
}

export const EXAMPLES = [
  "Did the person get back up?",
  "What happened before the person fell?",
  "How long were they on the floor?",
  "Did anyone fall last night?",
];

const files = import.meta.glob<string>("./media/*", { query: "?url", import: "default", eager: true });
const file = (name: string) => files[`./media/${name}`] ?? "";

export const media = {
  keyframe: (id: string) => file(`${id}.jpg`),
  clip: (id: string) => file(`${id}.webm`),
};

const film: Promise<Film> = fetch(file("film.json")).then((r) => r.json() as Promise<Film>);
const now = () => Date.now() / 1000;
let started = now();
const reviews = new Map<string, Review>();
const deleted = new Set<string>();
const answered = new Map<string, number>(); // incident: when the visitor said that they respond

function latest<T extends { t: number }>(rows: T[], t: number): T {
  const row = rows.findLast((r) => r.t <= t) ?? rows[0];
  if (!row) throw new ApiError(0, "The recording is empty.");
  return row;
}

async function moment() {
  const f = await film;
  const t = now() - started;
  const step = latest(f.steps, t);
  const walls = [...step.incidents, ...f.older].map((i) => i.wall);
  const move: Move = { by: started - f.started, offset: f.offset, known: walls };
  return { f, t, step, move };
}

function reviewed<T extends Incident>(i: T): T {
  const review = reviews.get(i.id) ?? i.review;
  const dismissed = review === "false_alarm" || (review === "" && i.verification === "rejected");
  return { ...i, review, dismissed };
}

const visible = (rows: Incident[], move: Move) =>
  rows.filter((i) => !deleted.has(i.id)).map((i) => reviewed(moveAll(i, move)));

async function detail(id: string): Promise<IncidentDetail> {
  const { f, step, move } = await moment();
  const found = step.details[id] ?? f.older.find((i) => i.id === id);
  if (!found || deleted.has(id)) throw new ApiError(404, "There is no such incident. It may have been deleted.");
  return reviewed(moveAll(found, move));
}

let picture: HTMLVideoElement | null = null;
const canvas = document.createElement("canvas");

async function live(): Promise<Blob | null> {
  const { t } = await moment();
  if (!picture) {
    picture = document.createElement("video");
    picture.muted = true;
    picture.playsInline = true;
    picture.preload = "auto";
    picture.src = file("live.webm");
  }
  if (picture.readyState < 2) return null;
  // Its own clock would drift, or stop in a tab that is hidden.
  if (Math.abs(picture.currentTime - t) > 0.4) picture.currentTime = Math.min(t, picture.duration - 0.05);
  if (picture.paused && !picture.ended) void picture.play().catch(() => undefined);
  canvas.width = picture.videoWidth;
  canvas.height = picture.videoHeight;
  canvas.getContext("2d")?.drawImage(picture, 0, 0);
  return new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.85));
}

const status = async (): Promise<Status> => {
  const { f, t, move } = await moment();
  return moveAll(latest(f.statuses, t).status, move);
};

export const api = {
  live,
  status,
  incidents: async (): Promise<Incident[]> => {
    const { f, step, move } = await moment();
    return visible([...step.incidents, ...f.older], move);
  },
  incident: detail,
  review: async (id: string, review: Review): Promise<IncidentDetail> => {
    reviews.set(id, review);
    return detail(id);
  },
  remove: async (id: string): Promise<{ ok: boolean }> => {
    deleted.add(id);
    return { ok: true };
  },
  alerts: async (): Promise<Alert[]> => {
    const { step, move } = await moment();
    return step.alerts
      .filter((a) => !a.incident_id || !deleted.has(a.incident_id))
      .map((a) => ({
        ...moveAll(a, move),
        acknowledged: a.acknowledged === null ? (answered.get(a.incident_id ?? "") ?? null) : a.acknowledged + move.by,
      }));
  },
  acknowledge: async (id: number): Promise<{ ok: boolean }> => {
    const { step } = await moment();
    answered.set(step.alerts.find((a) => a.id === id)?.incident_id ?? "", now());
    return { ok: true };
  },
  testAlert: async (): Promise<{ ok: boolean }> => {
    throw new ApiError(0, "This is a demo, so there is no phone to send it to.");
  },
  activity: async (start: number, end: number): Promise<Activity> => {
    const { f, t, step, move } = await moment();
    const watched = moveAll(f.activity.watched, move)
      .map((w) => ({ ...w, end: Math.min(w.end, started + t) }))
      .filter((w) => w.start < Math.min(end, started + t) && w.end > start);
    const incidents = visible([...step.incidents, ...f.older], move).filter((i) => i.wall >= start && i.wall < end);
    return { start, end, watched, incidents };
  },
  /** The demo has one recording to watch, whatever is asked for. */
  start: async (_source: string, _vlm: boolean): Promise<Status> => {
    started = now();
    const { step } = await moment();
    const { steps } = await film;
    const before = new Set(step.incidents.map((i) => i.id));
    for (const i of steps.at(-1)?.incidents ?? [])
      if (!before.has(i.id)) for (const kept of [reviews, deleted, answered]) kept.delete(i.id);
    return status();
  },
  stop: async (): Promise<Status> => {
    started = now() - (await film).length;
    return status();
  },
  ask: async (question: string): Promise<Answer> => {
    const { f, t, move } = await moment();
    const words = (q: string) => q.toLowerCase().replace(/[^a-z ]/g, "").trim();
    const known = f.asks.filter((a) => words(a.question) === words(question));
    if (!known.length)
      return {
        text: "This demo is a recording, so it only has the answers to the questions suggested here. The real Oculyx answers your own.",
        incidents: [],
      };
    const { text, incidents } = moveAll(latest(known, t).answer, move);
    return { text, incidents: incidents.filter((i) => !deleted.has(i.id)).map(reviewed) };
  },
  login: async (_token: string): Promise<{ ok: boolean }> => ({ ok: true }),
};
