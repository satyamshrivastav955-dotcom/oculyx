import type { ButtonHTMLAttributes, ReactNode } from "react";

export type Look = "off" | "watching" | "alarm";

const LIGHT: Record<Look, string> = { off: "#a0a8b2", watching: "#ffbf1f", alarm: "#ff6a58" };
const LID = "M3 16C8 8 24 8 29 16C24 24 8 24 3 16Z";
const TILE = "#20242a";

/** The mark, and the state at a glance: closed, open and lit, or red. */
export function Eye({ look, className = "" }: { look: Look; className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={`eye ${className}`} data-open={look !== "off"} aria-hidden>
      <rect width="32" height="32" rx="8" fill={TILE} />
      <path d={LID} fill={LIGHT[look]} />
      <circle cx="16" cy="16" r="4.5" fill={TILE} />
    </svg>
  );
}

export function favicon(look: Look): string {
  const eye =
    look === "off"
      ? `<rect x="4" y="14.5" width="24" height="3" rx="1.5" fill="${LIGHT.off}"/>`
      : `<path d="${LID}" fill="${LIGHT[look]}"/><circle cx="16" cy="16" r="4.5" fill="${TILE}"/>`;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="${TILE}"/>${eye}</svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

const LOOKS = {
  plain: "border-edge/60 bg-raised hover:border-ink",
  primary: "border-ink bg-ink text-page hover:opacity-85",
  quiet: "border-transparent underline decoration-edge underline-offset-4 hover:decoration-ink px-0!",
  onAlarm: "border-white bg-white text-[#15181c] hover:opacity-90",
  onAlarmQuiet: "border-white/70 text-white hover:border-white",
};

const button =
  "inline-flex min-h-11 items-center justify-center rounded-lg border px-4 py-2 font-semibold disabled:opacity-45";

export function Button({
  look = "plain",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { look?: keyof typeof LOOKS }) {
  return <button type="button" className={`${button} ${LOOKS[look]} ${className}`} {...props} />;
}

export function LinkButton({ look = "plain", href, children }: { look?: keyof typeof LOOKS; href: string; children: ReactNode }) {
  return (
    <a href={href} className={`${button} ${LOOKS[look]}`}>
      {children}
    </a>
  );
}

export function Problem({ text }: { text: string }) {
  return text ? (
    <p role="alert" className="mt-3 text-alert wrap-anywhere">
      {text}
    </p>
  ) : null;
}

export const input =
  "min-h-11 w-full min-w-0 rounded-lg border border-edge bg-raised px-3 py-2 placeholder:text-soft";

/** One of a few choices, all visible. */
export function Choice<T extends string>({
  legend,
  options,
  value,
  onChange,
  hideLegend = false,
}: {
  legend: string;
  options: [T, string][];
  value: T;
  onChange: (value: T) => void;
  hideLegend?: boolean;
}) {
  return (
    <fieldset className="min-w-0">
      <legend className={hideLegend ? "sr-only" : "mb-2 font-semibold"}>{legend}</legend>
      <div className="inline-flex max-w-full flex-wrap gap-1 rounded-xl border border-line bg-raised p-1">
        {options.map(([key, text]) => (
          <label
            key={key}
            className="flex min-h-9 cursor-pointer items-center rounded-lg px-3 py-1 has-checked:bg-ink has-checked:font-semibold has-checked:text-page has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-ink"
          >
            <input
              type="radio"
              name={legend}
              className="sr-only"
              checked={value === key}
              onChange={() => onChange(key)}
            />
            {text}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function Switch({
  label,
  hint,
  checked,
  onChange,
}: {
  label: string;
  hint?: ReactNode;
  checked: boolean;
  onChange: (on: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-6 py-4">
      <span>
        <span className="block font-semibold">{label}</span>
        {hint ? <span className="block text-soft">{hint}</span> : null}
      </span>
      <span className="relative h-7 w-12 shrink-0">
        <input
          type="checkbox"
          role="switch"
          checked={checked}
          onChange={(e) => onChange(e.target.checked)}
          className="peer absolute inset-0 size-full cursor-pointer appearance-none rounded-full border-2 border-edge bg-raised checked:border-ink checked:bg-ink"
        />
        <span className="pointer-events-none absolute top-1.5 left-1.5 size-4 rounded-full bg-edge transition-transform peer-checked:translate-x-5 peer-checked:bg-page" />
      </span>
    </label>
  );
}
