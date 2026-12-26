import { useCallback, useEffect, useState } from "react";
import { needAttention } from "./alerts";
import { type Alert, ApiError, DEMO, type Incident, type Status, api, message } from "./api";
import { useAnnouncer } from "./announce";
import { AlarmBand } from "./components/AlarmBand";
import type { Asked } from "./components/Ask";
import { DemoNotice } from "./components/DemoNotice";
import { IncidentsPage } from "./components/IncidentsPage";
import { Login } from "./components/Login";
import { NowPage } from "./components/NowPage";
import { SettingsPage } from "./components/SettingsPage";
import { Eye, type Look, favicon } from "./components/ui";
import { headline } from "./headline";
import { type Page, link, parse } from "./route";
import { useTheme } from "./theme";

const POLL_MS = 1500;
const NOTHING_ASKED: Asked = { question: "", answer: null };
const PAGES: [Page, string][] = [
  ["now", "Now"],
  ["incidents", "Incidents"],
  ["settings", "Settings"],
];

export function App() {
  const [status, setStatus] = useState<Status | null>(null);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [route, setRoute] = useState(() => parse(window.location.hash));
  const [asked, setAsked] = useState(NOTHING_ASKED);
  const [needsLogin, setNeedsLogin] = useState(false);
  const [reached, setReached] = useState(true);
  const [error, setError] = useState("");
  const [theme, setTheme] = useTheme();
  const { announce, turnSound, turnNotify, ...announcing } = useAnnouncer();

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
    const follow = () => {
      setRoute(parse(window.location.hash));
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);

  const urgent = needAttention(alerts);
  const now = status ? headline(status, incidents, reached, Date.now() / 1000) : null;
  const look: Look = urgent.length ? "alarm" : now?.tone === "watching" ? "watching" : "off";
  const title = urgent[0]?.title ?? now?.title;

  useEffect(() => {
    document.title = title ? `${title} · Oculyx` : "Oculyx";
    const icon = document.querySelector<HTMLLinkElement>("link[rel=icon]");
    if (icon) icon.href = favicon(look);
  }, [title, look]);

  if (needsLogin) return <Login onDone={() => void refresh()} />;

  return (
    <div className="flex min-h-screen flex-col">
      {DEMO ? <DemoNotice /> : null}
      <AlarmBand alerts={urgent} incidents={incidents} onChange={() => void refresh()} onError={setError} />
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 sm:px-6">
          <a href={link.now} className="flex items-center gap-3 py-3 text-xl font-bold tracking-tight">
            <Eye look={look} className="size-10" />
            <span className="max-[26rem]:sr-only">Oculyx</span>
          </a>
          <nav aria-label="Pages" className="flex self-stretch">
            {PAGES.map(([page, text]) => (
              <a
                key={page}
                href={link[page]}
                aria-current={route.page === page ? "page" : undefined}
                className="-outline-offset-4! flex items-center border-b-3 border-transparent px-3 pt-0.75 text-soft hover:text-ink aria-[current=page]:border-ink aria-[current=page]:font-semibold aria-[current=page]:text-ink sm:px-5"
              >
                {text}
              </a>
            ))}
          </nav>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-10 sm:px-6">
        {error && (reached || route.page !== "now" || !status) ? (
          <p role="alert" className="mb-8 rounded-lg border border-alert px-4 py-3 text-alert">
            {error}
          </p>
        ) : null}
        {status && now ? (
          route.page === "now" ? (
            <NowPage
              status={status}
              reached={reached}
              headline={now}
              look={look}
              incidents={incidents}
              asked={asked}
              onAsked={setAsked}
              onStatus={setStatus}
            />
          ) : route.page === "incidents" ? (
            <IncidentsPage
              id={route.id}
              incidents={incidents}
              status={status}
              onChanged={() => {
                setAsked(NOTHING_ASKED); // the last answer may describe a deleted or corrected incident
                void refresh();
              }}
            />
          ) : (
            <SettingsPage
              status={status}
              alerts={alerts}
              announcing={announcing}
              theme={theme}
              onSound={turnSound}
              onNotify={(on) => void turnNotify(on)}
              onTheme={setTheme}
              onChange={() => void refresh()}
            />
          )
        ) : null}
      </main>

      <footer className="border-t border-line text-soft">
        <p className="mx-auto max-w-7xl px-4 py-5 sm:px-6">
          {DEMO ? "Oculyx runs only on your own computer." : "Runs only on this computer."} It can miss falls, so do not
          rely on it for safety.
        </p>
      </footer>
    </div>
  );
}
