// Full screen: no status bar and no navigation bar on a tablet, no window
// frame on a computer.
//
// In the app the window is asked for it (`fullscreen` in src-tauri/src/lib.rs):
// an Android WebView does not give a page the whole screen, and the button in
// the viewer did nothing there.  A browser has its own way, and allows it only
// as the answer to a press.
import { shell } from "./client.svelte";

let inShellFull = false;
const told = new Set<(on: boolean) => void>();

export function isFull(): boolean { return shell ? inShellFull : !!document.fullscreenElement; }

/** Told whenever it changes, also by the browser's own Escape. */
export function onFull(tell: (on: boolean) => void): () => void {
  const changed = () => tell(isFull());
  told.add(tell);
  document.addEventListener("fullscreenchange", changed);
  return () => { told.delete(tell); document.removeEventListener("fullscreenchange", changed); };
}

/** False where it was not allowed. */
export async function setFull(on: boolean): Promise<boolean> {
  if (isFull() === on) return true;
  try {
    if (shell) {
      const { invoke } = await import("@tauri-apps/api/core");
      await invoke("fullscreen", { on });
      inShellFull = on;
      for (const tell of told) tell(on);
    } else if (on) await document.documentElement.requestFullscreen();
    else await document.exitFullscreen();
    return true;
  } catch { return false; }
}

/** When the screen has had the same size for a moment: hiding a tablet's
 *  bars takes it a few frames.  Once it has the whole screen (`whole`) it
 *  is not going to grow: on the owner's tablet the stand had all 800 x 1280
 *  45 ms after going full screen, and three more steady looks were another
 *  130 ms of every open (2026-12-11). */
export async function steady(measure: () => { width: number; height: number },
  whole?: { width: number; height: number }): Promise<void> {
  let was = measure();
  const all = (s: { width: number; height: number }) => !!whole && s.width >= whole.width && s.height >= whole.height;
  if (all(was)) return;
  // (looked at every 20 ms; otherwise 120 ms the same, as before)
  for (let same = 0, tries = 0; same < 6 && tries < 40; tries++) {
    await new Promise((r) => setTimeout(r, 20));
    const now = measure();
    if (all(now)) return;
    same = now.width === was.width && now.height === was.height ? same + 1 : 0;
    was = now;
  }
}
