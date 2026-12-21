import type { Status } from "../api";
import { duration, visionModel } from "../wording";
import { Panel } from "./ui";

const gb = (mb: number) => (mb / 1024).toFixed(1);

export function Health({ status: s }: { status: Status }) {
  const rows: [string, string][] = [["Vision model", visionModel(s)]];
  if (s.watched_s !== null) rows.push(["Watched", duration(s.watched_s)]);
  if (s.fps !== null) rows.push(["Pictures checked", `${s.fps} per second`]);
  if (s.frame_ms_p50 !== null && s.frame_ms_p95 !== null)
    rows.push(["Time per picture", `${s.frame_ms_p50} ms typical, ${s.frame_ms_p95} ms slowest 5%`]);
  if (s.gpu_used_mb !== null && s.gpu_total_mb !== null)
    rows.push(["GPU memory", `${gb(s.gpu_used_mb)} of ${gb(s.gpu_total_mb)} GB`]);
  if (s.ram_used_mb !== null && s.ram_total_mb !== null)
    rows.push(["System memory", `${gb(s.ram_used_mb)} of ${gb(s.ram_total_mb)} GB`]);
  return (
    <Panel title="System">
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        {rows.map(([name, value]) => (
          <div key={name} className="contents">
            <dt className="text-soft">{name}</dt>
            <dd className="tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}
