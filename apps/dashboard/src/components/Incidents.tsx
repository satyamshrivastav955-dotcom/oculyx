import { type Incident, LISTED } from "../api";
import { outcome, verdict } from "../wording";
import { Panel } from "./ui";

const TONE = { alert: "text-alert", good: "text-good", soft: "text-soft" };

export function Incidents({
  rows,
  selected,
  onOpen,
}: {
  rows: Incident[];
  selected: string | null;
  onOpen: (id: string) => void;
}) {
  return (
    <Panel title="Incidents">
      {rows.length === 0 ? (
        <p className="text-sm text-soft">
          No possible falls recorded yet. Start watching a camera or video to begin.
        </p>
      ) : (
        <ul className="-mx-2 max-h-96 overflow-y-auto">
          {rows.map((i) => {
            const result = outcome(i);
            const quiet = i.dismissed;
            return (
              <li key={i.id}>
                <button
                  type="button"
                  aria-current={selected === i.id}
                  onClick={() => onOpen(i.id)}
                  className={`flex w-full items-center gap-3 rounded-md border px-2 py-2 text-left text-sm ${
                    selected === i.id ? "border-accent bg-page" : "border-transparent hover:bg-page"
                  }`}
                >
                  {i.keyframe ? (
                    <img
                      src={`/api/incidents/${i.id}/keyframe`}
                      alt=""
                      loading="lazy"
                      className="h-12 w-20 shrink-0 rounded bg-black object-cover"
                    />
                  ) : (
                    <span className="h-12 w-20 shrink-0 rounded bg-line" />
                  )}
                  <span className="min-w-0">
                    <span className="block truncate font-medium tabular-nums">{i.when}</span>
                    <span className={`block ${quiet ? "text-soft" : TONE[result.tone]}`}>
                      {quiet ? "Dismissed as a false alarm" : result.text}
                    </span>
                    <span className="block text-soft">{verdict(i)}</span>
                  </span>
                </button>
              </li>
            );
          })}
          {rows.length >= LISTED ? (
            <li className="px-2 py-2 text-sm text-soft">
              Only the newest {LISTED} are listed. Look for older ones under Activity, or ask for a day.
            </li>
          ) : null}
        </ul>
      )}
    </Panel>
  );
}
