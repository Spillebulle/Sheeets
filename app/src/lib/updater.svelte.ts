// The app's update as the interface sees it: one state, read by the notice
// (`components/UpdateNotice.svelte`) and by Settings.
import { route, shell } from "./client.svelte";
import { LATEST, mayInterrupt, newer, offer, putOff, readRelease, STALE, WEEK, type Means, type Release } from "./update";
import { __version__ } from "./version";

const LOOK = "sheeets.update.look";
const LATER = "sheeets.update.later";

const read = (key: string): string | null => { try { return localStorage.getItem(key); } catch { return null; } };
const write = (key: string, value: string) => { try { localStorage.setItem(key, value); } catch { /* asked again next time */ } };

export const update = $state({
  /** Look for a new version when the app starts. */
  look: read(LOOK) !== "no",
  checking: false,
  /** When GitHub last answered, or 0. */
  checked: 0,
  release: null as Release | null,
  means: null as Means | null,
  stage: "offered" as "offered" | "downloading" | "ready" | "installing",
  done: 0, total: 0,
  error: "",
  later: false,
});

async function call<T>(command: string, args: Record<string, unknown> = {}): Promise<T> {
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke<T>(command, args);
}
const said = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** Ask GitHub.  By itself at a start, where a failure is nobody's business;
 *  asked for in Settings (`byHand`), where it is said. */
export async function check(byHand = false): Promise<void> {
  if (!shell || update.checking || update.stage !== "offered") return;
  if (!byHand && (!update.look || Date.now() - update.checked < STALE)) return;
  update.checking = true;
  if (byHand) update.error = "";
  try {
    const answer = await fetch(LATEST, { headers: { Accept: "application/vnd.github+json" }, signal: AbortSignal.timeout(15000) });
    if (!answer.ok) throw new Error(`GitHub answered ${answer.status}. Try again later.`);
    const release = readRelease(await answer.json());
    if (release && newer(release.version, __version__)) {
      update.means = offer(release, await call<Means>("update_means", { version: release.version }));
      update.release = release;
      update.later = !byHand && putOff(read(LATER), release.version, Date.now());
    } else {
      update.release = null;
    }
    update.checked = Date.now();
  } catch (e) {
    if (byHand) update.error = e instanceof TypeError || (e as Error)?.name === "TimeoutError"
      ? "GitHub could not be reached. Check that this device is online." : said(e);
  } finally {
    update.checking = false;
  }
}

export function setLook(on: boolean): void {
  update.look = on;
  write(LOOK, on ? "yes" : "no");
}

export function notNow(): void {
  if (update.release) write(LATER, `${update.release.version} ${Date.now() + WEEK}`);
  update.later = true;
}

/** Download, and go on to the installer unless something is on the stand or
 *  being edited by then: it waits behind "Install" in that case. */
export async function start(): Promise<void> {
  if (!update.release || update.stage !== "offered") return;
  update.error = "";
  update.later = false;
  update.done = update.total = 0;
  update.stage = "downloading";
  try {
    const { Channel } = await import("@tauri-apps/api/core");
    const progress = new Channel<{ done: number; total: number }>();
    progress.onmessage = (p) => { update.done = p.done; update.total = p.total; };
    await call("update_download", { version: update.release.version, progress });
    update.stage = "ready";
  } catch (e) {
    update.stage = "offered";
    update.error = said(e);
    return;
  }
  if (mayInterrupt(route.parts[0]) && document.visibilityState === "visible") await install();
}

export async function install(): Promise<void> {
  if (update.stage !== "ready") return;
  update.error = "";
  update.stage = "installing";
  try {
    await call("update_install");
  } catch (e) {
    update.error = said(e);
    // What was downloaded may be gone (a tablet clears an app's cache): from the start.
    update.stage = "offered";
    return;
  }
  // On Windows and Linux the app is closed by now.  On Android the installer
  // is open over it, and whoever says no there comes back here.
  update.stage = "ready";
}

/** Look at the start, and again in an app that is left open for days. */
export function watch(): () => void {
  if (!shell) return () => {};
  const again = () => { if (document.visibilityState === "visible") void check(); };
  again();
  document.addEventListener("visibilitychange", again);
  return () => document.removeEventListener("visibilitychange", again);
}
