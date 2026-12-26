import type { Incident } from "./api";

const AFTER_S = 0.5; // `FallCandidate.clip_span`: a clip ends this long after the fall was noticed

/** Where a moment of the recording is in the saved clip, or null if the clip does not show it. */
export function clipTime(i: Pick<Incident, "ts_detect" | "clip">, ts: number, length: number): number | null {
  if (!i.clip || !Number.isFinite(length) || length <= 0) return null;
  const place = length - (i.ts_detect + AFTER_S - ts);
  return place >= 0 && place <= length ? place : null;
}
