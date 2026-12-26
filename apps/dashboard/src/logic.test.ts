import assert from "node:assert/strict";
import { test } from "node:test";
import { marks, spans, watchedSeconds } from "./activity.ts";
import { needAttention, toAnnounce } from "./alerts.ts";
import type { Activity, Alert, Incident, Status } from "./api.ts";
import { clipTime } from "./clip.ts";
import { moveAll, moveText } from "./demo/times.ts";
import { headline } from "./headline.ts";
import { link, parse } from "./route.ts";
import { sourceText } from "./source.ts";
import { day, delivery, duration, label, outcome, verdict } from "./wording.ts";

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
  assert.match(outcome(i).text, /Still down when last seen \(1\u00a0min 30\u00a0s\)/);
  assert.match(outcome({ ...i, outcome: "lost" }).text, /Lost from view/);
  assert.match(verdict({ ...i, verification: "unconfirmed", note: "" }), /no clear verdict/);
  assert.match(verdict({ ...i, verification: "confirmed", review: "false_alarm" }), /You marked/);
  assert.match(delivery(alert(1, "fall", "critical", { delivery: "failed", error: "no network" })), /did not reach.*no network/i);
  assert.deepEqual([duration(59.96), duration(3599), duration(7260)], ["1\u00a0min 0\u00a0s", "59\u00a0min 59\u00a0s", "2\u00a0h 1\u00a0min"]);
});

test("links from phone alerts open the incident, and unknown ones the first page", () => {
  assert.deepEqual(parse("#incident=7fde975035d7"), { page: "incidents", id: "7fde975035d7" });
  assert.deepEqual(parse(link.incident("ab12")), { page: "incidents", id: "ab12" });
  assert.deepEqual(parse("#settings"), { page: "settings", id: null });
  for (const hash of ["", "#incident=", "#incident=<script>", "#x"]) assert.equal(parse(hash).page, "now");
});

test("the start form builds the text that the server expects", () => {
  assert.equal(sourceText("webcam", " 1 ", true), "1");
  assert.equal(sourceText("network", "rtsp://a/b", true), "rtsp://a/b");
  assert.equal(sourceText("file", '"C:\\my videos\\a.mp4"', true), "replay:C:\\my videos\\a.mp4");
  assert.equal(sourceText("file", "a.mp4", false), "a.mp4");
  assert.equal(sourceText("file", " ", true), "");
});

test("the headline never claims more than is known", () => {
  const status = { state: "watching", source: "0", problems: [], watched_s: 7300 } as unknown as Status;
  const fall = { wall: 1000, ts_start: 10, outcome: "down", last_seen_ts: 12, dismissed: false } as Incident;
  const say = (s: Partial<Status>, list: Incident[], reached = true, now = 1010) =>
    headline({ ...status, ...s }, list, reached, now);

  assert.deepEqual(say({}, []), { tone: "watching", title: "No falls noticed", text: "Watching for 2\u00a0h 1\u00a0min." });
  assert.equal(say({}, [], false).tone, "warn"); // no connection: the old state would look quiet
  assert.equal(say({ state: "idle" }, []).title, "Not watching");
  assert.equal(say({ problems: [{ kind: "poor_view", text: "Too dark", since: 0 }] }, []).title, "Falls may be missed");
  assert.equal(say({}, [{ ...fall, verification: "pending" }]).title, "Someone may have fallen");
  assert.match(say({}, [{ ...fall, verification: "confirmed" }]).title, /^One possible fall in/);
  assert.equal(say({}, [{ ...fall, verification: "rejected", dismissed: true }]).title, "No falls noticed");
  assert.equal(say({}, [{ ...fall, verification: "confirmed" }], true, 1000 + 86_401).title, "No falls noticed");
});

test("a moment of the recording is found in the clip, which ends just after the fall was noticed", () => {
  const i = { ts_detect: 20, clip: true };
  assert.equal(clipTime(i, 20.5, 3.5), 3.5);
  assert.equal(clipTime(i, 18, 3.5), 1);
  assert.equal(clipTime(i, 12, 3.5), null);
  assert.equal(clipTime(i, 21, 3.5), null);
  assert.equal(clipTime(i, 18, Number.POSITIVE_INFINITY), null); // the browser does not know the length yet
});

test("an incident is called what a person said, then what the model said", () => {
  const i = { verification: "rejected", review: "" } as Incident;
  assert.equal(label(i), "Dismissed");
  assert.equal(label({ ...i, review: "real" }), "Real fall");
  assert.equal(label({ ...i, verification: "unconfirmed" }), "Possible fall");
  const noon = new Date(2026, 11, 26, 12).getTime() / 1000;
  assert.deepEqual([day(noon, noon), day(noon - 86_400, noon)], ["Today", "Yesterday"]);
});

test("the demo moves every time of its recording by the same amount", () => {
  const recorded = Date.UTC(2026, 11, 26, 11, 40, 15) / 1000; // 17:10:15 where it was recorded
  const by = 3 * 86_400 + 3600;
  const move = { by, offset: 19_800, known: [recorded] };
  const then = new Date((recorded + by) * 1000);
  const two = (n: number) => String(n).padStart(2, "0");
  const time = `${two(then.getHours())}:${two(then.getMinutes())}`;
  const date = `${then.getFullYear()}-${two(then.getMonth() + 1)}-${two(then.getDate())}`;
  assert.equal(moveText("Someone fell at 17:10 and", move), `Someone fell at ${time} and`);
  assert.equal(moveText("2026-12-26 17:10:15: upright", move), `${date} ${time}:15: upright`);
  assert.match(moveText("(since 2026-12-21 00:00)", move), /^\(since 2026-12-24 00:00\)$/);
  assert.deepEqual(moveAll({ wall: recorded, ts_start: 5, list: [{ end: 1 }] }, move), {
    wall: recorded + by,
    ts_start: 5,
    list: [{ end: 1 + by }],
  });
});
