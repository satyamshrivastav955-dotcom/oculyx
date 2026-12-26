import { useEffect, useState } from "react";

export type Theme = "system" | "light" | "dark";

const KEY = "oculyx.theme";
const dark = window.matchMedia("(prefers-color-scheme: dark)");

function saved(): Theme {
  const theme = localStorage.getItem(KEY);
  return theme === "light" || theme === "dark" ? theme : "system";
}

function apply(theme: Theme): void {
  document.documentElement.dataset.theme = theme === "system" ? (dark.matches ? "dark" : "light") : theme;
}

apply(saved()); // before the first paint

export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setTheme] = useState(saved);
  useEffect(() => {
    const follow = () => apply(theme);
    follow();
    dark.addEventListener("change", follow);
    return () => dark.removeEventListener("change", follow);
  }, [theme]);
  return [
    theme,
    (next) => {
      localStorage.setItem(KEY, next);
      setTheme(next);
    },
  ];
}
