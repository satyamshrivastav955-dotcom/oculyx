export type SourceKind = "webcam" | "network" | "file";

/** The one text the server expects: a webcam number, an address, or a file with `replay:` before it to be
 * played like a camera. Windows' "Copy as path" puts quotes around a path. */
export function sourceText(kind: SourceKind, value: string, replay: boolean): string {
  const text = value.trim().replace(/^"(.*)"$/, "$1");
  return kind === "file" && replay && text ? `replay:${text}` : text;
}
