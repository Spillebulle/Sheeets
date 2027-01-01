// A page's markings as finished pictures, made in the picture worker before the
// page is turned to, so that putting them on is one copy in the page's own
// frame (`MarkCanvas.svelte`).  Painted on the page a few at a time they came
// after it (the owner, 2027-01-01: "Drawn notes sometimes takes a bit of time
// to pop up after a page turn").
//
// Kept by the list itself: `places.kept` gives a page the same list for as long
// as nothing on it changed, and another as soon as something did.
import type { Placed } from "./marks";
import type { Paper } from "./viewer";
import { marksPicture } from "./piece/flatpic";
import archivo from "../fonts/Archivo.ttf?url";

export type How = { width: number; height: number; K: number; aspect: number; night: boolean; paper?: Paper; ui: string };
export type MarkPics = { ink: ImageBitmap; glow: ImageBitmap | null };
type Held = { items: readonly Placed[]; how: string; pics: MarkPics | null; come: Promise<MarkPics | null> | null };

/** The page shown, one either side and the one just left: 9 MB each on the tablet, as a page's picture is. */
export const HELD = 4;
let held: Held[] = [];              // the one used longest ago first
const named = (h: How) => JSON.stringify([h.width, h.height, h.K, h.aspect, h.night, h.paper, h.ui]);
const close = (p: MarkPics | null) => { p?.ink.close(); p?.glow?.close(); };
function find(items: readonly Placed[], how: string): Held | undefined {
  const k = held.findIndex((h) => h.items === items && h.how === how);
  if (k < 0) return undefined;
  const [one] = held.splice(k, 1);
  held.push(one);
  return one;
}

/** Those of a page's markings where they are ready. */
export function marksReady(items: readonly Placed[], how: How): MarkPics | null { return find(items, named(how))?.pics ?? null; }

const wordy = (p: Placed) => p.m.kind === "text" || p.m.kind === "stamp";
/** Made ready: null where there is no worker to do it; answered with null where it could not, or they are no longer wanted. */
export function readyMarks(items: readonly Placed[], how: How, highlights: boolean): Promise<MarkPics | null> | null {
  const name = named(how), had = find(items, name);
  if (had) return had.come ?? Promise.resolve(had.pics);
  let asked: Promise<MarkPics | null> | null = null;
  try { asked = marksPicture({ items: items as Placed[], highlights, width: how.width, height: how.height, K: how.K, aspect: how.aspect, night: how.night, paper: how.paper,
    fonts: { ui: how.ui }, face: items.some(wordy) ? { family: "Archivo", url: new URL(archivo, document.baseURI).href } : null }); } catch { /* not to be sent: painted on the page */ }
  if (!asked) return null;
  const one: Held = { items, how: name, pics: null, come: null };
  held.push(one);
  while (held.length > HELD) close(held.shift()!.pics);
  one.come = asked.catch(() => null).then((pics) => {
    one.come = null;
    if (!pics || !held.includes(one)) { close(pics); held = held.filter((h) => h !== one); return null; }
    return (one.pics = pics);
  });
  return one.come;
}

/** The piece's screen has gone, or the graphics chip lost what it held. */
export function forgetMarks(): void { for (const h of held) close(h.pics); held = []; }
