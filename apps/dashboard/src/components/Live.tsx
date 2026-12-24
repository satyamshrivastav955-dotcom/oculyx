import { type FormEvent, useEffect, useState } from "react";
import { type Status, api, message } from "../api";
import { Button, Panel, Problem, inputLook } from "./ui";

const LIVE_INTERVAL_MS = 200;

function LivePicture() {
  const [url, setUrl] = useState("");
  useEffect(() => {
    let active = true;
    let timer = 0;
    let current = "";
    async function next() {
      try {
        const response = await fetch("/api/live.jpg");
        if (active && response.status === 200) {
          const fresh = URL.createObjectURL(await response.blob());
          if (current) URL.revokeObjectURL(current);
          current = fresh;
          if (active) setUrl(fresh);
        }
      } catch {
        // The status request reports a lost connection; the picture just waits.
      }
      if (active) timer = window.setTimeout(next, LIVE_INTERVAL_MS);
    }
    void next();
    return () => {
      active = false;
      window.clearTimeout(timer);
      if (current) URL.revokeObjectURL(current);
    };
  }, []);
  return url ? (
    <img src={url} alt="Live view with a box around each person" className="h-full w-full object-contain" />
  ) : null;
}

const IDLE_TEXT: Record<Status["state"], string> = {
  idle: "Nothing is being watched",
  loading: "Loading the models. This takes about half a minute, and longer the first time.",
  connecting: "Connecting",
  watching: "",
  reconnecting: "Trying to reach the camera again",
  stopping: "Stopping. An incident that is being checked is finished first.",
};

export function Live({
  status,
  reached,
  onChange,
}: {
  status: Status;
  reached: boolean;
  onChange: (s: Status) => void;
}) {
  const [source, setSource] = useState("0");
  const [vlm, setVlm] = useState(true);
  const [error, setError] = useState("");
  const busy = status.state !== "idle";

  async function run(action: () => Promise<Status>) {
    setError("");
    try {
      onChange(await action());
    } catch (e) {
      setError(message(e));
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    void run(() => api.start(source, vlm));
  }

  return (
    <Panel title={status.state === "watching" ? `Watching ${status.source}` : "Live view"}>
      <div className="grid aspect-video place-items-center overflow-hidden rounded-md bg-black text-sm text-white">
        {!reached ? (
          // The last picture would look as if the room were quiet.
          <p className="px-6 text-center">No connection to Oculyx. Perhaps nothing is being watched.</p>
        ) : status.state === "watching" ? (
          <LivePicture />
        ) : (
          <p className="px-6 text-center">{IDLE_TEXT[status.state]}</p>
        )}
      </div>
      {busy ? (
        <Button className="mt-3" disabled={status.state === "stopping"} onClick={() => void run(api.stop)}>
          Stop watching
        </Button>
      ) : (
        <form onSubmit={submit} className="mt-3">
          <label htmlFor="source" className="mb-1 block text-sm">
            Webcam number, rtsp:// address or video file. Put replay: before a file to play it as a camera
          </label>
          <div className="flex gap-2">
            <input
              id="source"
              className={inputLook}
              value={source}
              spellCheck={false}
              onChange={(e) => setSource(e.target.value)}
            />
            <Button primary type="submit" className="shrink-0" disabled={!source.trim()}>
              Start watching
            </Button>
          </div>
          <label className="mt-3 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={vlm} onChange={(e) => setVlm(e.target.checked)} />
            Check each fall with the vision model
          </label>
        </form>
      )}
      <Problem text={error || status.error} />
    </Panel>
  );
}
