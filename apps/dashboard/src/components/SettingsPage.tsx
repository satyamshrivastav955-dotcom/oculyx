import { type ReactNode, useState } from "react";
import { type Alert, type Status, api, message } from "../api";
import { link } from "../route";
import type { Theme } from "../theme";
import { delivery, moment, roughly, visionModel } from "../wording";
import { Button, Choice, Problem, Switch } from "./ui";

export interface Announcing {
  sound: boolean;
  notify: boolean;
  blocked: boolean;
}

const CAN_NOTIFY = "Notification" in window && window.isSecureContext;
const gb = (mb: number) => (mb / 1024).toFixed(1);

function Section({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <section className="grid gap-x-10 gap-y-3 border-t border-line pt-8 lg:grid-cols-12">
      <div className="lg:col-span-4">
        <h2 className="text-2xl font-bold">{title}</h2>
        <p className="mt-1 text-soft">{text}</p>
      </div>
      <div className="min-w-0 lg:col-span-8">{children}</div>
    </section>
  );
}

function computer(s: Status): [string, string][] {
  const rows: [string, string][] = [["Vision model", visionModel(s)]];
  if (s.watched_s !== null) rows.push(["Watching for", roughly(s.watched_s)]);
  if (s.fps !== null) rows.push(["Pictures checked", `${s.fps} per second`]);
  if (s.frame_ms_p50 !== null && s.frame_ms_p95 !== null)
    rows.push(["Time per picture", `${s.frame_ms_p50} ms, ${s.frame_ms_p95} ms for the slowest 5%`]);
  if (s.gpu_used_mb !== null && s.gpu_total_mb !== null)
    rows.push(["Graphics memory", `${gb(s.gpu_used_mb)} of ${gb(s.gpu_total_mb)} GB used`]);
  if (s.ram_used_mb !== null && s.ram_total_mb !== null)
    rows.push(["Memory", `${gb(s.ram_used_mb)} of ${gb(s.ram_total_mb)} GB used`]);
  return rows;
}

export function SettingsPage({
  status,
  alerts,
  announcing,
  theme,
  onSound,
  onNotify,
  onTheme,
  onChange,
}: {
  status: Status;
  alerts: Alert[];
  announcing: Announcing;
  theme: Theme;
  onSound: (on: boolean) => void;
  onNotify: (on: boolean) => void;
  onTheme: (theme: Theme) => void;
  onChange: () => void;
}) {
  const [error, setError] = useState("");
  async function test() {
    setError("");
    try {
      await api.testAlert();
      onChange();
    } catch (e) {
      setError(message(e));
    }
  }
  return (
    <div className="grid gap-12">
      <h1 className="text-4xl font-bold tracking-tight">Settings</h1>

      <Section title="Alerts" text="How you hear about a fall when you are not looking at this page.">
        <div className="divide-y divide-line [&>*:first-child]:pt-0">
          <Switch
            label="Play a sound"
            hint={
              announcing.sound && announcing.blocked ? (
                <span className="text-alert">The browser is blocking sound. Click anywhere on this page to allow it.</span>
              ) : (
                "On this computer, while this page is open in a tab."
              )
            }
            checked={announcing.sound}
            onChange={onSound}
          />
          {CAN_NOTIFY ? (
            <Switch
              label="Show a desktop notification"
              hint="Also while this page is open in a tab. The browser asks once for permission."
              checked={announcing.notify}
              onChange={onNotify}
            />
          ) : null}
          <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 py-4">
            <div className="min-w-0 flex-1 basis-64">
              <p className="font-semibold">Phone</p>
              <p className="text-soft wrap-anywhere">
                {status.push === "off"
                  ? "Not set up. The user guide shows how to get alerts on a phone with the free app ntfy."
                  : `Alerts are also sent to ${status.push}.`}
              </p>
            </div>
            <Button onClick={() => void test()}>Send a test alert</Button>
          </div>
        </div>
        <Problem text={error} />
        <h3 className="mt-6 font-semibold">Alerts so far</h3>
        {alerts.length ? (
          <ul className="mt-2 max-h-96 divide-y divide-line overflow-y-auto border-y border-line">
            {alerts.map((a) => (
              <li key={a.id} className="py-3">
                <p className="flex items-baseline justify-between gap-4">
                  <span className="font-semibold">{a.title}</span>
                  <span className="shrink-0 text-soft tabular-nums">{moment(a.created)}</span>
                </p>
                <p>{a.body}</p>
                <p className="text-soft">
                  <span className={a.delivery === "failed" ? "text-alert" : ""}>{delivery(a)}.</span>
                  {a.acknowledged !== null ? ` Answered ${moment(a.acknowledged)}. ` : " "}
                  {a.incident_id ? (
                    <a href={link.incident(a.incident_id)} className="text-ink underline underline-offset-4">
                      Open incident
                    </a>
                  ) : null}
                </p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-1 text-soft">None yet.</p>
        )}
      </Section>

      <Section title="Appearance" text="Saved in this browser.">
        <Choice<Theme>
          legend="Colours"
          hideLegend
          options={[
            ["system", "Same as the computer"],
            ["light", "Light"],
            ["dark", "Dark"],
          ]}
          value={theme}
          onChange={onTheme}
        />
      </Section>

      <Section title="This computer" text="Everything runs here. No picture leaves it.">
        <dl className="divide-y divide-line [&>*:first-child]:pt-0">
          {computer(status).map(([name, value]) => (
            <div key={name} className="flex flex-wrap justify-between gap-x-6 py-3">
              <dt className="font-semibold">{name}</dt>
              <dd className="text-soft tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      </Section>

      <Section title="How far to trust it" text="Oculyx is a second pair of eyes, not a safety device.">
        <ul className="grid gap-3">
          {/* HARE and CAUCAFall, frozen tests; keep in step with BENCHMARKS.md. */}
          <li>
            In its hardest test, with people and rooms that it had never seen, it noticed 123 of 266 falls. It misses many.
          </li>
          <li>It only knows what the camera sees. A fall behind furniture or in the dark can go unnoticed.</li>
          <li>Lying down quickly can look like a fall. Mark it as a false alarm, and it is no longer counted.</li>
        </ul>
      </Section>
    </div>
  );
}
