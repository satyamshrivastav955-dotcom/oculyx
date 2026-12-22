import { type FormEvent, useState } from "react";
import { type Answer, api, message } from "../api";
import { Button, Panel, Problem, inputLook } from "./ui";

const EXAMPLES = [
  "Did anyone fall last night?",
  "Did anyone fall near a chair this week?",
  "Did the person get back up?",
  "What happened before the person fell?",
];

export function Ask({ onOpen }: { onOpen: (id: string) => void }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false); // the vision model may need a few seconds to search

  async function ask(text: string) {
    setQuestion(text);
    setAnswer(null);
    setError("");
    setBusy(true);
    try {
      setAnswer(await api.ask(text));
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (question.trim() && !busy) void ask(question);
  }

  return (
    <Panel title="Ask what happened">
      <form onSubmit={submit} className="flex gap-2">
        <input
          aria-label="Question"
          className={inputLook}
          value={question}
          maxLength={500}
          placeholder="How long were they on the floor?"
          onChange={(e) => setQuestion(e.target.value)}
        />
        <Button type="submit" className="shrink-0" disabled={busy || !question.trim()}>
          Ask
        </Button>
      </form>
      <p
        aria-live="polite"
        className={`text-sm leading-relaxed break-words whitespace-pre-line ${busy || answer ? "mt-3" : ""}`}
      >
        {busy ? "Looking through the saved incidents…" : answer?.text}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        {answer?.incidents.slice(0, 5).map((i) => (
          <Button key={i.id} onClick={() => onOpen(i.id)}>
            Open {i.when}
          </Button>
        ))}
        {!answer &&
          !busy &&
          EXAMPLES.map((e) => (
            <Button key={e} onClick={() => void ask(e)}>
              {e}
            </Button>
          ))}
      </div>
      <Problem text={error} />
    </Panel>
  );
}
