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
  paintBars();
}

/** In the app the page stops short of Android's status and navigation bars;
 *  what is behind them is painted as the page is.  Nothing anywhere else. */
export async function paintBars(): Promise<void> {
  if (!("__TAURI_INTERNALS__" in window) || !/Android/.test(navigator.userAgent)) return;
  try {
    // The colour as the screen has it: the style sheets give it as oklch().
    const pen = document.createElement("canvas").getContext("2d")!;
    pen.fillStyle = getComputedStyle(document.body).backgroundColor;
    pen.fillRect(0, 0, 1, 1);
    const [red, green, blue] = pen.getImageData(0, 0, 1, 1).data;
    const { invoke } = await import("@tauri-apps/api/core");
    await invoke("bars", { red, green, blue });
  } catch { /* they stay as they were */ }
}
