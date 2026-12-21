import type { ButtonHTMLAttributes, ReactNode } from "react";

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-line bg-panel p-4">
      <h2 className="mb-3 text-base font-semibold wrap-anywhere">{title}</h2>
      {children}
    </section>
  );
}

export function Button({
  primary = false,
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { primary?: boolean }) {
  const look = primary
    ? "border-accent bg-accent text-on-accent"
    : "border-line bg-panel hover:border-accent";
  return (
    <button
      type="button"
      className={`rounded-md border px-3 py-2 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50 ${look} ${className}`}
      {...props}
    />
  );
}

export function Problem({ text }: { text: string }) {
  return text ? (
    <p role="alert" className="mt-3 text-sm text-alert">
      {text}
    </p>
  ) : null;
}

export const inputLook =
  "w-full min-w-0 rounded-md border border-line bg-page px-3 py-2 text-sm placeholder:text-soft";
