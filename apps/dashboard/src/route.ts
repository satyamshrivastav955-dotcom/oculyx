export type Page = "now" | "incidents" | "settings";

export interface Route {
  page: Page;
  id: string | null;
}

/** Links in phone alerts end in #incident=<id>. */
export function parse(hash: string): Route {
  const id = /^#incident=([0-9a-f]+)$/.exec(hash)?.[1];
  if (id) return { page: "incidents", id };
  if (hash === "#incidents") return { page: "incidents", id: null };
  if (hash === "#settings") return { page: "settings", id: null };
  return { page: "now", id: null };
}

export const link = {
  now: "#now",
  incidents: "#incidents",
  settings: "#settings",
  incident: (id: string) => `#incident=${id}`,
};
