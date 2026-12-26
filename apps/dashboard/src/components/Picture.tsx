import { useEffect, useState } from "react";
import { api } from "../api";

const INTERVAL_MS = 200;

/** The latest picture, with a box around each person. */
export function Picture() {
  const [url, setUrl] = useState("");
  useEffect(() => {
    let active = true;
    let timer = 0;
    let current = "";
    async function next() {
      try {
        const picture = await api.live();
        if (active && picture) {
          const fresh = URL.createObjectURL(picture);
          if (current) URL.revokeObjectURL(current);
          current = fresh;
          setUrl(fresh);
        }
      } catch {
        // The status request reports a lost connection; the picture just waits.
      }
      if (active) timer = window.setTimeout(next, INTERVAL_MS);
    }
    void next();
    return () => {
      active = false;
      window.clearTimeout(timer);
      if (current) URL.revokeObjectURL(current);
    };
  }, []);
  return url ? (
    <img src={url} alt="Live view with a box around each person" className="size-full object-contain" />
  ) : null;
}
