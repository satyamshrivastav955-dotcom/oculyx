import { useCallback, useEffect, useState } from "react";
import { ApiError, type Incident, type Status, api, message } from "./api";
import { Ask } from "./components/Ask";
import { Detail } from "./components/Detail";
import { Health } from "./components/Health";
import { Incidents } from "./components/Incidents";
import { Live } from "./components/Live";
import { Login } from "./components/Login";

const POLL_MS = 1500;

export function App() {
  const [status, setStatus] = useState<Status | null>(null);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [chosen, setChosen] = useState<string | null>(null);
  const [needsLogin, setNeedsLogin] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const [s, list] = await Promise.all([api.status(), api.incidents()]);
      setStatus(s);
      setIncidents(list);
      setNeedsLogin(false);
      setError("");
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setNeedsLogin(true);
      else setError(message(e));
    }
  }, []);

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

  if (needsLogin) return <Login onDone={() => void refresh()} />;

  const selected = chosen ?? incidents[0]?.id ?? null;
  const row = incidents.find((i) => i.id === selected);
  const version = row ? [row.outcome, row.outcome_ts, row.verification, row.review, row.clip].join() : "";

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
        <main className="grid items-start gap-4 lg:grid-cols-2">
          <div className="grid min-w-0 gap-4">
            <Live status={status} onChange={setStatus} />
            <Ask onOpen={setChosen} />
            <Health status={status} />
          </div>
          <div className="grid min-w-0 gap-4">
            <Incidents rows={incidents} selected={selected} onOpen={setChosen} />
            {selected ? <Detail id={selected} version={version} onReviewed={() => void refresh()} /> : null}
          </div>
        </main>
      ) : null}
    </div>
  );
}
