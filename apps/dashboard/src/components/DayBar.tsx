import { useEffect, useState } from "react";
import { DAY_S, marks, spans, ticks, watchedSeconds } from "../activity";
import { type Activity, api, message } from "../api";
import { link } from "../route";
import { clock, moment, roughly } from "../wording";
import { Button, Problem } from "./ui";

const REFRESH_MS = 30_000;

/** A day as a dark strip that is lit where a camera was watched. Dark is unknown, not quiet. */
export function DayBar({ version }: { version: string }) {
  const [daysBack, setDaysBack] = useState(0);
  const [data, setData] = useState<Activity | null>(null);
  const [tip, setTip] = useState<{ left: number; text: string } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    function load() {
      const end = Date.now() / 1000 - daysBack * DAY_S;
      api.activity(end - DAY_S, end).then(
        (a) => {
          if (active) {
            setData(a);
            setError("");
          }
        },
        (e: unknown) => active && setError(message(e)),
      );
    }
    load();
    const timer = window.setInterval(load, REFRESH_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [daysBack, version]);

  if (!data) return <Problem text={error} />;

  const at = (t: number) => (100 * (t - data.start)) / (data.end - data.start);
  const watched = spans(data);
  const seconds = watchedSeconds(data);
  const hover = (left: number, text: string) => ({
    onPointerEnter: () => setTip({ left, text }),
    onPointerLeave: () => setTip(null),
    onFocus: () => setTip({ left, text }),
    onBlur: () => setTip(null),
  });

  return (
    <section aria-labelledby="day">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div>
          <h2 id="day" className="text-2xl font-bold">
            {daysBack === 0 ? "The last 24 hours" : `24 hours up to ${moment(data.end)}`}
          </h2>
          <p className="text-soft">
            {seconds > 0 ? `Watched for ${roughly(seconds)}.` : "Nothing was watched."}
            {seconds < DAY_S - 60 ? " A fall in the dark part would not be known." : ""}
          </p>
        </div>
        <div className="flex gap-2">
          <Button onClick={() => setDaysBack(daysBack + 1)}>Day before</Button>
          <Button disabled={daysBack === 0} onClick={() => setDaysBack(daysBack - 1)}>
            Day after
          </Button>
        </div>
      </div>

      <div className="relative mt-10">
        <div className="relative h-12 overflow-hidden rounded-lg bg-night">
          {watched.map((s) => (
            <button
              type="button"
              key={s.start}
              aria-label={`Watched from ${moment(s.start)} to ${moment(s.end)}`}
              className="absolute inset-y-0 min-w-1 cursor-default bg-lamp -outline-offset-4!"
              style={{ left: `${s.left}%`, width: `${s.width}%` }}
              {...hover(s.left + s.width / 2, `Watched ${clock(s.start)} to ${clock(s.end)}`)}
            />
          ))}
        </div>
        {marks(data).map((g) => {
          const what = g.dismissed ? "false alarm" : "possible fall";
          const text = `${g.ids.length} ${what}${g.ids.length === 1 ? "" : "s"}, ${clock(g.wall)}`;
          return (
            <a
              key={g.ids[0]}
              href={g.ids[0] ? link.incident(g.ids[0]) : undefined}
              aria-label={`${text}. Open`}
              className="absolute -top-4 bottom-0 flex w-6 -translate-x-1/2 flex-col items-center"
              style={{ left: `${g.left}%` }}
              {...hover(g.left, text)}
            >
              <Dot dismissed={g.dismissed} />
              <span className={`w-0.5 flex-1 ${g.dismissed ? "bg-edge" : "bg-mark"} outline-1 outline-night`} />
            </a>
          );
        })}
        {tip ? (
          <span
            role="status"
            className="pointer-events-none absolute -top-12 -translate-x-1/2 rounded-md bg-ink px-2.5 py-1 text-sm whitespace-nowrap text-page"
            style={{ left: `clamp(6rem, ${tip.left}%, 100% - 6rem)` }}
          >
            {tip.text}
          </span>
        ) : null}
      </div>
      <div className="relative mt-1 h-6 text-sm text-soft tabular-nums" aria-hidden>
        {ticks(data).map((t) => (
          <span
            key={t}
            className="absolute -translate-x-1/2"
            style={{ left: `clamp(1.25rem, ${at(t)}%, 100% - 1.25rem)` }}
          >
            {clock(t)}
          </span>
        ))}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-1 text-sm text-soft">
        <span className="flex items-center gap-2">
          <span className="h-3 w-6 rounded-sm bg-lamp" /> Watched
        </span>
        <span className="flex items-center gap-2">
          <span className="h-3 w-6 rounded-sm bg-night" /> Not watched
        </span>
        <span className="flex items-center gap-2">
          <Dot dismissed={false} /> Possible fall
        </span>
        <span className="flex items-center gap-2">
          <Dot dismissed /> False alarm
        </span>
      </div>
      {watched.length + data.incidents.length ? (
        <details className="mt-2 text-soft">
          <summary className="inline-block py-1 text-sm underline decoration-edge underline-offset-4">
            Show as a list
          </summary>
          <ul className="mt-2 max-h-60 overflow-y-auto tabular-nums">
            {watched.map((s) => (
              <li key={s.start}>
                Watched from {moment(s.start)} to {moment(s.end)}
              </li>
            ))}
            {data.incidents.map((i) => (
              <li key={i.id}>
                <a className="text-ink underline underline-offset-4" href={link.incident(i.id)}>
                  {i.dismissed ? "False alarm" : "Possible fall"} at {moment(i.wall)}
                </a>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      <Problem text={error} />
    </section>
  );
}

function Dot({ dismissed }: { dismissed: boolean }) {
  return (
    <span className={`size-3.5 shrink-0 rounded-full ${dismissed ? "border-2 border-edge bg-page" : "bg-mark"}`} />
  );
}
