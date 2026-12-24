// What lies in localStorage, in the safe as well (`safe.ts`): the server and
// who is signed in, without which the copy cannot be opened with no network,
// the edits not sent yet, and the settings of this device.
//
// localStorage was not lost with the databases on 2026-12-24.  It lies in the
// same folder of the WebView's, and is not to be the next.
import { lost, nameOf, type Safe } from "./safe";

const OURS = "sheeets.";
/** Here as long as localStorage is the one that was written to. */
const HERE = "sheeets.here";
const SOON = 400;
/** A setting or the page a piece was left at: written behind the turning. */
const LATER = 4000;
const FIRST = 6000;
const DEAR = /^sheeets\.(token|server|unsent|draft|marks)/;

/** (what the pictures were doing when the app was last closed is of that run alone) */
const ours = (key: string) => key.startsWith(OURS) && key !== HERE && !key.startsWith("sheeets.pictures.");

const keys = (at: Storage) => Array.from({ length: at.length }, (_, i) => at.key(i)!).filter(ours);

/** Before anything reads it.  True where it had been lost and is back: the page starts again. */
export async function localBack(safe: Safe, at: Storage = localStorage): Promise<boolean> {
  try { if (at.getItem(HERE)) return false; } catch { return false; }
  let back = 0;
  // (what is there already was written by this start)
  for (const [, h] of await safe.heads("local").catch(() => [])) {
    if (typeof h.k === "string" && typeof h.v === "string" && at.getItem(h.k) === null) { at.setItem(h.k, h.v); back++; }
  }
  at.setItem(HERE, "1");
  if (back) lost("local");
  return back > 0;
}

/** Every change followed from now on, and what is there copied once. */
export function followLocal(safe: Safe, at: Storage = localStorage): { flush(): Promise<void> } {
  const due = new Set(keys(at));
  const proto = Object.getPrototypeOf(at) as Storage;
  const { setItem, removeItem } = proto;
  let timer: ReturnType<typeof setTimeout> | undefined, when = Infinity, work: Promise<void> = Promise.resolve();
  const written = new Map<string, string>();
  let read: Promise<void> | undefined;
  const all = () => (read ??= safe.heads("local").then((rows) => { for (const [, h] of rows) written.set(String(h.k), String(h.v)); }).catch(() => {}));
  const soon = (ms: number) => {
    const then = Date.now() + ms;
    if (timer && when <= then) return;
    clearTimeout(timer);
    when = then;
    timer = setTimeout(flush, ms);
  };

  const flush = (): Promise<void> => {
    clearTimeout(timer);
    timer = undefined;
    return (work = work.then(async () => {
      await all();
      for (const key of [...due]) {
        due.delete(key);
        const now = at.getItem(key);
        if (now === (written.get(key) ?? null)) continue;
        try {
          if (now === null) { await safe.drop("local", [nameOf(key)]); written.delete(key); }
          else { await safe.put("local", nameOf(key), { k: key, v: now }, null, true); written.set(key, now); }
        } catch { due.add(key); return; }
      }
    }));
  };
  const note = (self: Storage, key: string) => {
    if (self !== at || !ours(String(key))) return;
    due.add(String(key));
    soon(DEAR.test(key) ? SOON : LATER);
  };
  proto.setItem = function (key, value) { setItem.call(this, key, value); note(this, key); };
  proto.removeItem = function (key) { removeItem.call(this, key); note(this, key); };
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") void flush(); });
  soon(FIRST);
  return { flush };
}
