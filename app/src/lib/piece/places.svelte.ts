// Where the bars are on the pages of the live drawing, for what Play places
// by bar: markings, doubtful bars, the bar heard, a cut that misses a line.
//
// The 0.6.2 stand read this from the server's index of the pictures it drew,
// a whole piece at a time.  The drawing has no such index: each drawn page's
// staves are measured off it once it is in the document (`Page.staffBoxes`,
// the staff lines only), by the page's drawing, and turned into the
// version's own bar numbers (`Preview.origins`).  So an index here holds the
// pages drawn and measured, and a bar the edits not sent yet put in has no
// stored number and carries no marking.
import type { Preview } from "../editor";
import { barIn, barRect, laidOut, type Marking, type PageIndex, type Placed, type Rect, type View } from "../marks";
import type { Entry } from "./entries.svelte";
import { aspectOf } from "./stack";

type Boxes = { boxes: PageIndex["boxes"]; unit: number };

export class Places {
  /** Goes up whenever a page is measured: what is placed by bar is placed again. */
  rev = $state(0);
  private geo = new WeakMap<Preview, Boxes>();
  private indexes = new Map<string, { at: string; held: Map<number, Preview>; index: PageIndex }>();
  private layouts = new Map<string, { key: string; pages: Map<number, Placed[]>; unplaced: Marking[] }>();

  /** Whether a page of a drawing has been measured. */
  has(p: Preview): boolean { return this.geo.has(p); }

  /** A drawn page's staves (as `Page.staffBoxes` gives them, by drawn bar),
   *  kept by the version's bar. */
  keep(p: Preview, got: Boxes): void {
    const boxes = got.boxes.flatMap((b) => {
      const s = p.origins[b[1]];
      return s === null || s === undefined ? [] : [[b[0], s, b[2], b[3], b[4], b[5], b[6]] as PageIndex["boxes"][number]];
    });
    this.geo.set(p, { boxes, unit: got.unit });
    this.rev++;
  }

  /** The bars of an entry's pages drawn and measured, as the server's index has them. */
  indexOf(e: Entry): PageIndex | null {
    const d = e.drawing;
    if (!d || e.surface !== "score") return null;
    const at = `${this.rev}/${d.state}/${d.pages}`, held = d.shown, found = this.indexes.get(e.key);
    if (found && found.at === at && found.held === held) return found.index;
    const boxes: PageIndex["boxes"] = [];
    let unit = 0, tall = 1.414;
    for (const p of held.values()) {
      tall = aspectOf(p.svg) ?? tall;
      const g = this.geo.get(p);
      if (!g) continue;
      boxes.push(...g.boxes);
      unit ||= g.unit;
    }
    const index = { pages: d.pages, width: 1, height: tall, unit: unit || 0.03, boxes, numbers: [] };
    this.indexes.set(e.key, { at, held, index });
    return index;
  }

  viewOf(e: Entry): View | null {
    if (e.surface === "scan") return { surface: "scan" };
    const index = this.indexOf(e);
    return index && e.versionId ? { surface: "score", version: e.versionId, index, maps: e.marks.maps } : null;
  }

  /** An entry's markings by page, and those with no bar in this version. */
  layoutOf(e: Entry): { pages: Map<number, Placed[]>; unplaced: Marking[] } {
    const key = `${e.rev}/${e.surface}/${e.hidden.join()}/${this.rev}/${e.drawing?.state ?? ""}/${e.drawing?.pages ?? 0}`;
    let found = this.layouts.get(e.key);
    if (!found || found.key !== key) {
      const view = this.viewOf(e);
      const seen = [...e.marks.live.values()].filter((m) => !e.hidden.includes(m.layer));
      const placed = view ? laidOut(seen, view) : { pages: new Map<number, Placed[]>(), unplaced: [] };
      // Only a marking with no bar in this version is unplaced: a bar on a
      // page not drawn yet has one.
      const unplaced = view?.surface === "score" ? seen.filter((m) => m.anchor.surface === "score" && barIn(view, m.anchor) === null) : placed.unplaced;
      found = { key, pages: placed.pages, unplaced };
      this.layouts.set(e.key, found);
    }
    return found;
  }

  /** The doubtful bars on a page, as rectangles in page widths. */
  doubtsOn(e: Entry, page: number): Rect[] {
    const index = this.indexOf(e);
    if (!index) return [];
    const out: Rect[] = [];
    for (const measure of e.doubts) {
      const rect = barRect(index, measure);
      if (rect && rect.page === page) out.push(rect);
    }
    return out;
  }

  /** Whether an entry has markings on the reading. */
  marked(e: Entry): boolean {
    void e.rev;
    for (const m of e.marks.live.values()) if (m.anchor.surface === "score") return true;
    return false;
  }
}

/** The bar of the version a page begins with. */
export function firstStoredOn(e: Entry, page: number): number | null {
  const d = e.drawing, k = d?.starts[page - 1];
  if (!d || k === undefined) return null;
  return d.now(page)?.origins[k] ?? [...d.shown.values()][0]?.origins[k] ?? k;
}

/** The first drawn bar at or after `from` printed with this number, else the first anywhere. */
export function barNamed(e: Entry, number: string, from: number): number | null {
  const numbers = [...(e.drawing?.shown.values() ?? [])][0]?.numbers ?? [];
  const wanted = number.trim();
  if (!wanted) return null;
  const after = numbers.findIndex((n, i) => i >= from && n === wanted);
  const k = after >= 0 ? after : numbers.indexOf(wanted);
  return k >= 0 ? k : null;
}
