import { type Alert, type Problem, api, message } from "../api";
import { moment } from "../wording";
import { Button } from "./ui";

/** Falls that nobody has responded to yet, and problems that keep new ones from being noticed. */
export function Attention({
  alerts,
  problems,
  onOpen,
  onChange,
  onError,
}: {
  alerts: Alert[];
  problems: Problem[];
  onOpen: (incident: string) => void;
  onChange: () => void;
  onError: (text: string) => void;
}) {
  async function respond(a: Alert) {
    try {
      await api.acknowledge(a.id);
      onChange();
    } catch (e) {
      onError(message(e));
    }
  }
  if (alerts.length + problems.length === 0) return null;
  return (
    <div className="mb-4 grid gap-2">
      {alerts.slice(0, 3).map((a) => (
        <section
          key={a.id}
          role="alert"
          className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border-2 border-alert px-4 py-3 ${
            a.severity === "critical" ? "bg-alert text-on-alert" : "bg-panel"
          }`}
        >
          <div className="min-w-0">
            <p className="font-semibold">
              {a.title} <span className="font-normal tabular-nums">({moment(a.created)})</span>
            </p>
            <p className="text-sm">{a.body}</p>
          </div>
          <div className="flex gap-2 text-ink">
            {a.incident_id ? (
              <Button onClick={() => a.incident_id && onOpen(a.incident_id)}>Look</Button>
            ) : null}
            <Button onClick={() => void respond(a)}>I am responding</Button>
          </div>
        </section>
      ))}
      {alerts.length > 3 ? <p className="text-sm text-alert">{alerts.length - 3} more alerts below.</p> : null}
      {problems.map((p) => (
        <p
          key={p.kind}
          role="status"
          className="rounded-lg border border-warn bg-panel px-4 py-2 text-sm"
        >
          <span className="font-semibold">Falls may be missed.</span> {p.text}
        </p>
      ))}
    </div>
  );
}
