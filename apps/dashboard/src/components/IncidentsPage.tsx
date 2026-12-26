import { useState } from "react";
import { type Incident, LISTED, type Status } from "../api";
import { link } from "../route";
import { day } from "../wording";
import { Detail } from "./Detail";
import { IncidentRow } from "./IncidentRow";
import { Choice } from "./ui";

type Filter = "all" | "falls" | "dismissed";

/** A list and one incident. On a narrow screen only one of the two is shown. */
export function IncidentsPage({
  id,
  incidents,
  status,
  onChanged,
}: {
  id: string | null;
  incidents: Incident[];
  status: Status;
  onChanged: () => void;
}) {
  const [filter, setFilter] = useState<Filter>("all");
  const shown = incidents.filter((i) => filter === "all" || i.dismissed === (filter === "dismissed"));
  // The chosen one may be older than the list, or deleted: `Detail` asks for it and says so.
  const selected = id ?? shown[0]?.id ?? null;
  const row = incidents.find((i) => i.id === selected);
  const version = row
    ? [row.outcome, row.outcome_ts, row.verification, row.description, row.review, row.keyframe, row.clip].join()
    : "";
  const days = new Map<string, Incident[]>();
  for (const i of shown) days.set(day(i.wall), [...(days.get(day(i.wall)) ?? []), i]);

  if (!incidents.length && !id)
    return (
      <div>
        <h1 className="text-4xl font-bold tracking-tight">Incidents</h1>
        <p className="mt-3 max-w-xl text-lg text-soft">
          No possible falls yet. When Oculyx notices one, its picture, a short clip and what happened next are kept here.
        </p>
      </div>
    );

  return (
    <div className="grid items-start gap-x-10 gap-y-8 lg:grid-cols-12">
      <div className={`min-w-0 lg:col-span-4 ${id ? "max-lg:hidden" : ""}`}>
        <h1 className="mb-4 text-4xl font-bold tracking-tight">Incidents</h1>
        <Choice<Filter>
          legend="Show"
          hideLegend
          options={[
            ["all", "All"],
            ["falls", "Falls"],
            ["dismissed", "False alarms"],
          ]}
          value={filter}
          onChange={setFilter}
        />
        <div className="-mx-2 mt-4 px-2 lg:max-h-[calc(100vh-14rem)] lg:overflow-y-auto">
          {[...days].map(([name, rows]) => (
            <section key={name} className="mb-5">
              <h2 className="mb-1 font-semibold text-soft">{name}</h2>
              <ul className="-mx-1.5 grid gap-1">
                {rows.map((i) => (
                  <li key={i.id}>
                    <IncidentRow incident={i} current={i.id === id} />
                  </li>
                ))}
              </ul>
            </section>
          ))}
          {shown.length === 0 ? <p className="text-soft">None.</p> : null}
          {incidents.length >= LISTED ? (
            <p className="text-soft">
              Only the newest {LISTED} are listed. Find older ones by going back in the day bar, or ask for a day.
            </p>
          ) : null}
        </div>
      </div>
      <div className={`min-w-0 lg:col-span-8 ${id ? "" : "max-lg:hidden"}`}>
        <a href={link.incidents} className="mb-4 inline-block py-2 underline underline-offset-4 lg:hidden">
          All incidents
        </a>
        {selected ? (
          <Detail
            key={selected}
            id={selected}
            version={version}
            status={status}
            onChanged={onChanged}
            onDeleted={() => {
              window.location.hash = link.incidents;
            }}
          />
        ) : null}
      </div>
    </div>
  );
}
