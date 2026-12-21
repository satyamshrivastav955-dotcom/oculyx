import { useEffect, useState } from "react";
import { DAY_S, marks, spans, ticks, watchedSeconds } from "../activity";
import { type Activity, api, message } from "../api";
import { clock, duration, moment } from "../wording";
import { Button, Panel, Problem } from "./ui";

const REFRESH_MS = 30_000;

/** When the camera was being watched. Everything else is unknown, not quiet. */
export function ActivityStrip({ version, onOpen }: { version: string; onOpen: (id: string) => void }) {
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

  if (!data)
    return (
      <Panel title="Activity">
        <Problem text={error} />
      </Panel>
    );

  const at = (t: number) => (100 * (t - data.start)) / (data.end - data.start);
  const watched = spans(data);
  const groups = marks(data);
  const falls = data.incidents.filter((i) => !i.dismissed).length;
  const seconds = watchedSeconds(data);
  const show = (left: number, text: string) => () => setTip({ left, text });
  const hide = () => setTip(null);

  return (
    <Panel title="Activity">
      <p className="text-sm">
        {seconds > 0 ? `Watched for ${duration(seconds)}` : "Nothing was watched"}
        {daysBack === 0 ? " in the last 24 hours" : ` in the 24 hours before ${moment(data.end)}`}
        {seconds > 0 ? `, ${falls} possible fall${falls === 1 ? "" : "s"}.` : "."}
        {seconds < DAY_S - 60 ? " A fall outside the watched time would not be known." : ""}
      </p>

      <div className="relative mt-8 h-6" onPointerLeave={hide}>
        <div className="absolute inset-x-0 top-1/2 h-px bg-line" />
        {watched.map((s) => (
          <button
            type="button"
            key={s.start}
            aria-label={`Watched from ${moment(s.start)} to ${moment(s.end)}`}
            className="absolute top-1.5 h-3 min-w-0.5 rounded-sm bg-watched"
            style={{ left: `${s.left}%`, width: `${s.width}%` }}
            onPointerEnter={show(s.left + s.width / 2, `Watched ${clock(s.start)} to ${clock(s.end)}`)}
            onFocus={show(s.left + s.width / 2, `Watched ${clock(s.start)} to ${clock(s.end)}`)}
            onBlur={hide}
          />
        ))}
        {groups.map((g) => {
          const what = `${g.ids.length} ${g.dismissed ? "false alarm" : "possible fall"}${g.ids.length === 1 ? "" : "s"}`;
          const text = `${what}, ${clock(g.wall)}`;
          return (
            <button
              type="button"
              key={g.ids[0]}
              aria-label={`${text}. Open`}
              className="absolute top-0 grid size-6 -translate-x-1/2 place-items-center"
              style={{ left: `${g.left}%` }}
              onClick={() => g.ids[0] && onOpen(g.ids[0])}
              onPointerEnter={show(g.left, text)}
              onFocus={show(g.left, text)}
              onBlur={hide}
            >
              <span
                className={`size-3.5 rounded-full border-2 border-panel ${g.dismissed ? "bg-soft" : "bg-mark"}`}
              />
            </button>
          );
        })}
        {tip ? (
          <span
            role="status"
            className="pointer-events-none absolute -top-7 rounded border border-line bg-page px-2 py-0.5 text-xs whitespace-nowrap"
            style={{ left: `${Math.min(Math.max(tip.left, 12), 88)}%`, transform: "translateX(-50%)" }}
          >
            {tip.text}
          </span>
        ) : null}
      </div>
      <div className="relative h-5 text-xs text-soft tabular-nums" aria-hidden>
        {ticks(data).map((t) => (
          <span
            key={t}
            className="absolute -translate-x-1/2 whitespace-nowrap"
            style={{ left: `${Math.min(Math.max(at(t), 6), 94)}%` }}
          >
            {clock(t)}
          </span>
        ))}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-soft">
        <span className="flex items-center gap-1.5">
          <span className="h-3 w-5 rounded-sm bg-watched" /> Watched
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-full bg-mark" /> Possible fall
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-full bg-soft" /> False alarm
        </span>
        <span className="ml-auto flex gap-2">
          <Button onClick={() => setDaysBack(daysBack + 1)}>Day before</Button>
          <Button disabled={daysBack === 0} onClick={() => setDaysBack(daysBack - 1)}>
            Day after
          </Button>
        </span>
      </div>
      {watched.length + data.incidents.length ? (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-soft">Show as a list</summary>
          <ul className="mt-2 max-h-60 overflow-y-auto tabular-nums">
            {watched.map((s) => (
              <li key={s.start}>
                Watched from {moment(s.start)} to {moment(s.end)}
              </li>
            ))}
            {data.incidents.map((i) => (
              <li key={i.id}>
                <button type="button" className="min-h-6 text-accent underline" onClick={() => onOpen(i.id)}>
                  {i.dismissed ? "False alarm" : "Possible fall"} at {moment(i.wall)}
                </button>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      <Problem text={error} />
    </Panel>
  );
}
