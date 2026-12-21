import { useCallback, useEffect, useRef, useState } from "react";
import { toAnnounce } from "./alerts";
import type { Alert } from "./api";
import { allowSound, playAlarm } from "./sound";

const SOUND = "oculyx.sound";
const NOTIFY = "oculyx.notify";

/** Makes new alerts heard and seen on this computer, if someone asked for that. */
export function useAnnouncer() {
  const [sound, setSound] = useState(localStorage.getItem(SOUND) === "on");
  const [notify, setNotify] = useState(
    localStorage.getItem(NOTIFY) === "on" && "Notification" in window && Notification.permission === "granted",
  );
  const [blocked, setBlocked] = useState(false);
  const last = useRef<number | null>(null);

  // After a reload the browser stays silent until the page is clicked once.
  useEffect(() => {
    if (!sound) return;
    const attempt = () => void allowSound().then((ok) => setBlocked(!ok));
    attempt();
    window.addEventListener("pointerdown", attempt);
    return () => window.removeEventListener("pointerdown", attempt);
  }, [sound]);

  const announce = useCallback(
    (alerts: Alert[]) => {
      const fresh = toAnnounce(alerts, last.current);
      last.current = Math.max(last.current ?? 0, ...alerts.map((a) => a.id));
      if (!fresh.length) return;
      if (sound) playAlarm(fresh.some((a) => a.severity === "critical"));
      if (notify)
        for (const a of fresh)
          new Notification(a.title, {
            body: a.body,
            tag: `oculyx-${a.id}`,
            requireInteraction: a.severity === "critical",
          });
    },
    [sound, notify],
  );

  function turnSound(on: boolean) {
    localStorage.setItem(SOUND, on ? "on" : "off");
    setSound(on);
  }
  async function turnNotify(on: boolean) {
    const allowed = on && (await Notification.requestPermission()) === "granted";
    localStorage.setItem(NOTIFY, allowed ? "on" : "off");
    setNotify(allowed);
  }
  return { sound, notify, blocked, announce, turnSound, turnNotify };
}
