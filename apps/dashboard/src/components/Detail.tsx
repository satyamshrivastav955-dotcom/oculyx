import { useEffect, useState } from "react";
import { type IncidentDetail, type Review, type Status, api, message } from "../api";
import { outcome, verdict } from "../wording";
import { Score } from "./Score";
import { Button, Panel, Problem } from "./ui";

function offset(seconds: number): string {
  const sign = seconds < 0 ? "−" : "+";
  return `${sign}${Math.abs(seconds).toFixed(1)} s`;
}

export function Detail({
  id,
  version,
  status,
  onChanged,
  onDeleted,
}: {
  id: string;
  version: string;
  status: Status;
  onChanged: () => void;
  onDeleted: () => void;
}) {
  const [data, setData] = useState<IncidentDetail | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => setDeleting(false), [id]);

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
      onChanged();
    } catch (e) {
      setError(message(e));
    }
  }

  async function remove() {
    try {
      await api.remove(id);
      onDeleted();
      onChanged();
    } catch (e) {
      setError(message(e));
    }
    setDeleting(false);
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
        <dd>
          {verdict(data)}
          {data.probability !== null ? (
            <div className="mt-2">
              <Score value={data.probability} reject={status.reject_below} confirm={status.confirm_from} />
            </div>
          ) : null}
        </dd>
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

      <div className="mt-5 border-t border-line pt-4 text-sm">
        {deleting ? (
          <div className="flex flex-wrap items-center gap-2">
            <span>This deletes the picture, clip and alerts. It cannot be undone.</span>
            <Button onClick={() => void remove()}>Delete for good</Button>
            <Button onClick={() => setDeleting(false)}>Keep</Button>
          </div>
        ) : (
          <Button onClick={() => setDeleting(true)}>Delete this incident</Button>
        )}
      </div>
      <Problem text={error} />
    </Panel>
  );
}
