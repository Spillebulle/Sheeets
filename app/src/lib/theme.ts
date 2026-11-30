// System / dark / light (STYLE-GUIDE §3.1).  Nothing stamped = follow the OS.
export type Theme = "system" | "dark" | "light";
const KEY = "sheeets.theme";

export function loadTheme(): Theme {
  try {
    const value = localStorage.getItem(KEY);
    return value === "dark" || value === "light" ? value : "system";
  } catch { return "system"; }
}

export function applyTheme(theme: Theme): void {
  const root = document.documentElement;
  if (theme === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", theme);
  try { localStorage.setItem(KEY, theme); } catch { /* this visit only */ }
}
