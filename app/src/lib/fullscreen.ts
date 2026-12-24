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

/** One change at a time: asked for while the last is on its way, it follows it. */
let last: Promise<unknown> = Promise.resolve();
let changing = 0;

/** Full, and nothing on its way that will end it. */
export function staysFull(): boolean { return isFull() && !changing; }

/** False where it was not allowed. */
export function setFull(on: boolean): Promise<boolean> {
  if (!changing && isFull() === on) return Promise.resolve(true);
  changing++;
  const done = (changing > 1 ? last.then(() => change(on)) : change(on)).finally(() => { changing--; });
  last = done;
  return done;
}

async function change(on: boolean): Promise<boolean> {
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

let holders = 0;

/** A piece on the screen.  The bars come back when the last one has gone, not
 *  when one makes way for the next: from Play to another piece's Play the new
 *  one found the screen full already and the old one then gave it back, so its
 *  pages were 1110 x 1770 where 1200 x 1914 had been prepared (2026-12-24). */
export function holdFull(): () => void {
  holders++;
  let held = true;
  return () => {
    if (!held) return;
    held = false; holders--;
    setTimeout(() => { if (!holders) void setFull(false); }, 0);
  };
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
