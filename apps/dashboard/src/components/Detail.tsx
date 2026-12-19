import { useEffect, useState } from "react";
import { type IncidentDetail, type Review, api, message } from "../api";
import { outcome, verdict } from "../wording";
import { Button, Panel, Problem } from "./ui";

function offset(seconds: number): string {
  const sign = seconds < 0 ? "−" : "+";
  return `${sign}${Math.abs(seconds).toFixed(1)} s`;
}

export function Detail({
  id,
  version,
  onReviewed,
}: {
  id: string;
  version: string;
  onReviewed: () => void;
}) {
  const [data, setData] = useState<IncidentDetail | null>(null);
  const [error, setError] = useState("");

  // `version` changes when the list shows a new state for this incident, so an open one stays current.
  useEffect(() => {
    let active = true;
    api.incident(id).then(
      (d) => {
        if (active) {
          setData(d);
          setError("");
        }
      },
      (e: unknown) => active && setError(message(e)),
    );
    return () => {
      active = false;
    };
  }, [id, version]);

  async function review(choice: Review) {
    try {
      setData(await api.review(id, choice));
      onReviewed();
    } catch (e) {
      setError(message(e));
    }
  }

  if (!data || data.id !== id)
    return (
      <Panel title="Incident">
        <Problem text={error} />
      </Panel>
    );

  return (
    <Panel title={`Possible fall, ${data.when}`}>
      {data.clip ? (
        <video
          key={data.id}
          src={`/api/incidents/${data.id}/clip`}
          poster={data.keyframe ? `/api/incidents/${data.id}/keyframe` : undefined}
          controls
          muted
          loop
          playsInline
          className="aspect-video w-full rounded-md bg-black"
        />
      ) : data.keyframe ? (
        <img
          src={`/api/incidents/${data.id}/keyframe`}
          alt="The moment the fall was noticed"
          className="aspect-video w-full rounded-md bg-black object-contain"
        />
      ) : (
        <p className="text-sm text-soft">
          {data.verification === "pending"
            ? "The picture and clip are being saved."
            : "No picture was saved for this incident."}
        </p>
      )}

      <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
        <dt className="text-soft">Outcome</dt>
        <dd>{outcome(data).text}</dd>
        <dt className="text-soft">Verdict</dt>
        <dd>{verdict(data)}</dd>
        <dt className="text-soft">Description</dt>
        <dd>
          {data.description ? `${data.description} (written by the model; can be wrong)` : "None"}
        </dd>
        <dt className="text-soft">Source</dt>
        <dd className="break-words">{data.source}</dd>
      </dl>

      <h3 className="mt-5 mb-2 text-sm font-semibold">Before and after</h3>
      <ol className="border-l-2 border-line text-sm">
        {data.timeline.map((t, n) => (
          <li key={`${t.ts}-${n}`} className="flex gap-3 py-1 pl-3">
            <span className="w-20 shrink-0 text-soft tabular-nums">{offset(t.offset)}</span>
            <span className={t.kind === "fall" ? "font-semibold" : ""}>{t.text}</span>
          </li>
        ))}
      </ol>

      <h3 className="mt-5 mb-2 text-sm font-semibold">Was this a real fall?</h3>
      <div className="flex flex-wrap gap-2">
        <Button aria-pressed={data.review === "real"} primary={data.review === "real"} onClick={() => void review("real")}>
          Real fall
        </Button>
        <Button
          aria-pressed={data.review === "false_alarm"}
          primary={data.review === "false_alarm"}
          onClick={() => void review("false_alarm")}
        >
          False alarm
        </Button>
        {data.review ? <Button onClick={() => void review("")}>Clear</Button> : null}
      </div>
      <Problem text={error} />
    </Panel>
  );
}
