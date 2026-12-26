import { useState } from "react";
import { DEMO, type Incident, type Status, api, message } from "../api";
import type { Headline } from "../headline";
import { link } from "../route";
import { Ask, type Asked } from "./Ask";
import { DayBar } from "./DayBar";
import { IncidentRow } from "./IncidentRow";
import { Picture } from "./Picture";
import { StartForm } from "./StartForm";
import { Button, Eye, type Look, Problem } from "./ui";

const LATEST = 4;

export function NowPage({
  status: s,
  reached,
  headline,
  look,
  incidents,
  asked,
  onAsked,
  onStatus,
}: {
  status: Status;
  reached: boolean;
  headline: Headline;
  look: Look;
  incidents: Incident[];
  asked: Asked;
  onAsked: (a: Asked) => void;
  onStatus: (s: Status) => void;
}) {
  const [error, setError] = useState("");
  const idle = reached && s.state === "idle";
  const dismissed = incidents.filter((i) => i.dismissed).length;

  async function run(action: () => Promise<Status>) {
    setError("");
    try {
      onStatus(await action());
    } catch (e) {
      setError(message(e));
    }
  }

  return (
    <div className="grid gap-14">
      {/* An alarm says it already, larger. */}
      <div className={look === "alarm" ? "sr-only" : ""}>
        <h1 className="max-w-4xl text-4xl leading-[1.08] font-bold tracking-tight sm:text-5xl">{headline.title}</h1>
        <p className={`mt-3 max-w-3xl text-lg ${headline.tone === "warn" ? "text-warn" : "text-soft"}`}>
          {headline.text}
        </p>
      </div>

      <div className={`grid items-start ${look === "alarm" ? "" : "-mt-6"} gap-x-8 gap-y-10 lg:grid-cols-12`}>
        <section aria-label={idle ? "Start watching" : "Live picture"} className="min-w-0 lg:col-span-8">
          {idle && DEMO ? (
            <div className="grid aspect-video content-center justify-items-center gap-4 rounded-xl bg-night px-6 text-center text-white">
              <Eye look="off" className="size-20" />
              <p className="max-w-md">
                The recording is over. In the real Oculyx, you choose a webcam, a network camera or a video here.
              </p>
              <Button look="onAlarm" onClick={() => void run(() => api.start("", true))}>
                Play it again
              </Button>
            </div>
          ) : idle ? (
            <StartForm onChange={onStatus} problem={s.error} />
          ) : (
            <>
              <div className="grid aspect-video place-items-center overflow-hidden rounded-xl bg-night text-white">
                {!reached ? (
                  // The last picture would look as if the room were quiet.
                  <p className="px-6 text-center">No connection to Oculyx</p>
                ) : s.state === "watching" ? (
                  <Picture />
                ) : (
                  <Eye look="off" className="size-28" />
                )}
              </div>
              <div className="mt-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
                <p className="min-w-0 text-soft wrap-anywhere">
                  {s.source}
                  {reached && s.fps !== null ? `, ${Math.round(s.fps)} pictures checked per second` : ""}
                </p>
                <Button disabled={!reached || s.state === "stopping"} onClick={() => void run(api.stop)}>
                  Stop watching
                </Button>
              </div>
              <Problem text={error || s.error} />
            </>
          )}
        </section>

        <section aria-labelledby="latest" className="min-w-0 lg:col-span-4">
          <div className="flex items-baseline justify-between gap-4">
            <h2 id="latest" className="text-2xl font-bold">
              Latest
            </h2>
            {incidents.length ? (
              <a href={link.incidents} className="py-2 underline decoration-edge underline-offset-4 hover:decoration-ink">
                All incidents
              </a>
            ) : null}
          </div>
          {incidents.length ? (
            <ul className="-mx-2 mt-1 grid gap-1">
              {incidents.slice(0, LATEST).map((i) => (
                <li key={i.id}>
                  <IncidentRow incident={i} />
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-soft">
              No possible falls yet. When Oculyx notices one, its picture, a short clip and what happened next are kept
              here.
            </p>
          )}
        </section>
      </div>

      <DayBar version={[incidents[0]?.id, incidents.length, dismissed, s.state].join()} />
      <Ask asked={asked} onAsked={onAsked} />
    </div>
  );
}
