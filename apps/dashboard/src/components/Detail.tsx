import { useEffect, useRef, useState } from "react";
import { type IncidentDetail, type Review, type Status, api, media, message } from "../api";
import { clipTime } from "../clip";
import { label, moment, outcome, verdict } from "../wording";
import { Score } from "./Score";
import { Button, Problem } from "./ui";

function offset(seconds: number): string {
  if (Math.abs(seconds) < 0.05) return "0 s";
  return `${seconds < 0 ? "−" : "+"}${Math.abs(seconds).toFixed(1)}\u00a0s`;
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
  const video = useRef<HTMLVideoElement>(null);
  const [length, setLength] = useState(0);
  const [played, setPlayed] = useState<number | null>(null);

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
      setDeleting(false);
    }
  }

  function seek(seconds: number) {
    if (!video.current) return;
    video.current.currentTime = seconds;
    void video.current.play();
  }

  if (!data) return <Problem text={error} />;

  const result = outcome(data);
  const places = data.timeline.map((t) => clipTime(data, t.ts, length));
  const current = played === null ? -1 : places.findLastIndex((p) => p !== null && p <= played + 0.05);

  return (
    <article>
      <header className="mb-4">
        <h2 className="text-3xl font-bold tracking-tight">
          {label(data)}, {data.live ? moment(data.wall) : data.when}
        </h2>
        <p className={`text-lg ${data.dismissed ? "text-soft" : result.tone === "good" ? "text-good" : "text-alert"}`}>{data.dismissed ? "Not counted as a fall" : result.text}</p>
      </header>

      {data.clip ? (
        <video
          ref={video}
          src={media.clip(data.id)}
          poster={data.keyframe ? media.keyframe(data.id) : undefined}
          controls
          muted
          playsInline
          onLoadedMetadata={(e) => setLength(e.currentTarget.duration)}
          onTimeUpdate={(e) => setPlayed(e.currentTarget.currentTime)}
          className="aspect-video w-full rounded-xl bg-night"
        />
      ) : data.keyframe ? (
        <img
          src={media.keyframe(data.id)}
          alt="The moment the fall was noticed"
          className="aspect-video w-full rounded-xl bg-night object-contain"
        />
      ) : (
        <p className="grid aspect-video place-items-center rounded-xl bg-night px-6 text-center text-white">
          {data.verification === "pending"
            ? "The picture and clip are being saved."
            : "No picture was saved for this incident."}
        </p>
      )}

      <div className="mt-8 grid gap-x-10 gap-y-10 md:grid-cols-2">
        <section>
          <h3 className="text-xl font-bold">What happened</h3>
          {data.description ? (
            <p className="mt-2">
              {data.description}{" "}
              <span className="text-soft">(Written by the vision model; it can be wrong.)</span>
            </p>
          ) : null}
          <ol className="mt-4 border-t border-line">
            {data.timeline.map((t, n) => {
              const place = places[n] ?? null;
              const row = (
                <>
                  <span className="w-18 shrink-0 text-soft tabular-nums">{offset(t.offset)}</span>
                  <span className={t.kind === "fall" ? "font-semibold" : ""}>{t.text}</span>
                </>
              );
              return (
                <li key={`${t.ts}-${n}`} className="border-b border-line">
                  {place === null ? (
                    <span className="flex px-2 py-2">{row}</span>
                  ) : (
                    <button
                      type="button"
                      aria-current={n === current || undefined}
                      title="Play the clip from here"
                      onClick={() => seek(place)}
                      className={`flex w-full px-2 py-2 text-left hover:bg-raised ${n === current ? "bg-raised shadow-[inset_3px_0_0_var(--ink)]" : ""}`}
                    >
                      {row}
                    </button>
                  )}
                </li>
              );
            })}
          </ol>
          {places.some((p) => p !== null) ? (
            <p className="mt-2 text-sm text-soft">Seconds from the start of the fall. Choose a line to see it in the clip.</p>
          ) : null}
        </section>

        <div className="grid content-start gap-10">
          <section>
            <h3 className="text-xl font-bold">Was it a real fall?</h3>
            <p className="mt-2">{verdict(data)}.</p>
            {data.probability !== null ? (
              <Score value={data.probability} reject={status.reject_below} confirm={status.confirm_from} />
            ) : null}
            <div className="mt-5 flex flex-wrap gap-2">
              <Button
                look={data.review === "real" ? "primary" : "plain"}
                aria-pressed={data.review === "real"}
                onClick={() => void review(data.review === "real" ? "" : "real")}
              >
                Real fall
              </Button>
              <Button
                look={data.review === "false_alarm" ? "primary" : "plain"}
                aria-pressed={data.review === "false_alarm"}
                onClick={() => void review(data.review === "false_alarm" ? "" : "false_alarm")}
              >
                False alarm
              </Button>
            </div>
            <p className="mt-2 text-sm text-soft">Your word counts more than the model's. Press again to take it back.</p>
          </section>
          <section>
            <h3 className="text-xl font-bold">Where it came from</h3>
            <p className="mt-2 wrap-anywhere">{data.source}</p>
            {deleting ? (
              <div className="mt-4">
                <p>This deletes the picture, clip and alerts. It cannot be undone.</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button look="primary" onClick={() => void remove()}>
                    Delete for good
                  </Button>
                  <Button onClick={() => setDeleting(false)}>Keep</Button>
                </div>
              </div>
            ) : (
              <Button look="quiet" className="mt-2" onClick={() => setDeleting(true)}>
                Delete this incident
              </Button>
            )}
          </section>
        </div>
      </div>
      <Problem text={error} />
    </article>
  );
}
