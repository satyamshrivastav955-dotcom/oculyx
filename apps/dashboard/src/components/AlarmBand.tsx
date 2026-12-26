import { type Alert, type Incident, api, media, message } from "../api";
import { link } from "../route";
import { Button, LinkButton } from "./ui";

const SHOWN = 2;

/** Falls that nobody has answered yet. On every page, above everything else. */
export function AlarmBand({
  alerts,
  incidents,
  onChange,
  onError,
}: {
  alerts: Alert[];
  incidents: Incident[];
  onChange: () => void;
  onError: (text: string) => void;
}) {
  async function respond(a: Alert) {
    try {
      await api.acknowledge(a.id);
      onChange();
    } catch (e) {
      onError(message(e));
    }
  }
  if (!alerts.length) return null;
  return (
    <div className="on-alarm divide-y divide-white/25 bg-alarm text-white">
      {alerts.slice(0, SHOWN).map((a) => {
        const picture = incidents.find((i) => i.id === a.incident_id)?.keyframe;
        return (
          <section key={a.id} role="alert" className="arrive">
            <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-8 gap-y-4 px-4 py-5 sm:px-6">
              {picture && a.incident_id ? (
                <img
                  src={media.keyframe(a.incident_id)}
                  alt="The moment the fall was noticed"
                  className="hidden h-28 rounded-lg sm:block"
                />
              ) : null}
              <div className="min-w-0 flex-1 basis-72">
                <h2 className="text-3xl leading-tight font-bold sm:text-4xl">{a.title}</h2>
                <p className="mt-1 text-lg">{a.body}</p>
              </div>
              <div className="flex flex-wrap gap-3">
                <Button look="onAlarm" onClick={() => void respond(a)}>
                  I'm responding
                </Button>
                {a.incident_id ? (
                  <LinkButton look="onAlarmQuiet" href={link.incident(a.incident_id)}>
                    See what happened
                  </LinkButton>
                ) : null}
              </div>
            </div>
          </section>
        );
      })}
      {alerts.length > SHOWN ? (
        <p className="mx-auto max-w-7xl px-4 py-3 sm:px-6">
          <a href={link.incidents} className="font-semibold underline underline-offset-4">
            {alerts.length - SHOWN} more waiting for an answer
          </a>
        </p>
      ) : null}
    </div>
  );
}
