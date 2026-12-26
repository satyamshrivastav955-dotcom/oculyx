/** The demo replays a recording as if it happened now, so every time in it has to move, also inside texts.
 * `offset` is how far the recording's clock was from UTC, in seconds. */
export interface Move {
  by: number;
  offset: number;
  /** Known moments of the recording: a text says 16:58 for one of them, without its seconds. */
  known: number[];
}

const TIMES = new Set(["wall", "created", "acknowledged", "start", "end", "since"]);
const two = (n: number) => String(n).padStart(2, "0");

function date(at: Date): string {
  return `${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())}`;
}
function clock(at: Date): string {
  return `${two(at.getHours())}:${two(at.getMinutes())}`;
}
function recorded(unix: number, offset: number): string {
  return new Date((unix + offset) * 1000).toISOString().slice(11, 16);
}

export function moveText(text: string, { by, offset, known }: Move): string {
  const unix = (day: string, time: string) => Date.parse(`${day}T${time}Z`) / 1000 - offset;
  return text.replace(
    /(\d{4}-\d\d-\d\d) (\d\d:\d\d)(:\d\d)?|\b(\d\d:\d\d)\b/g,
    (all, day?: string, time?: string, seconds?: string, alone?: string) => {
      if (alone) {
        const exact = known.find((k) => recorded(k, offset) === alone);
        if (exact === undefined) return all;
        return clock(new Date((exact + by) * 1000));
      }
      if (seconds) {
        const at = new Date((unix(day ?? "", `${time}${seconds}`) + by) * 1000);
        return `${date(at)} ${clock(at)}:${two(at.getSeconds())}`;
      }
      // A round limit such as "since 2026-12-21 00:00" keeps its time and moves by whole days.
      const noon = unix(day ?? "", "12:00:00") + offset + new Date().getTimezoneOffset() * 60;
      return `${date(new Date((noon + 86_400 * Math.round(by / 86_400)) * 1000))} ${time}`;
    },
  );
}

export function moveAll<T>(value: T, move: Move, key = ""): T {
  if (typeof value === "string") return moveText(value, move) as T;
  if (typeof value === "number") return (TIMES.has(key) ? value + move.by : value) as T;
  if (Array.isArray(value)) return value.map((v) => moveAll(v, move)) as T;
  if (value && typeof value === "object")
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, moveAll(v, move, k)])) as T;
  return value;
}
