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
import { storedBars, type Preview } from "../editor";
import { barIn, barRect, laidOut, untold, type Marking, type PageIndex, type Placed, type Rect, type ScoreView, type View } from "../marks";
import type { Entry } from "./entries.svelte";
import { paperOf, paperWith, storedIn } from "./papers";
import { aspectOf, svgBoxes, type Boxes } from "./stack";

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
function barsOn(p: Preview, bars: (number | null)[]): string {
  const from = p.starts?.[p.page - 1] ?? 0, to = p.through ?? bars.length;
  return `${p.whose ? `${paperOf(p, p.page)}/` : ""}${from}:${to}:${bars.slice(from, to).join(",")}`;
}
/** The version's first bar after a drawn page, where the page says where it ends. */
function endOf(p: Preview, bars: (number | null)[]): number | undefined {
  if (p.through === undefined) return undefined;
  for (let k = p.through; k < bars.length; k++) { const s = bars[k]; if (s !== null && s !== undefined) return s; }
  return undefined;
}

/** What a page's staves are counted from: of one printed part, over the whole piece, as the server's index has them. */
const staffOver = (p: Preview): number => p.sheets?.[paperOf(p, p.page)]?.staff ?? 0;
/** A page's staves by the version's own bars: one put in since has none. */
const inBars = (got: Boxes, bars: (number | null)[], above = 0): PageIndex["boxes"] => got.boxes.flatMap((b) => {
  const s = bars[b[1]];
  return s === null || s === undefined ? [] : [[b[0], s, b[2] + above, b[3], b[4], b[5], b[6]] as PageIndex["boxes"][number]];
});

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

/** Whether it is still to be told where an anchor's bar is in the version shown, as against gone from it.  (An answer
 *  of the server's speaks of every version a marking is on.) */
const waits = (e: Entry, view: ScoreView, anchor: Marking["anchor"]) => untold(view, anchor) && anchor.surface === "score" && (e.marks.unsure(view.version) || !(anchor.version in view.maps));

const same = (a: unknown[], b: unknown[]) => a.length === b.length && a.every((x, k) => x === b[k]);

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
  private geo = new WeakMap<Preview, { by: (number | null)[]; made: Boxes }>();          // by the version's bar, for a Preview
  private indexes = new Map<string, { at: string; held: Map<number, Preview>; index: PageIndex; bars: Map<number, string> }>();
  private layouts = new Map<string, { index: (PageIndex | null)[]; rev: number; surface: string; hidden: string; version: string;
    maps: unknown[]; pages: Map<number, Placed[]>; unplaced: Marking[] }>();

  /** Whether a page of a drawing has been measured. */
  has(p: Preview): boolean { return !!this.rawOf(p); }
  /** Its staves, where it has been. */
  staves(p: Preview): Boxes | null { return this.rawOf(p); }

  // The page last measured under each number: it is the one on the screen until the next is put on and measured, and
  // the markings stand where they stood on it till then.
  private stood = new Map<string, { page: Preview; printed: string }>();
  private standing(e: Entry, p: Preview): Preview {
    if (this.rawOf(p)) return p;
    const was = this.stood.get(`${e.key}|${p.page}`);
    return was && was.printed === (e.drawing?.printed ?? "") && this.rawOf(was.page) ? was.page : p;
  }

  /** What is written on the page on the screen is stored by this, whatever drawing has come for it since and though
   *  its staves (`got`) were measured only now.  Null where no bar is known on it. */
  viewOn(e: Entry, p: Preview, got: Boxes | null): View | null {
    const version = this.tongue(e, p), raw = this.rawOf(p) ?? got;
    if (!version || !raw) return null;
    const boxes = inBars(raw, storedBars(p, version), staffOver(p)).filter((b) => b[0] === p.page), laid = this.indexOf(e, version, true);
    if (!boxes.length) return null;
    // (the unit what is on the page is drawn in: a piece has one)
    const unit = laid?.boxes.length ? laid.unit : raw.unit;
    return { surface: "score", version, index: { pages: p.pages, width: 1, height: aspectOf(p.svg) ?? 1.414, unit, boxes, numbers: [] }, maps: e.marks.mapsTo(version) };
  }

  /** The pages of an entry placed by: those drawn and held, and those there is only a picture of, whose staves came with it. */
  private pagesOf(e: Entry): Map<number, Preview> {
    const d = e.drawing!, held = d.shown, at = `${d.state}/${d.pages}/${d.placed ?? 0}/${d.printed}`, had = this.all.get(d);
    if (had && had.held === held && had.at === at) return had.pages;
    const pages = new Map<number, Preview>();
    for (let p = 1; p <= (d.pages || 0); p++) {
      const own = held.get(p), by = d.stavesOf?.(p), one = own ?? d.glimpse?.(p);
      if (one && by && !this.raw.has(one)) this.raw.set(one, { ...by, boxes: by.boxes.map((b) => [p, b[1], b[2], b[3], b[4], b[5], b[6]] as PageIndex["boxes"][number]) });
      if (one && !own) pages.set(p, one);
    }
    // (none but those drawn: the very map there is)
    const out = pages.size ? new Map([...held, ...pages]) : held;
    this.all.set(d, { held, at, pages: out });
    return out;
  }
  private all = new WeakMap<object, { held: Map<number, Preview>; at: string; pages: Map<number, Preview> }>();

  /** A page about to be put on the screen: its staves known before it is, so that what is written on it comes with it.
   *  Read off its drawing's text where nobody has (a few ms; with a picture from the worker they came with it). */
  now(e: Entry, page: number): void {
    const p = e.drawing?.shown.get(page);
    // (a page just written keeps the places it had until it is measured after its frame: the press does not wait for it)
    if (!p || e.surface !== "score" || this.rawOf(p) || this.standing(e, p) !== p) return;
    const got = svgBoxes(p.svg, page);
    if (got) this.keep(p, got);
  }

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
  private boxesOf(p: Preview, bars: (number | null)[]): Boxes | null {
    const had = this.geo.get(p);
    if (had?.by === bars) return had.made;
    const got = this.rawOf(p);
    if (!got) return null;
    const made = { boxes: inBars(got, bars, staffOver(p)), unit: got.unit };
    this.geo.set(p, { by: bars, made });
    return made;
  }

  /** The version a page's bars are spoken of in: what is drawn on it is stored
   *  so, and what is stored is placed so.  The entry's, where the page is known
   *  to be that one's and the markings' bars in it have come; for the moment
   *  after a save until then, the version the page was drawn from. */
  private tongue(e: Entry, p: Preview): string {
    if (p.is && (e.marks.knows(p.is) || !p.of || !e.marks.knows(p.of))) return p.is;
    return p.of ?? e.versionId ?? "";
  }
  /** Those of the pages shown: one, but for that moment. */
  private tongues(e: Entry): string[] {
    const out: string[] = [];
    for (const p of e.drawing ? this.pagesOf(e).values() : []) { const v = this.tongue(e, this.standing(e, p)); if (!out.includes(v)) out.push(v); }
    return out.length ? out : [e.versionId ?? ""];
  }

  /** The bars of an entry's pages drawn and measured, as the server's index has
   *  them, in a version's count: a page not known to be counted from it is left out.
   *  `held`: a page not measured yet has the staves of the one before it (the markings; nothing else is placed so). */
  indexOf(e: Entry, version: string | null = e.versionId, stands = false): PageIndex | null {
    const d = e.drawing;
    if (!d || e.surface !== "score") return null;
    const name = `${e.key}|${version}${stands ? "|stands" : ""}`, at = `${this.rev}/${d.state}/${d.pages}/${d.placed ?? 0}`, held = this.pagesOf(e), found = this.indexes.get(name);
    if (found && found.at === at && found.held === held) return found.index;
    const boxes: PageIndex["boxes"] = [], bars = new Map<number, string>(), ends: Record<number, number> = {};
    let unit = 0, tall = 1.414;
    for (const shown of held.values()) {
      const p = stands ? this.standing(e, shown) : shown;
      tall = aspectOf(p.svg) ?? tall;
      if (stands && p === shown && this.rawOf(p)) this.stood.set(`${e.key}|${p.page}`, { page: p, printed: d.printed ?? "" });
      const by = storedBars(p, version), g = this.boxesOf(p, by), on = barsOn(p, by);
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
      const end = endOf(p, by);
      if (end !== undefined) ends[p.page] = end;
    }
    if (!unit && found && boxes.length) unit = found.index.unit;
    // (by page, each page's own order kept: an edit puts the page written last in `held`)
    boxes.sort((a, b) => a[0] - b[0]);
    const made: PageIndex = { pages: d.pages, width: 1, height: tall, unit: unit || 0.03, boxes, numbers: [], ...(Object.keys(ends).length ? { ends } : {}),
      ...(d.whose && d.sheets ? { whose: d.whose, sheets: d.sheets } : {}) };
    // The same object while nothing in it changed: what is laid out by it is not laid out again.
    const index = found && sameIndex(found.index, made) ? found.index : made;
    this.indexes.delete(name);
    this.indexes.set(name, { at, held, index, bars });
    // (one a version: those left behind by a save go)
    const mine = [...this.indexes.keys()].filter((k) => k.startsWith(`${e.key}|`));
    for (const k of mine.slice(0, -6)) this.indexes.delete(k);
    if (stands) for (const k of [...this.stood.keys()]) if (k.startsWith(`${e.key}|`) && !held.has(Number(k.slice(e.key.length + 1)))) this.stood.delete(k);
    return index;
  }

  /** What is on a page is placed, and stored, by this. */
  viewOf(e: Entry, page?: number): View | null {
    if (e.surface === "scan") return { surface: "scan" };
    const p = page === undefined || !e.drawing ? undefined : this.pagesOf(e).get(page);
    return this.viewIn(e, p ? this.tongue(e, this.standing(e, p)) : this.tongues(e)[0]);
  }
  private viewIn(e: Entry, version: string): ScoreView | null {
    const index = this.indexOf(e, version, true);
    return index && version ? { surface: "score", version, index, maps: e.marks.mapsTo(version) } : null;
  }

  /** An entry's markings by page, and those with no bar in this version. */
  layoutOf(e: Entry): { pages: Map<number, Placed[]>; unplaced: Marking[] } {
    // Keyed on what placing depends on: the markings, the entry's surface and
    // layers hidden, and the index (the same object while no staff moved), not
    // the drawing's state, which every write changes (Task 21).
    const spoken = e.surface === "score" ? this.tongues(e) : [], index = spoken.map((v) => this.indexOf(e, v, true)), maps = spoken.map((v) => e.marks.mapsTo(v));
    const hidden = e.hidden.join(), version = `${e.versionId}|${spoken.join()}`;
    let found = this.layouts.get(e.key);
    if (!found || !same(found.index, index) || found.rev !== e.rev || found.surface !== e.surface || found.hidden !== hidden
      || found.version !== version || !same(found.maps, maps)) {
      const view = spoken.length ? this.viewIn(e, spoken[0]) : this.viewOf(e);
      const seen = [...e.marks.live.values()].filter((m) => !e.hidden.includes(m.layer));
      const placed = view ? laidOut(seen, view) : { pages: new Map<number, Placed[]>(), unplaced: [] };
      // Only a marking with no bar in this version is unplaced: a bar on a
      // page not drawn yet has one.
      // (nor while it is not known yet where the other versions' bars are in it)
      const now = view?.surface === "score" && e.versionId ? { ...view, version: e.versionId, maps: e.marks.mapsTo(e.versionId) } : null;
      const unplaced = !now ? placed.unplaced : !e.marks.knows(now.version) ? [] : seen.filter((m) => m.anchor.surface === "score" && barIn(now, m.anchor) === null && !waits(e, now, m.anchor));
      // (each page by what it speaks of)
      if (spoken.length > 1) for (const v of spoken) {
        const other = this.viewIn(e, v), by = other ? laidOut(seen, other).pages : null;
        for (const [page, p] of this.pagesOf(e)) if (this.tongue(e, this.standing(e, p)) === v) { const list = by?.get(page); if (list) placed.pages.set(page, list); else placed.pages.delete(page); }
      }
      // Where the server has not said yet which bar of this version a marking's is, and it cannot be told from here
      // (another device's version): it stays where it stood.  Every one of them was gone until the answer came, and with
      // no network for good.
      if (found) for (const [page, had] of found.pages) {
        const p = e.drawing ? this.pagesOf(e).get(page) : undefined, v = p ? this.tongue(e, this.standing(e, p)) : "";
        if (!p) continue;
        const view = { surface: "score", version: v, maps: e.marks.mapsTo(v) } as ScoreView, here = new Set(seen.map((m) => m.id));
        const stay = had.filter((one) => here.has(one.m.id) && waits(e, view, one.m.anchor));
        if (stay.length) placed.pages.set(page, [...stay, ...(placed.pages.get(page) ?? [])]);
      }
      found = { index, rev: e.rev, surface: e.surface, hidden, version, maps, pages: found ? kept(found.pages, placed.pages) : placed.pages, unplaced };
      this.layouts.set(e.key, found);
    }
    return found;
  }

  /** Put on a page just now: it stands there also where the page has become another version's since the pen came down,
   *  which the server has still to say where that bar is in. */
  stand(e: Entry, one: Placed): void {
    const now = this.layoutOf(e);
    now.pages = new Map(now.pages).set(one.page, [...now.pages.get(one.page) ?? [], one]);
  }

  /** The doubtful bars on a page, as rectangles in page widths. */
  doubtsOn(e: Entry, page: number): Rect[] {
    const index = this.indexOf(e, e.version?.id ?? e.versionId);          // (they are that row's)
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
    if (e.marks.loose?.length) return true;
    return false;
  }
}

/** The bar of the version a page begins with. */
export function firstStoredOn(e: Entry, page: number): number | null {
  const d = e.drawing, k = d?.starts[page - 1];
  if (!d || k === undefined) return null;
  const paper = paperOf(d, page), at = (p: Preview | null | undefined) => (p ? storedIn(p, e.versionId, paper)[k] : undefined);
  return at(d.now(page)) ?? at([...d.shown.values()][0]) ?? k;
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
