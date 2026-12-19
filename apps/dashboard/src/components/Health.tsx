import type { Status } from "../api";
import { duration } from "../wording";
import { Panel } from "./ui";

const gb = (mb: number) => (mb / 1024).toFixed(1);

export function Health({ status }: { status: Status }) {
  const rows: [string, string][] = [];
  if (status.watched_s !== undefined) rows.push(["Watched", duration(status.watched_s)]);
  if (status.frame_ms_p50 !== undefined && status.frame_ms_p95 !== undefined)
    rows.push(["Time per frame", `${status.frame_ms_p50} ms typical, ${status.frame_ms_p95} ms slowest 5%`]);
  if (status.gpu_used_mb !== undefined && status.gpu_total_mb !== undefined)
    rows.push(["GPU memory", `${gb(status.gpu_used_mb)} of ${gb(status.gpu_total_mb)} GB`]);
  rows.push(["System memory", `${gb(status.ram_used_mb)} of ${gb(status.ram_total_mb)} GB`]);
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
