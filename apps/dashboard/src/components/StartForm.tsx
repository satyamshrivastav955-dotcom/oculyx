import { type FormEvent, useState } from "react";
import { type Status, api, message } from "../api";
import { type SourceKind, sourceText } from "../source";
import { Button, Choice, Problem, Switch, input } from "./ui";

const KINDS: [SourceKind, string][] = [
  ["webcam", "Webcam"],
  ["network", "Network camera"],
  ["file", "Video file"],
];

const FIELD: Record<SourceKind, { label: string; hint: string; placeholder: string }> = {
  webcam: {
    label: "Camera number",
    hint: "0 is the first camera of this computer. Try 1 if you have a second one.",
    placeholder: "0",
  },
  network: {
    label: "Address of the camera",
    hint: "The camera's app or manual calls it the RTSP address.",
    placeholder: "rtsp://user:password@192.168.1.20:554/stream1",
  },
  file: {
    label: "Where the video is on this computer",
    hint: "In Explorer, right-click the video and choose Copy as path, then paste it here.",
    placeholder: "C:\\Videos\\living-room.mp4",
  },
};

export function StartForm({ onChange, problem }: { onChange: (s: Status) => void; problem: string }) {
  const [kind, setKind] = useState<SourceKind>("webcam");
  const [values, setValues] = useState<Record<SourceKind, string>>({ webcam: "0", network: "", file: "" });
  const [replay, setReplay] = useState(true);
  const [vlm, setVlm] = useState(true);
  const [error, setError] = useState("");
  const field = FIELD[kind];
  const source = sourceText(kind, values[kind], replay);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      onChange(await api.start(source, vlm));
    } catch (e) {
      setError(message(e));
    }
  }

  return (
    <form onSubmit={(e) => void submit(e)} className="rounded-xl border border-line bg-raised p-5 sm:p-8">
      <Choice legend="What should Oculyx watch?" options={KINDS} value={kind} onChange={setKind} />
      <div className="mt-6">
        <label htmlFor="source" className="mb-2 block font-semibold">
          {field.label}
        </label>
        <input
          id="source"
          aria-describedby="source-hint"
          className={`${input} ${kind === "webcam" ? "max-w-24" : ""}`}
          inputMode={kind === "webcam" ? "numeric" : undefined}
          value={values[kind]}
          placeholder={field.placeholder}
          spellCheck={false}
          autoComplete="off"
          onChange={(e) => setValues({ ...values, [kind]: e.target.value })}
        />
        <p id="source-hint" className="mt-2 text-soft">
          {field.hint}
        </p>
      </div>
      <div className="mt-4 divide-y divide-line border-y border-line">
        {kind === "file" ? (
          <Switch
            label="Play it like a live camera"
            hint="At normal speed, with alerts. Off: go through it as fast as possible."
            checked={replay}
            onChange={setReplay}
          />
        ) : null}
        <Switch
          label="Look twice at each possible fall"
          hint="A second model checks the clip and describes it. Needs an NVIDIA graphics card."
          checked={vlm}
          onChange={setVlm}
        />
      </div>
      <Button look="primary" type="submit" className="mt-6" disabled={!source}>
        Start watching
      </Button>
      <Problem text={error || problem} />
    </form>
  );
}
