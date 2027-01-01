// Which bar Play's keys follow (`PlayKeys.svelte`).  With playback, the bar
// that plays, else the one it stopped in or was tapped; in free play nothing
// moves by itself, so the bars in view: the first of them, the others' sounds
// offered beside it.  Pure but for the entry's drawing, which it only reads.
import type { Entry } from "./entries.svelte";
import { paperOf } from "./papers";
import { storedBars } from "../editor";
import { firstStoredOn } from "./places.svelte";
import { barsRead } from "./printed";

/** The stored bars on these pages of an entry, from the first up to (not
 *  with) the second; on the original, by the page of it each bar is read from. */
export function barsOnPages(e: Entry, pages: readonly number[]): [number, number] | null {
  if (!pages.length) return null;
  const low = Math.min(...pages);
  if (e.surface === "scan") {
    if (e.version?.printed?.length) return barsRead(e.version.printed, pages);
    const p = e.drawing ? [...e.drawing.shown.values()][0] : null;
    if (!p) return null;
    const bars = storedBars(p, e.versionId).filter((o, i): o is number => o !== null && pages.includes(p.scan_pages[i] ?? -1));
    return bars.length ? [Math.min(...bars), Math.max(...bars) + 1] : null;
  }
  const from = firstStoredOn(e, low);
  if (from === null) return null;
  // (the next printed part counts its bars from its own first)
  const paper = paperOf(e.drawing, low), last = pages.filter((p) => paperOf(e.drawing, p) === paper).reduce((a, b) => Math.max(a, b), low);
  return [from, (paperOf(e.drawing, last + 1) === paper ? firstStoredOn(e, last + 1) : null) ?? Number.MAX_SAFE_INTEGER];
}

/** The bar the keys follow. */
export function followedBar(o: { playback: boolean; playing: number | null; stopped: number | null; inView: [number, number] | null }): number | null {
  if (o.playback) return o.playing ?? o.stopped ?? o.inView?.[0] ?? null;
  return o.inView?.[0] ?? null;
}
