// The way in for the rest of the app: find an M32, by whatever this platform
// has, and drive it. Where it works:
// - Chrome and Edge (and other Chromium browsers) on Windows, macOS, Linux,
//   ChromeOS: WebHID. The first time a press is needed (`ask`), after that the
//   keyboard is found by itself whenever it is plugged in.
// - The desktop app (Windows, Linux, macOS): its own HID commands, no chooser.
// - Firefox, Safari, the Android app: nothing yet (no WebHID; the Android app
//   would need a native USB bridge, see NOTES.md "The M32 over USB").
import { type HidLink, shellHidOpen, webHidAsk, webHidKnown, webHidThere } from "./link";
import { M32 } from "./m32";

export { M32Driver, M32_CONTROLS, type HidAction, type HidControl, type HidRole, type HidState } from "./driver";
export type { HidLink } from "./link";

export type Where = "browser" | "desktop" | "android" | "none";

/** Which way this platform has, if any. `shell`: running in the app; `android`: on Android. */
export function hidWay(shell: boolean, android: boolean): Where {
  if (shell) return android ? "none" : "desktop";
  return webHidThere() ? "browser" : "none";
}

/** Open the M32. `ask`: allowed to show the browser's chooser (only as the
 *  answer to a press). Null where there is none, or none allowed yet. */
export async function openM32(way: Where, ask = false): Promise<HidLink | null> {
  try {
    if (way === "desktop") return await shellHidOpen(M32);
    if (way === "browser") return (await webHidKnown(M32)) ?? (ask ? await webHidAsk(M32) : null);
  } catch { /* not plugged in, or refused */ }
  return null;
}
