import { type FormEvent, useState } from "react";
import { type Answer, api, message } from "../api";
import { Button, Panel, Problem, inputLook } from "./ui";

const EXAMPLES = [
  "Did anyone fall today?",
  "Did the person get back up?",
  "What happened before the person fell?",
];

export function Ask({ onOpen }: { onOpen: (id: string) => void }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [error, setError] = useState("");

  async function ask(text: string) {
    setQuestion(text);
    setError("");
    try {
      setAnswer(await api.ask(text));
    } catch (e) {
      setAnswer(null);
      setError(message(e));
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (question.trim()) void ask(question);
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
        <Button type="submit" className="shrink-0" disabled={!question.trim()}>
          Ask
        </Button>
      </form>
      {answer ? (
        <div className="mt-3" aria-live="polite">
          <p className="text-sm leading-relaxed break-words whitespace-pre-line">{answer.text}</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {answer.incidents.slice(0, 5).map((i) => (
              <Button key={i.id} onClick={() => onOpen(i.id)}>
                Open {i.when}
              </Button>
            ))}
          </div>
        </div>
      ) : (
        <div className="mt-3 flex flex-wrap gap-2">
          {EXAMPLES.map((e) => (
            <Button key={e} onClick={() => void ask(e)}>
              {e}
            </Button>
          ))}
        </div>
      )}
      <Problem text={error} />
    </Panel>
  );
}
