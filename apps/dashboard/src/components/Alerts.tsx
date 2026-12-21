import { useState } from "react";
import { type Alert, api, message } from "../api";
import { delivery, moment } from "../wording";
import { Button, Panel, Problem } from "./ui";

export interface Announcing {
  sound: boolean;
  notify: boolean;
  blocked: boolean;
}

const CAN_NOTIFY = "Notification" in window && window.isSecureContext;

export function Alerts({
  rows,
  push,
  announcing,
  onSound,
  onNotify,
  onOpen,
  onChange,
}: {
  rows: Alert[];
  push: string;
  announcing: Announcing;
  onSound: (on: boolean) => void;
  onNotify: (on: boolean) => void;
  onOpen: (incident: string) => void;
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
    <Panel title="Alerts">
      <div className="grid gap-2 text-sm">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={announcing.sound} onChange={(e) => onSound(e.target.checked)} />
          Play a sound on this page
        </label>
        {announcing.sound && announcing.blocked ? (
          <p className="text-alert">The browser is blocking sound. Click anywhere on this page to allow it.</p>
        ) : null}
        {CAN_NOTIFY ? (
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={announcing.notify} onChange={(e) => onNotify(e.target.checked)} />
            Show desktop notifications while this page is open
          </label>
        ) : null}
        <p className="text-soft">
          {push === "off"
            ? "No phone is set up. The user guide explains how to add one."
            : `Alerts are also sent to your phone (${push}).`}
        </p>
      </div>
      <Button className="mt-3" onClick={() => void test()}>
        Send a test alert
      </Button>
      <Problem text={error} />
      {rows.length ? (
        <ul className="mt-4 max-h-72 divide-y divide-line overflow-y-auto border-t border-line text-sm">
          {rows.map((a) => (
            <li key={a.id} className="py-2">
              <p>
                <span className="font-medium">{a.title}</span>{" "}
                <span className="text-soft tabular-nums">{moment(a.created)}</span>
              </p>
              <p className="text-soft">{a.body}</p>
              <p className={a.delivery === "failed" ? "text-alert" : "text-soft"}>
                {delivery(a)}
                {a.acknowledged !== null ? `. Answered ${moment(a.acknowledged)}` : ""}
                {a.incident_id ? (
                  <>
                    {". "}
                    <button
                      type="button"
                      className="min-h-6 text-accent underline"
                      onClick={() => a.incident_id && onOpen(a.incident_id)}
                    >
                      Open incident
                    </button>
                  </>
                ) : null}
              </p>
            </li>
          ))}
        </ul>
      ) : null}
    </Panel>
  );
}
