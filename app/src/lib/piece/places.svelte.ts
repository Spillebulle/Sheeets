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
import { originsOf, paperOf, paperWith } from "./papers";
import { aspectOf } from "./stack";

type Boxes = { boxes: PageIndex["boxes"]; unit: number };
/** Whether two indexes place everything the same: their pages, shape and every staff box. */
export function sameIndex(a: PageIndex, b: PageIndex): boolean {
  if (a.pages !== b.pages || a.height !== b.height || a.unit !== b.unit || a.boxes.length !== b.boxes.length) return false;
  if (JSON.stringify(a.ends ?? {}) !== JSON.stringify(b.ends ?? {})) return false;
  if (a.whose !== b.whose && (a.whose ?? []).join() !== (b.whose ?? []).join()) return false;
  for (let k = 0; k < a.boxes.length; k++) {
    const x = a.boxes[k], y = b.boxes[k];
    for (let j = 0; j < 7; j++) if (x[j] !== y[j]) return false;
  }
  return true;
}

/** Which of the version's bars a drawn page holds, in its order: two pages
 *  with the same say may be placed by the same staves. */
function barsOn(p: Preview): string {
  const from = p.starts?.[p.page - 1] ?? 0, to = p.through ?? p.origins.length;
  return `${p.whose ? `${paperOf(p, p.page)}/` : ""}${from}:${to}:${p.origins.slice(from, to).join(",")}`;
}
/** The version's first bar after a drawn page, where the page says where it ends. */
function endOf(p: Preview): number | undefined {
  if (p.through === undefined) return undefined;
  for (let k = p.through; k < p.origins.length; k++) { const s = p.origins[k]; if (s !== null && s !== undefined) return s; }
  return undefined;
}

const samePlaced = (a: Placed, b: Placed) =>
  a.m === b.m && a.page === b.page && a.x === b.x && a.y === b.y && a.unit === b.unit && a.x2 === b.x2 && a.y2 === b.y2;

/** A page's markings placed again, with the objects placed before where
 *  nothing about them changed, and the page's list itself where nothing on it
 *  did.  Measuring the page a turn brings into reach places every marking
 *  again: as new objects each page's `MarkArt` set each of its items anew and
 *  marked its stroke, colour and path, 659 items a turn on the stress part
 *  (`tools/marks.mjs`, 2026-12-08). */
export function kept(before: Map<number, Placed[]>, now: Map<number, Placed[]>): Map<number, Placed[]> {
  const out = new Map<number, Placed[]>();
  for (const [page, list] of now) {
    const had = before.get(page);
    if (!had) { out.set(page, list); continue; }
    const byId = new Map(had.map((p) => [p.m.id, p]));
    let same = had.length === list.length;
    const merged = list.map((p, i) => {
      const old = byId.get(p.m.id);
      const use = old && samePlaced(old, p) ? old : p;
      if (use !== had[i]) same = false;
      return use;
    });
    out.set(page, same ? had : merged);
  }
  return out;
}

export class Places {
  /** Goes up whenever a page is measured: what is placed by bar is placed again. */
  rev = $state(0);
  // A page's staves as measured (bars as drawn).  An edit makes a new
  // `Preview` of every page it keeps (`Drawing.edited`), with the same
  // drawing: one held before with the same page and drawing lends it its
  // measure (`rawOf`).  Until Task 21 every page was measured again after
  // each write (a picture laid out aside, ~100 ms each at x6) and everything
  // placed by bar was placed again.
  private raw = new WeakMap<Preview, Boxes>();
  private geo = new WeakMap<Preview, Boxes>();          // by the version's bar, for a Preview
  private indexes = new Map<string, { at: string; held: Map<number, Preview>; index: PageIndex; bars: Map<number, string> }>();
  private layouts = new Map<string, { index: PageIndex | null; rev: number; surface: string; hidden: string; version: string | null;
    maps: unknown; pages: Map<number, Placed[]>; unplaced: Marking[] }>();

  /** Whether a page of a drawing has been measured. */
  has(p: Preview): boolean { return !!this.rawOf(p); }

  /** A drawn page's staves (as `Page.staffBoxes` gives them, by drawn bar),
   *  kept by its drawing; turned into the version's bars where it is used. */
  keep(p: Preview, got: Boxes): void {
    this.raw.set(p, got);
    this.geo.delete(p);
    this.rev++;
  }

  /** A page's staves as measured: its own, or those of a page held before
   *  with the same page and the same drawing (the same string, so `===` is
   *  a pointer's comparison). */
  private rawOf(p: Preview): Boxes | null {
    const had = this.raw.get(p);
    if (had) return had;
    for (const { held } of this.indexes.values()) {
      for (const q of held.values()) {
        const r = q !== p && q.page === p.page && q.svg === p.svg ? this.raw.get(q) : undefined;
        if (r) { this.raw.set(p, r); return r; }
      }
    }
    return null;
  }

  /** A page's staves by the version's bar, if its drawing has been measured. */
  private boxesOf(p: Preview): Boxes | null {
    const had = this.geo.get(p);
    if (had) return had;
    const got = this.rawOf(p);
    if (!got) return null;
    // (a page of one printed part: its staves are counted over the whole piece, as the server's index has them)
    const above = p.sheets?.[paperOf(p, p.page)]?.staff ?? 0;
    const boxes = got.boxes.flatMap((b) => {
      const s = p.origins[b[1]];
      return s === null || s === undefined ? [] : [[b[0], s, b[2] + above, b[3], b[4], b[5], b[6]] as PageIndex["boxes"][number]];
    });
    const made = { boxes, unit: got.unit };
    this.geo.set(p, made);
    return made;
  }

  /** The bars of an entry's pages drawn and measured, as the server's index has them. */
  indexOf(e: Entry): PageIndex | null {
    const d = e.drawing;
    if (!d || e.surface !== "score") return null;
    const at = `${this.rev}/${d.state}/${d.pages}`, held = d.shown, found = this.indexes.get(e.key);
    if (found && found.at === at && found.held === held) return found.index;
    const boxes: PageIndex["boxes"] = [], bars = new Map<number, string>(), ends: Record<number, number> = {};
    let unit = 0, tall = 1.414;
    for (const p of held.values()) {
      tall = aspectOf(p.svg) ?? tall;
      const g = this.boxesOf(p), on = barsOn(p);
      // (a page drawn again and not measured yet, the page just written: its
      // staves as they were stand in until it is measured, which it is when
      // it is next shown, as it was not before; so a write that moves no bar
      // places nothing again, and one that does is placed again then.  Only
      // where the page holds the same bars as the page they were measured
      // on: after a bar is put in or taken out they would place a marking,
      // a doubt or the bar heard in the bar that used to be there, which is
      // worse than placing none until the page is measured; Task 21 review)
      const was = g || found?.bars.get(p.page) !== on ? null : found?.index.boxes.filter((b) => b[0] === p.page);
      if (g) { boxes.push(...g.boxes); unit ||= g.unit; bars.set(p.page, on); }
      else if (was?.length) { boxes.push(...was); bars.set(p.page, on); }
      const end = endOf(p);
      if (end !== undefined) ends[p.page] = end;
    }
    if (!unit && found && boxes.length) unit = found.index.unit;
    // (by page, each page's own order kept: an edit puts the page written last in `held`)
    boxes.sort((a, b) => a[0] - b[0]);
    const made: PageIndex = { pages: d.pages, width: 1, height: tall, unit: unit || 0.03, boxes, numbers: [], ...(Object.keys(ends).length ? { ends } : {}),
      ...(d.whose && d.sheets ? { whose: d.whose, sheets: d.sheets } : {}) };
    // The same object while nothing in it changed: what is laid out by it is not laid out again.
    const index = found && sameIndex(found.index, made) ? found.index : made;
    this.indexes.set(e.key, { at, held, index, bars });
    return index;
  }

  viewOf(e: Entry): View | null {
    if (e.surface === "scan") return { surface: "scan" };
    const index = this.indexOf(e);
    return index && e.versionId ? { surface: "score", version: e.versionId, index, maps: e.marks.maps } : null;
  }

  /** An entry's markings by page, and those with no bar in this version. */
  layoutOf(e: Entry): { pages: Map<number, Placed[]>; unplaced: Marking[] } {
    // Keyed on what placing depends on: the markings, the entry's surface and
    // layers hidden, and the index (the same object while no staff moved), not
    // the drawing's state, which every write changes (Task 21).
    const index = e.surface === "score" ? this.indexOf(e) : null, hidden = e.hidden.join(), version = e.versionId, maps = e.marks.maps;
    let found = this.layouts.get(e.key);
    if (!found || found.index !== index || found.rev !== e.rev || found.surface !== e.surface || found.hidden !== hidden
      || found.version !== version || found.maps !== maps) {
      const view = this.viewOf(e);
      const seen = [...e.marks.live.values()].filter((m) => !e.hidden.includes(m.layer));
      const placed = view ? laidOut(seen, view) : { pages: new Map<number, Placed[]>(), unplaced: [] };
      // Only a marking with no bar in this version is unplaced: a bar on a
      // page not drawn yet has one.
      const unplaced = view?.surface === "score" ? seen.filter((m) => m.anchor.surface === "score" && barIn(view, m.anchor) === null) : placed.unplaced;
      found = { index, rev: e.rev, surface: e.surface, hidden, version, maps, pages: found ? kept(found.pages, placed.pages) : placed.pages, unplaced };
      this.layouts.set(e.key, found);
    }
    return found;
  }

  /** The doubtful bars on a page, as rectangles in page widths. */
  doubtsOn(e: Entry, page: number): Rect[] {
    const index = this.indexOf(e);
    if (!index) return [];
    const out: Rect[] = [], paper = paperOf(index, page);
    for (const { measure, part } of e.doubts) {
      if (e.drawing?.sheets && paperWith(e.drawing, part) !== paper) continue;
      const rect = barRect(index, measure, paper);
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
  return d.now(page)?.origins[k] ?? (d.sheets ? originsOf(d, paperOf(d, page)) : [...d.shown.values()][0]?.origins)?.[k] ?? k;
}

/** Every drawn bar printed with this number: where the numbers begin again with a tune there are several.
 *  Of several printed parts, those of `paper`. */
export function barsNamed(e: Entry, number: string, paper = 0): number[] {
  const wanted = number.trim();
  if (!wanted) return [];
  return (e.drawing?.sheets?.[paper]?.numbers ?? [...(e.drawing?.shown.values() ?? [])][0]?.numbers ?? []).flatMap((n, i) => (n === wanted ? [i] : []));
}

/** The first of them at or after `from`, else the first anywhere. */
export function barNamed(e: Entry, number: string, from: number, paper = 0): number | null {
  const all = barsNamed(e, number, paper);
  return all.find((k) => k >= from) ?? all[0] ?? null;
}
