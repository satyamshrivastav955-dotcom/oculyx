import { useCallback, useEffect, useState } from "react";
import { needAttention } from "./alerts";
import { type Alert, ApiError, type Incident, type Status, api, message } from "./api";
import { useAnnouncer } from "./announce";
import { ActivityStrip } from "./components/ActivityStrip";
import { Alerts } from "./components/Alerts";
import { Ask } from "./components/Ask";
import { Attention } from "./components/Attention";
import { Detail } from "./components/Detail";
import { Health } from "./components/Health";
import { Incidents } from "./components/Incidents";
import { Live } from "./components/Live";
import { Login } from "./components/Login";

const POLL_MS = 1500;

/** Links in phone alerts end in #incident=<id>. */
function linked(): string | null {
  return /^#incident=([0-9a-f]+)$/.exec(window.location.hash)?.[1] ?? null;
}

export function App() {
  const [status, setStatus] = useState<Status | null>(null);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [chosen, setChosen] = useState<string | null>(linked);
  const [deleted, setDeleted] = useState(0);
  const [needsLogin, setNeedsLogin] = useState(false);
  const [reached, setReached] = useState(true);
  const [error, setError] = useState("");
  const { announce, ...announcer } = useAnnouncer();

  const refresh = useCallback(async () => {
    try {
      const [s, list, raised] = await Promise.all([api.status(), api.incidents(), api.alerts()]);
      setStatus(s);
      setIncidents(list);
      setAlerts(raised);
      announce(raised);
      setNeedsLogin(false);
      setReached(true);
      setError("");
    } catch (e) {
      setReached(false);
      if (e instanceof ApiError && e.status === 401) setNeedsLogin(true);
      else setError(message(e));
    }
  }, [announce]);

  useEffect(() => {
    let active = true;
    let timer = 0;
    async function loop() {
      await refresh();
      if (active) timer = window.setTimeout(loop, POLL_MS);
    }
    void loop();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [refresh]);

  useEffect(() => {
    const follow = () => setChosen(linked());
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);

  if (needsLogin) return <Login onDone={() => void refresh()} />;

  function open(id: string) {
    setChosen(id);
    document.getElementById("incident")?.scrollIntoView({ block: "start", behavior: "smooth" });
  }
  // The chosen one may be older than the list, or deleted: `Detail` asks for it and says so.
  const selected = chosen ?? incidents[0]?.id ?? null;
  const row = incidents.find((i) => i.id === selected);
  const version = row
    ? [row.outcome, row.outcome_ts, row.verification, row.description, row.review, row.keyframe, row.clip].join()
    : "";
  const dismissed = incidents.filter((i) => i.dismissed).length;
  const urgent = needAttention(alerts);

  return (
    <div className="mx-auto max-w-7xl px-4 py-5">
      <header className="mb-5 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">Oculyx</h1>
        <p className="text-sm text-soft">
          Runs only on this computer. It can miss falls, so do not rely on it for safety.
        </p>
      </header>
      {error ? (
        <p role="alert" className="mb-4 rounded-md border border-alert px-3 py-2 text-sm text-alert">
          {error}
        </p>
      ) : null}
      {status ? (
        <>
          <Attention
            alerts={urgent}
            problems={status.problems}
            onOpen={open}
            onChange={() => void refresh()}
            onError={setError}
          />
          <main className="grid items-start gap-4 lg:grid-cols-2">
            <div className="grid min-w-0 gap-4">
              <Live status={status} reached={reached} onChange={setStatus} />
              <ActivityStrip
                version={[incidents[0]?.id, incidents.length, dismissed, status.state].join()}
                onOpen={open}
              />
              {/* A new key forgets the last answer, which may describe a deleted incident. */}
              <Ask key={deleted} onOpen={open} />
              <Alerts
                rows={alerts}
                push={status.push}
                announcing={announcer}
                onSound={announcer.turnSound}
                onNotify={(on) => void announcer.turnNotify(on)}
                onOpen={open}
                onChange={() => void refresh()}
              />
              <Health status={status} />
            </div>
            <div className="grid min-w-0 gap-4">
              <Incidents rows={incidents} selected={selected} onOpen={setChosen} />
              <div id="incident" className="scroll-mt-4">
                {selected ? (
                  <Detail
                    id={selected}
                    version={version}
                    status={status}
                    onChanged={() => void refresh()}
                    onDeleted={() => {
                      setChosen(null);
                      setDeleted((n) => n + 1);
                    }}
                  />
                ) : null}
              </div>
            </div>
          </main>
        </>
      ) : null}
    </div>
  );
}
