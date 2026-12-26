import { type FormEvent, useState } from "react";
import { type Answer, EXAMPLES, api, message } from "../api";
import { IncidentRow } from "./IncidentRow";
import { Button, Problem, input } from "./ui";

const SHOWN = 20; // as many as the answer names

export interface Asked {
  question: string;
  answer: Answer | null;
}

/** The answer names each incident on a line of its own; here they are shown as cards instead. */
function withoutIncidents(a: Answer): string {
  return a.incidents.length ? a.text.replace(/^- .*$\n?/gm, "").trim() : a.text;
}

/** `asked` is kept by the page around it, so that the answer is still there after looking at an incident. */
export function Ask({ asked, onAsked }: { asked: Asked; onAsked: (a: Asked) => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false); // the vision model may need a few seconds to search

  async function ask(question: string) {
    onAsked({ question, answer: null });
    setError("");
    setBusy(true);
    try {
      onAsked({ question, answer: await api.ask(question) });
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (asked.question.trim() && !busy) void ask(asked.question);
  }

  return (
    <section aria-labelledby="ask">
      <h2 id="ask" className="text-2xl font-bold">
        Ask what happened
      </h2>
      <form onSubmit={submit} className="mt-3 flex max-w-3xl gap-2">
        <input
          aria-label="Question"
          className={input}
          value={asked.question}
          maxLength={500}
          placeholder="How long were they on the floor?"
          onChange={(e) => onAsked({ ...asked, question: e.target.value })}
        />
        <Button look="primary" type="submit" className="shrink-0" disabled={busy || !asked.question.trim()}>
          Ask
        </Button>
      </form>
      <div className="mt-2 flex flex-wrap gap-x-6">
        {EXAMPLES.map((e) => (
          <Button key={e} look="quiet" className="font-normal!" disabled={busy} onClick={() => void ask(e)}>
            {e}
          </Button>
        ))}
      </div>
      <p aria-live="polite" className="mt-4 max-w-3xl text-lg wrap-anywhere whitespace-pre-line empty:hidden">
        {busy ? "Looking through the saved incidents…" : asked.answer && withoutIncidents(asked.answer)}
      </p>
      {asked.answer?.incidents.length ? (
        <ul className="-mx-2 mt-2 grid max-w-5xl gap-1 sm:grid-cols-2">
          {asked.answer.incidents.slice(0, SHOWN).map((i) => (
            <li key={i.id}>
              <IncidentRow incident={i} described />
            </li>
          ))}
        </ul>
      ) : null}
      <Problem text={error} />
    </section>
  );
}
