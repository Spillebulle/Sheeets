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
 *  bars takes it a few frames. */
export async function steady(measure: () => { width: number; height: number }): Promise<void> {
  let was = measure();
  for (let same = 0, tries = 0; same < 3 && tries < 20; tries++) {
    await new Promise((r) => setTimeout(r, 40));
    const now = measure();
    same = now.width === was.width && now.height === was.height ? same + 1 : 0;
    was = now;
  }
}
