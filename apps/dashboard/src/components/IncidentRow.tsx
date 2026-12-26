import { type Incident, media } from "../api";
import { link } from "../route";
import { at, clock, label, outcome, verdict } from "../wording";

const TONE = { alert: "text-alert", good: "text-good" };

export function IncidentRow({ incident: i, current = false, described = false }: { incident: Incident; current?: boolean; described?: boolean }) {
  const result = outcome(i);
  return (
    <a
      href={link.incident(i.id)}
      aria-current={current || undefined}
      className={`flex items-center gap-4 rounded-lg p-2 ${current ? "bg-raised outline-2 outline-ink" : "hover:bg-raised"}`}
    >
      {i.keyframe ? (
        <img
          src={media.keyframe(i.id)}
          alt=""
          loading="lazy"
          className={`h-16 w-24 shrink-0 rounded-md bg-night object-cover ${i.dismissed ? "opacity-60 grayscale" : ""}`}
        />
      ) : (
        <span className="h-16 w-24 shrink-0 rounded-md bg-line" />
      )}
      <span className="min-w-0 flex-1">
        <span className="flex items-baseline justify-between gap-3">
          <span className={i.dismissed ? "" : "font-semibold"}>{label(i)}</span>
          <span className="text-soft tabular-nums">{clock(i.wall)}</span>
        </span>
        <span className={`block leading-snug ${i.dismissed ? "text-soft" : TONE[result.tone]}`}>{i.dismissed ? verdict(i) : result.text}</span>
        {described && i.description ? <span className="block leading-snug">{i.description}</span> : null}
        {i.live ? null : <span className="block truncate text-sm text-soft">Video: {at(i)}</span>}
      </span>
    </a>
  );
}
