import assert from "node:assert/strict";
import { test } from "node:test";
import { marks, spans, watchedSeconds } from "./activity.ts";
import { needAttention, toAnnounce } from "./alerts.ts";
import type { Activity, Alert, Incident } from "./api.ts";
import { delivery, duration, outcome, verdict } from "./wording.ts";

function alert(id: number, kind: string, severity: Alert["severity"], more: Partial<Alert> = {}): Alert {
  const base = { title: kind, body: "", created: id, delivery: "local", error: "", acknowledged: null };
  return { ...base, id, kind, severity, incident_id: "a", ...more } as Alert;
}

test("the newest alert of each incident decides whether someone is needed", () => {
  const down = [alert(3, "still_down", "critical"), alert(2, "fall", "critical")];
  assert.deepEqual(needAttention(down).map((a) => a.id), [3]);
  assert.deepEqual(needAttention([alert(4, "recovered", "info"), ...down]), []);
  const answered = down.map((a) => ({ ...a, acknowledged: 5 }));
  assert.deepEqual(needAttention(answered), []);
  const other = alert(9, "fall", "warning", { incident_id: "b" });
  assert.deepEqual(needAttention([other, ...answered]).map((a) => a.id), [9]);
});

test("opening the page is silent, and later alerts are announced once", () => {
  const list = [alert(2, "fall", "critical"), alert(1, "recovered", "info")];
  assert.deepEqual(toAnnounce(list, null), []);
  assert.deepEqual(toAnnounce(list, 1).map((a) => a.id), [2]);
  assert.deepEqual(toAnnounce(list, 2), []);
  assert.equal(toAnnounce([alert(3, "test", "info", { incident_id: null })], 2).length, 1);
});

test("activity joins short gaps, keeps long ones and groups close incidents", () => {
  const a: Activity = {
    start: 0,
    end: 86_400,
    watched: [
      { start: 0, end: 100, source: "x" },
      { start: 130, end: 200, source: "x" },
      { start: 43_200, end: 86_400, source: "x" },
    ],
    incidents: [
      { id: "a", wall: 43_300, dismissed: true },
      { id: "b", wall: 43_400, dismissed: false },
      { id: "c", wall: 86_400, dismissed: true },
    ],
  };
  assert.deepEqual(spans(a).map((s) => [s.start, s.end]), [[0, 200], [43_200, 86_400]]);
  assert.equal(watchedSeconds(a), 100 + 70 + 43_200); // the gap is drawn over but not claimed
  assert.deepEqual(marks(a).map((m) => [m.ids, m.dismissed]), [[["a", "b"], false], [["c"], true]]);
});

test("wording says what is known and no more", () => {
  const i = { ts_start: 10, outcome: "down", outcome_ts: null, last_seen_ts: 100, review: "" } as Incident;
  assert.match(outcome(i).text, /Still down when last seen \(1 min 30 s\)/);
  assert.match(outcome({ ...i, outcome: "lost" }).text, /Lost from view/);
  assert.match(verdict({ ...i, verification: "unconfirmed", note: "" }), /no clear verdict/);
  assert.match(verdict({ ...i, verification: "confirmed", review: "false_alarm" }), /You marked/);
  assert.match(delivery(alert(1, "fall", "critical", { delivery: "failed", error: "no network" })), /did not reach.*no network/i);
  assert.deepEqual([duration(59.96), duration(3599), duration(7260)], ["1 min 0 s", "59 min 59 s", "2 h 1 min"]);
});
