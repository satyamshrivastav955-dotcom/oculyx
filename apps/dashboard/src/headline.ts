import type { Incident, Status } from "./api";
import { moment, outcome, roughly } from "./wording.ts";

export interface Headline {
  tone: "off" | "watching" | "warn";
  title: string;
  text: string;
}

const DAY_S = 86_400;
const CHECKING_S = 60;

/** The answer to "is everything all right?". It never sounds surer than Oculyx can be: it says what was
 * noticed, and says it when nobody is watching. A fall that needs someone is shown above, not here. */
export function headline(s: Status, incidents: Incident[], reached: boolean, now: number): Headline {
  if (!reached)
    return {
      tone: "warn",
      title: "Oculyx is not answering",
      text: "Falls may not be noticed. Is it still running on the computer?",
    };
  switch (s.state) {
    case "idle":
      return {
        tone: "off",
        title: "Not watching",
        text: "A fall is only noticed while Oculyx watches a camera or a video.",
      };
    case "loading":
      return {
        tone: "off",
        title: "Getting ready",
        text: "Loading the models takes about half a minute, and longer the first time.",
      };
    case "connecting":
      return { tone: "off", title: "Connecting to the camera", text: s.source };
    case "reconnecting":
      return { tone: "warn", title: "The camera cannot be reached", text: "Oculyx keeps trying. Falls are not noticed meanwhile." };
    case "stopping":
      return { tone: "off", title: "Stopping", text: "A fall that is still being checked is finished first." };
  }
  if (s.problems[0]) return { tone: "warn", title: "Falls may be missed", text: s.problems[0].text };
  const watching = s.watched_s === null ? "Watching." : `Watching for ${roughly(s.watched_s)}.`;
  const recent = incidents.filter((i) => !i.dismissed && now - i.wall < DAY_S);
  if (!recent[0]) return { tone: "watching", title: "No falls noticed", text: watching };
  if (recent[0].verification === "pending" && now - recent[0].wall < CHECKING_S)
    return { tone: "watching", title: "Someone may have fallen", text: "Oculyx is taking a second look." };
  const count = recent.length === 1 ? "One possible fall" : `${recent.length} possible falls`;
  return {
    tone: "watching",
    title: `${count} in the last 24 hours`,
    text: `The latest at ${moment(recent[0].wall, now)}. ${outcome(recent[0]).text}. ${watching}`,
  };
}
