import type { Activity } from "./api";

export const DAY_S = 86_400;
const SLOTS = 48; // markers closer than half an hour share one

export interface Span {
  left: number;
  width: number;
  start: number;
  end: number;
}

export interface Mark {
  left: number;
  ids: string[];
  wall: number;
  dismissed: boolean;
}

/** Positions are percentages of the period. Runs less than a minute apart are drawn as one span. */
export function spans(a: Activity): Span[] {
  const merged: { start: number; end: number }[] = [];
  for (const w of a.watched) {
    const last = merged.at(-1);
    if (last && w.start - last.end < 60) last.end = Math.max(last.end, w.end);
    else merged.push({ start: w.start, end: w.end });
  }
  const at = (t: number) => (100 * (t - a.start)) / (a.end - a.start);
  return merged.map((m) => ({ ...m, left: at(m.start), width: at(m.end) - at(m.start) }));
}

/** Incidents grouped so that every marker can be clicked. A group is dismissed only if all of it is. */
export function marks(a: Activity): Mark[] {
  const slots = new Map<number, Mark>();
  for (const i of a.incidents) {
    const share = (i.wall - a.start) / (a.end - a.start);
    const slot = Math.min(SLOTS - 1, Math.floor(share * SLOTS));
    const known = slots.get(slot);
    if (known) {
      known.ids.push(i.id);
      known.dismissed &&= i.dismissed;
    } else {
      slots.set(slot, { left: 100 * share, ids: [i.id], wall: i.wall, dismissed: i.dismissed });
    }
  }
  return [...slots.values()];
}

/** The real total: the short gaps that `spans` draws over are not counted. */
export function watchedSeconds(a: Activity): number {
  return a.watched.reduce((sum, w) => sum + w.end - w.start, 0);
}

/** Round clock times to label, about six hours apart. */
export function ticks(a: Activity): number[] {
  const step = 6 * 3600;
  const offset = new Date(a.start * 1000).getTimezoneOffset() * 60;
  const first = Math.ceil((a.start - offset) / step) * step + offset;
  const out: number[] = [];
  for (let t = first; t < a.end; t += step) out.push(t);
  return out;
}
