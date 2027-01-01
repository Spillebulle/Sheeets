// The one live drawing of a piece: what Play, Edit and Check all show (the
// one-screen plan, "One drawing").  It is the reading as it stands here, the
// version and the edits not sent yet, drawn page by page by the device's own
// editor or the server (`desk.post` chooses), and kept on the device for next
// time (`kept.ts`).
//
// What it costs is the point of it.  On the owner's tablet a written note took
// 626 ms, about 300 of them markings drawn again, and a mode change 536 ms
// (2026-12-05).  So: a page is drawn only when it is asked for and not here;
// only the pages a turn can reach are asked for (`keepReady`); an edit
// replaces its page and keeps every other page whose bars did not move; a
// saved batch renames what is drawn instead of drawing it again; at most
// sixteen drawings are held in memory.
//
// In the app the piece's other pages are kept on the device as well, before a
// turn can reach them (`fill`): a page turned to that was in no store was
// white for as long as the server took to draw it, 0.6-1 s on the tablet.
import { printAddress, type Desk } from "../desk";
import { parseId, type Op, type Preview } from "../editor";
import { off } from "../measure.svelte";
import { between, whenQuiet } from "../quiet";
import { pageKey, stateKey, type KeptStore } from "./kept";
import type { Boxes } from "./stack";
import { barsOn, originsOf, ownOf, pageWith, paperOf, paperWith, type Laid } from "./papers";
import { spanText } from "./spans";

/** Page drawings held in memory at most, over every drawing (the plan's
 *  memory rule): a set list holds one drawing a piece, and the sixteen are
 *  theirs together (Task 9 fix round 1). */
export const IN_MEMORY = 16;

/** The drawings not closed, which share the sixteen. */
const live = new Set<{ shown: Map<number, Preview> }>();
let clock = 0;

/** Pages put on the device by this screen: counted, so that what gets pages
 *  ready (`nearby.ts`) looks again at those that were not there. */
export const stock = $state({ n: 0 });
/** The pages on their way from the server to the device, by name: asked for once, whoever wants them. */
const coming = new Map<string, Promise<void>>();
/** A saved version's page put on the device, unread. */
export function bringPage(desk: Pick<Desk, "ahead"> & Partial<Pick<Desk, "drawnHere">>, kept: KeptStore, version: string, view: Record<string, string>, page: number, here = false): Promise<void> {
  const key = pageKey(version, printAddress(view), page), had = coming.get(key);
  if (had) return had;
  if (kept.has(key)) return Promise.resolve();
  const work = (async () => { await kept.putText(key, (here && await desk.drawnHere?.(version, view, page)) || await desk.ahead(version, view, page)); stock.n += 1; })().finally(() => coming.delete(key));
  coming.set(key, work);
  return work;
}

/** What the drawing needs of `lib/desk.ts`'s `Desk`. */
export type DeskLike = Pick<Desk, "open" | "ready" | "quick" | "post" | "saved"> & Partial<Pick<Desk, "versions" | "ahead" | "drawnHere" | "openSoon" | "line" | "warm" | "settles" | "settle" | "ruler">>;

/** How long nothing has been pressed before another page of the open piece is
 *  asked for, to be kept.  Longer once edits have made a version here: each
 *  batch makes another, whose pages are other pages. */
export const FILL_QUIET = 3000;
export const FILL_QUIET_EDITING = 15_000;
/** Once Edit is left a version made here has its pages got ready at once: it
 *  is played next, and nobody has drawn them yet.  Opened for the first time
 *  after an edit, a part showed 203 frames with no music in one run of quick
 *  turns, 4.5 s in all (the owner's tablet, 2026-12-22). */
export const FILL_QUIET_EDITED = 400;
/** How long after a press the pages beside its own are drawn again: the
 *  device's worker is busy for a second with each, and the page of a press made
 *  meanwhile waited for it (2.6 s on the owner's tablet, 2026-12-22). */
export const AGAIN_QUIET = 1200;

/** `opens`: lay the version out in the device's editor now.  Only the piece
 *  being played does: a neighbour in a set list is drawn by the server or
 *  from what was kept, until `focus`. */
type Deps = { desk: DeskLike; kept: KeptStore; version: string; unsent: () => Op[]; view: Record<string, string>; opens?: boolean;
  /** Keep the piece's other pages on the device too: the app. */
  fills?: boolean; fillQuiet?: number; againQuiet?: number;
  /** A page is the saved version `is`'s, and its bars are these of `of`: told of each save made here.
   *  Of several printed parts `bars` is null: each counts its own, and where they are is the server's to say. */
  savedAs?: (is: string, of: string, bars: (number | null)[] | null) => void };
type Asked = { page: number; kept: boolean };

/** Whether page `p` holds the very same bars of the stored version as it did. */
function sameBars(was: Laid, now: Laid, p: number): boolean {
  const before = barsOn(was, p), after = barsOn(now, p), k = paperOf(was, p);
  if (!before || !after || k !== paperOf(now, p) || before[0] !== after[0] || before[1] !== after[1]) return false;
  const old = originsOf(was, k), fresh = originsOf(now, k);
  for (let m = before[0]; m < before[1]; m++) if (old[m] !== fresh[m]) return false;
  return true;
}
/** Whether it begins and ends where it did. */
function sameSpan(was: Laid, now: Laid, p: number): boolean {
  const before = barsOn(was, p), after = barsOn(now, p);
  return !!before && !!after && paperOf(was, p) === paperOf(now, p) && before[0] === after[0] && before[1] === after[1];
}

/** What a page says of the whole, as an edit left it: where the pages begin, and its own part's bars. */
function toldOf(got: Preview, now: Laid, page: number): Partial<Preview> {
  const own = ownOf(now, page);
  return { starts: now.starts, origins: got.origins, of: got.of, measures: got.measures, numbers: got.numbers, ...(own ? { ...own, whose: now.whose, sheets: now.sheets } : {}),
    through: barsOn(now, page)?.[1] ?? got.measures };
}

export class Drawing {
  /** The state drawn: the version, and a hash of the edits not sent yet (`stateKey`). */
  state = $state("");
  pages = $state(0);
  /** The first bar of each page, from 0. */
  starts = $state.raw<number[]>([]);
  /** Of a piece of several printed parts: which of them each page is of, and their bars (`papers.ts`). */
  whose = $state.raw<number[] | undefined>(undefined);
  sheets = $state.raw<Preview["sheets"]>(undefined);
  /** The pages drawn and held, by number from 1. */
  shown = $state.raw(new Map<number, Preview>());
  /** The print drawn in (`printAddress`): an edit session draws its pages in the same one. */
  printed = $state("");

  private desk: DeskLike;
  private kept: KeptStore;
  private unsent: () => Op[];
  private version: string;
  private viewNow: Record<string, string>;
  private print: string;
  origins: (number | null)[] = [];
  private ready: number[] = [];                 // the pages a turn can reach
  private queue: Asked[] = [];
  private pumping: Promise<void> | null = null;
  private asking = new Map<string, Promise<Preview>>();
  private order: number[] = [];                 // pages held, the one used longest ago first
  private used = new Map<number, number>();     // when each page held was last used, over every drawing
  private mine = true;                          // the device's editor is laid out for it
  private stale = new Set<number>();            // held from an earlier state, until drawn again
  private stored = new Set<number>();           // held and in the kept store under this state
  private writes: Promise<void> = Promise.resolve();
  private fills: boolean;
  private filling = false;
  private fillQuiet: number;
  private refused = "";                         // a state the server would not draw ahead
  private stopWaiting: () => void = () => {};
  private over = false;
  private againQuiet: number;
  private savedAs: Deps["savedAs"];
  private notAgain: () => void = () => {};
  // Pages no edit since `state` has touched, whose drawings on the device
  // under that state's name are those of this one too (`untouched`).
  private since: { state: string; pages: Set<number>; laid: Laid } | null = null;
  private whole: (page: number) => Partial<Preview> = () => ({});
  private edits = false;                        // Edit is on the screen
  private made = false;                         // a version was made here
  private ids = new Map<number, string>();      // what the store calls each page held (`KeptStore.idOf`)

  constructor(deps: Deps) {
    this.desk = deps.desk;
    this.kept = deps.kept;
    this.unsent = deps.unsent;
    this.version = deps.version;
    this.viewNow = deps.view;
    this.print = printAddress(deps.view);
    this.printed = this.print;
    this.state = stateKey(this.version, this.unsent());
    this.mine = deps.opens !== false;
    this.fills = !!deps.fills;
    this.fillQuiet = deps.fillQuiet ?? FILL_QUIET;
    this.againQuiet = deps.againQuiet ?? AGAIN_QUIET;
    this.savedAs = deps.savedAs;
    live.add(this);
    this.open();
  }

  /** The device's editor laid out for this version and print, when it is
   *  wanted (`Desk.openSoon`); nothing waits for it. */
  private open(): void {
    if (!this.mine) return;
    if (this.desk.openSoon) this.notOpen = this.desk.openSoon(this.version, this.viewNow);
    else Promise.resolve(this.desk.open(this.version, this.viewNow)).catch(() => {});
  }
  private notOpen: () => void = () => {};

  /** This piece is the one played now, or no longer: the one played has the
   *  device's editor, and its ready pages that could not be drawn are asked again. */
  focus(on: boolean): void {
    if (this.mine === on) return;
    this.mine = on;
    if (!on) { this.notOpen(); return; }
    this.open();
    void this.enqueue(this.ready.map((page) => ({ page, kept: true })));
  }

  /** Done with: its pages let go, and no longer counted among the sixteen. */
  close(): void {
    live.delete(this);
    this.over = true;
    this.stopWaiting();
    this.notAgain();
    this.notOpen();
    this.ready = []; this.queue = []; this.order = []; this.used.clear();
    this.shown = new Map(); this.ids.clear();
  }

  /** What is here for a page without waiting (an earlier state's, while it is drawn again). */
  now(page: number): Preview | null {
    return this.shown.get(page) ?? null;
  }

  /** A page is here and drawn for the state there is now. */
  isFresh(page: number): boolean {
    return this.fresh(page);
  }

  /** How the pages are asked for: an edit session asks in the same print. */
  get view(): Record<string, string> {
    return this.viewNow;
  }

  /** A page: held, kept on the device, or drawn. */
  want(page: number): Promise<Preview> {
    return this.ask(page, true);
  }

  /** A page's name in the device's store, as it is drawn now. */
  keyOf(page: number): string { return pageKey(this.state, this.print, page); }
  onDevice(page: number): boolean { return this.kept.has(this.keyOf(page)); }
  /** What the page's pictures are found by without its drawing being read: the
   *  very drawing kept on the device, or none where that is not known to be
   *  the page as it is now (`KeptStore.idOf`). */
  pictureId(page: number): string | null {
    if (off["no-kept"]) return null;
    if (this.shown.has(page)) return this.fresh(page) ? this.ids.get(page) ?? this.untouchedId(page) : null;
    const key = this.keyOf(page), id = this.kept.idOf(key) ?? this.untouchedId(page);
    if (!id || !this.starts.length) return id;
    const span = this.kept.spanOf(key);
    // (kept from before the pages moved: another page's bars are on it)
    return span === null || span === spanText(this.laid, page) ? id : null;
  }
  /** The name of a page no edit has touched, not put under this state's name
   *  yet: the one it had, which it keeps (`carry`).  They are put there one
   *  after the other, and turned to at once after an edit most of a part had
   *  no picture until then. */
  private untouchedId(page: number): string | null {
    const s = this.since;
    if (!s?.pages.has(page)) return null;
    const key = pageKey(s.state, this.print, page), id = this.kept.idOf(key);
    return id && this.kept.spanOf(key) === spanText(s.laid, page) ? id : null;
  }
  /** The picture worker read the page and says which bars it holds. */
  spanIs(page: number, id: string, span: string): void { this.kept.spanIs(this.keyOf(page), id, span); }

  // Where the bars are on a page, by what the device calls its drawing: known with its picture, before
  // the page itself is read, so that what is written on it is on it from the first frame (`places.svelte.ts`).
  private staves = new Map<string, Boxes>();
  /** Counts those that came. */
  placed = $state(0);
  stavesAre(id: string, staves: Boxes): void {
    if (this.staves.has(id)) return;
    this.staves.set(id, staves);
    if (!this.telling) { this.telling = true; queueMicrotask(() => { this.telling = false; if (!this.over) this.placed += 1; }); }
  }
  private telling = false;
  stavesOf(page: number): Boxes | null { const id = this.pictureId(page); return (id && this.staves.get(id)) || null; }
  /** A page there is only a picture of, as far as placing by bar needs one: no drawing, and the staves `stavesOf` has.
   *  (The same object while nothing about it changed.) */
  glimpse(page: number): Preview | null {
    if (this.shown.has(page) || !this.starts.length || !this.stavesOf(page)) return null;
    const on = barsOn(this.laid, page), id = this.pictureId(page)!, had = this.glimpses.get(page);
    if (!on) return null;
    if (had && had.id === id && had.state === this.state && had.starts === this.starts && had.origins === this.origins) return had.as;
    const own = ownOf(this.laid, page), as = { page, pages: this.pages, svg: "", starts: this.starts, origins: own?.origins ?? this.origins, whose: this.whose, sheets: this.sheets,
      through: on[1], measures: own?.measures ?? this.origins.length, numbers: own?.numbers ?? [], of: this.version, is: this.state === this.version ? this.version : undefined } as unknown as Preview;
    this.glimpses.set(page, { id, state: this.state, starts: this.starts, origins: this.origins, as });
    return as;
  }
  private glimpses = new Map<number, { id: string; state: string; starts: number[]; origins: (number | null)[]; as: Preview }>();

  /** Edit is on the screen, or Play or Check: what is got ready waits for nobody there. */
  editing(on: boolean): void {
    if (this.edits === on) return;
    this.edits = on;
    if (!on) { this.stopWaiting(); this.fillSoon(); }
  }

  /** A page a turn may come to soon, got ready: held where it is on the
   *  device, and put there first where it is not and the server has it
   *  drawn (a saved version's).  Nothing is drawn for it here. */
  async bring(page: number): Promise<void> {
    if (this.over || page < 1 || (this.pages && page > this.pages) || off["no-kept"]) return;
    if (this.fresh(page)) { this.touch(page); return; }
    const { state, print, version } = this;
    if (!this.onDevice(page)) {
      if (state !== version || !this.fills || !this.desk.ahead || this.refused === `${state}|${print}`) return;
      if (!(this.since && await this.carry(page))) await bringPage(this.desk as Pick<Desk, "ahead">, this.kept, version, this.viewNow, page, this.made).catch((e) => this.notAhead(e, state, print));
    }
    if (!this.over && this.state === state && this.print === print && this.onDevice(page)) await this.ask(page, true, true).catch(() => {});
  }
  /** The server would not draw a page ahead: not asked again for this state (no connection: at a later turn). */
  private notAhead(error: unknown, state: string, print: string): void { if ((error as { status?: number }).status) this.refused = `${state}|${print}`; }

  /** The pages a turn can reach, the one shown first: asked for in order,
   *  one at a time, and nothing else.  A newer set replaces what is still to ask. */
  keepReady(pages: number[]): void {
    this.ready = [...pages];
    void this.enqueue(pages.map((page) => ({ page, kept: true })));
    this.fillSoon();
  }

  /** The page a bar is on: of several printed parts, a bar of `paper`. */
  pageOf(measure: number, paper = 0): number { return pageWith(this.laid, measure, paper); }

  /** Where the pages begin and whose they are. */
  private get laid(): Laid { return { starts: this.starts, origins: this.origins, whose: this.whose, sheets: this.sheets }; }
  private lay(l: Laid): void { this.starts = l.starts ?? []; this.origins = l.origins ?? []; this.whose = l.whose; this.sheets = l.sheets; }

  /** A press drew its page: that page replaced, and another page kept only
   *  where it begins at the same bar, ends at the same bar and its bars are
   *  the same bars (their places in the stored version).
   *
   *  Where the pages begin cannot show everything an edit reaches: a key put
   *  in at bar 15 changes page 3's music and leaves page 3 beginning where it
   *  did.  So only an edit said to be `local` (notes inside their bars) keeps
   *  a later page; any other keeps only the pages before its own.  An edit to
   *  a page's first bar lets the page before go too, local or not: a tie or a
   *  slur reaches back over the barline.  (The coordinator's ruling, fix
   *  round 1 of Task 7, over the plan's line.)
   *
   *  A page kept is given the edit's whole-piece fields (where the pages
   *  begin, the bars, the flags), so that what is stored of it says what the
   *  drawing now is.  The ready pages let go are asked again.  Nothing is
   *  written to the kept store here: the press is what can least afford it
   *  (`saved` does). */
  edited(got: Preview, opts: { local?: boolean; bars?: number[] | null; parts?: string[] | null } = {}): void {
    // Of several printed parts, a page of one no edit was made in is as it was (`parts`: those edited; null where it may be any).
    const into = opts.parts && got.sheets ? new Set(opts.parts.map((id) => paperWith(got, id))) : null;
    const reached = (p: number) => !into || into.has(paperOf(got, p));
    this.untouched(got, opts.bars ?? null, into && reached);
    this.state = stateKey(this.version, this.unsent());
    if (this.state === this.version) { got.is = this.version; this.tell(got); }
    const was = this.laid, now: Laid = { starts: got.starts ?? was.starts, origins: got.origins, whose: got.whose, sheets: got.sheets };
    const mine = barsOn(now, got.page);
    const at = this.editedBar(got);
    // (no bar known: the page before may have been reached)
    const reachesBack = !mine || at === null || at === mine[0] || !!opts.bars?.includes(mine[0]);
    const held = new Map<number, Preview>();
    for (const [p, page] of this.shown) {
      if (p === got.page || this.stale.has(p)) continue;
      if (reached(p) && ((!opts.local && (p > got.page || paperOf(now, p) !== paperOf(now, got.page))) || (p === got.page - 1 && reachesBack))) continue;
      if (sameBars(was, now, p)) held.set(p, { ...page, pages: got.pages, flags: got.flags, ...toldOf(got, now, p), is: got.is });
    }
    held.set(got.page, got);
    this.ids.clear();
    // past sixteen (the page edited was not held): the oldest go, never it or a ready page
    for (const p of this.order) {
      if (held.size <= IN_MEMORY) break;
      if (p !== got.page && held.has(p) && !this.ready.includes(p)) held.delete(p);
    }
    this.stale.clear();
    this.stored.clear();
    this.order = this.order.filter((p) => held.has(p) && p !== got.page).concat(got.page);
    this.pages = got.pages;
    this.lay(now);
    this.shown = held;
    this.touch(got.page);
    Drawing.makeRoom(this, got.page);
    this.notAgain();
    if (this.ready.some((p) => !held.has(p))) this.notAgain = whenQuiet(() => {
      const again = this.ready.filter((p) => !this.fresh(p));
      // (what the device has under this state's name, or an untouched page's, is the page as it is now.  Pages are perhaps being
      // turned in Play by then: drawn anew, two that no edit was near lost their name and picture as they came on the
      // screen, 0.1-0.5 s late, 2026-12-24)
      if (again.length) void this.enqueue(again.map((page) => ({ page, kept: true })));
    }, this.againQuiet, this.againQuiet);
  }

  /** The edits were saved as a new version: the same drawing under the new
   *  state's name, here and in the kept store.  Nothing is drawn.
   *  `behind`: a press it holds is not on the pages here yet (its page is
   *  still being drawn), and they are not that version's: nothing of them is
   *  kept as its, and their bars stay counted from the version before. */
  saved(newVersion: string, behind = false): Promise<void> {
    const from = this.state;
    this.version = newVersion;
    const to = stateKey(newVersion, this.unsent());
    this.state = to;
    this.made = true;
    const print = this.print;
    this.fillQuiet = Math.max(this.fillQuiet, FILL_QUIET_EDITING);
    if (behind) { this.since = null; this.ids.clear(); this.stored.clear(); return this.writes; }
    if (to === newVersion) this.shown = new Map([...this.shown].map(([p, page]) => [p, this.stale.has(p) ? page : { ...page, is: newVersion }]));
    for (const [p, page] of this.shown) if (!this.stale.has(p) && page.is === newVersion) { this.tell(page); break; }
    const unstored = [...this.shown].filter(([p]) => !this.stored.has(p) && !this.stale.has(p));
    const all = [...this.shown.keys()];
    const before = [...this.shown];
    this.writes = this.writes.then(async () => {
      try {
        if (from !== to) await this.kept.rename(`${from}|`, `${to}|`);
        // (a page no edit touched keeps the drawing it had, and with it its pictures: put down anew it was another
        // drawing, and all of them had to be made again)
        for (const [p, page] of unstored) if (this.state !== to || !(await this.carry(p, to, print))) await this.kept.put(pageKey(to, print, p), page);
        await this.carryAll(to, print);
        if (this.state === to && this.print === print) for (const [p, page] of before) {
          const id = this.shown.get(p) === page && !this.stale.has(p) ? this.kept.idOf(pageKey(to, print, p)) : null;
          if (id) this.ids.set(p, id);
        }
        if (this.state === to && this.print === print) this.stored = new Set(all.filter((p) => this.shown.has(p)));
      } catch (error) { console.warn("The drawing was not kept for next time:", error); }
    });
    this.fillSoon();
    return this.writes;
  }

  /** The reading changed under the drawing (a choice taken, a rebase): the
   *  ready pages drawn again on the new state, those kept on the device
   *  first.  What was shown stays shown until its page is drawn again. */
  async reload(versionId: string): Promise<void> {
    this.version = versionId;
    this.state = stateKey(versionId, this.unsent());
    this.since = null;
    this.ids.clear();
    const state = this.state, print = this.print;
    this.stored.clear();
    for (const p of this.shown.keys()) this.stale.add(p);
    // where the old version's pages began is not where the new one's do:
    // taken again from the first page drawn or kept for it
    this.lay({});
    this.queue = [];
    this.open();
    const ready = [...this.ready];
    const found = off["no-kept"] ? ready.map(() => null)
      : await Promise.all(ready.map((p) => this.kept.get(pageKey(state, print, p)).catch(() => null)));
    if (this.state !== state || this.print !== print) return;
    found.forEach((got, k) => { if (got) this.hold(ready[k], got, true); });
    await this.enqueue(ready.filter((_, k) => !found[k]).map((page) => ({ page, kept: false })));
    if (this.state !== state || this.print !== print || !this.stale.size) return;
    const left = new Map(this.shown);
    for (const p of this.stale) left.delete(p);
    this.stale.clear();
    this.order = this.order.filter((p) => left.has(p));
    this.shown = left;
  }

  /** The code that draws changed: every ready page drawn again. */
  redraw(): Promise<void> { return this.reload(this.version); }

  /** Another print: nothing held is right any more; the ready pages asked again, kept ones first. */
  setView(view: Record<string, string>): void {
    this.viewNow = view;
    this.print = printAddress(view);
    this.printed = this.print;
    this.since = null;
    this.ids.clear();
    this.shown = new Map();
    this.order = [];
    this.stale.clear();
    this.stored.clear();
    this.lay({});
    this.pages = 0;
    this.queue = [];
    this.open();
    void this.enqueue(this.ready.map((page) => ({ page, kept: true })));
  }

  // ---------------------------------------------------------------- inside

  /** Which pages an edit left as they were: `bars` are all it changed, notes
   *  inside those bars and nothing else (null: it may have reached anywhere).
   *  A page keeps its drawing only where it holds the very same bars, and
   *  neither they nor the one before or after them were among those changed
   *  (a tie, a slur, a sign's meaning reach over a barline). */
  private untouched(got: Preview, bars: number[] | null, reached: ((page: number) => boolean) | null): void {
    const was = this.laid, now: Laid = { starts: got.starts ?? was.starts, origins: got.origins, whose: got.whose, sheets: got.sheets };
    this.whole = (page) => ({ pages: got.pages, flags: got.flags, ...toldOf(got, now, page), is: undefined });
    if ((!bars && !reached) || !was.starts!.length) { this.since = null; if (!bars) this.barred = stateKey(this.version, this.unsent()); return; }
    if (!this.since) {
      if (this.barred === this.state) { this.barred = stateKey(this.version, this.unsent()); return; }
      this.since = { state: this.state, pages: new Set(was.starts!.map((_, k) => k + 1)), laid: was };
    }
    for (const p of [...this.since.pages]) {
      const on = barsOn(was, p);
      if (!on || !sameBars(was, now, p) || ((!reached || reached(p)) && (!bars || bars.some((b) => b >= on[0] - 1 && b <= on[1])))) this.since.pages.delete(p);
    }
  }
  // (an edit that may have reached anywhere: no page is known to be as it was until its state is a version)
  private barred = "";

  /** A page no edit has touched put under this state's name too, unread. */
  private async carry(page: number, to = this.state, print = this.print): Promise<boolean> {
    const s = this.since;
    if (!s?.pages.has(page) || s.state === to) return false;
    const key = pageKey(to, print, page);
    if (this.kept.has(key)) return true;
    const done = await this.kept.carry(pageKey(s.state, print, page), key, { ...this.whole(page), page }, spanText(s.laid, page)).catch(() => false);
    if (done) stock.n += 1;
    return done;
  }
  private async carryAll(to: string, print: string): Promise<void> {
    const s = this.since;
    if (!s) return;
    for (const page of [...s.pages]) {
      if (this.since !== s || this.state !== to || this.print !== print) return;
      if (!this.shown.has(page)) await this.carry(page, to, print);
    }
    // (counted from here on, while nothing has been pressed since)
    if (this.since === s && this.state === to && to === this.version) this.since = null;
  }

  /** The pages no turn can reach yet, one at a time and only while nothing is
   *  being pressed: asked of the server, which has a saved version's pages
   *  drawn, and put away without being read here.  Nothing of it is on the
   *  way of a turn or a press. */
  private fillSoon(): void {
    if (!this.fills || this.filling || this.over || !this.desk.ahead || off["no-kept"]) return;
    this.filling = true;
    void this.fill().catch(() => {}).finally(() => { this.filling = false; });
  }

  private async fill(): Promise<void> {
    const began = performance.now();
    for (let first = true; ; first = false) {
      // One after another once begun; a press stops it until nothing has been pressed for as long again.
      const quiet = this.made && !this.edits ? Math.min(FILL_QUIET_EDITED, this.fillQuiet) : this.fillQuiet;
      const { still, stop } = between(quiet, began, first ? Math.min(500, quiet) : 0);
      this.stopWaiting = stop;
      await still;
      await this.pumping;
      await this.writes;
      const page = this.over ? null : this.unkept();
      if (page === null) return;
      const { version, state, print } = this;
      // (this device's own editor has the version it made laid out; the server lays it out first, 10 s on a long part.
      // Not in Edit: a press would wait for the page being drawn)
      try { await bringPage(this.desk as Pick<Desk, "ahead">, this.kept, version, this.viewNow, page, this.made && !this.edits); }
      catch (error) { this.notAhead(error, state, print); return; }
      // (no room for it on the device: asked for again and again)
      if (!this.kept.has(pageKey(state, print, page))) return;
    }
  }

  /** The nearest page not on the device: those after the one shown first. */
  private unkept(): number | null {
    // (with edits not sent, every press is another state; and another piece of a set list has the player)
    if (!this.mine || this.state !== this.version || this.refused === `${this.state}|${this.print}`) return null;
    const at = this.ready[0] ?? 1;
    for (let k = 1; k < this.pages; k++) {
      const page = at + k <= this.pages ? at + k : this.pages - k;
      if (page < 1 || this.kept.has(pageKey(this.state, this.print, page))) continue;
      return page;
    }
    return null;
  }

  /** The bar a press was at: its selection's, else its last operation's
   *  (as `desk.Desk.preview` finds the page to show). */
  private editedBar(got: Preview): number | null {
    const id = got.select?.[0] ? parseId(got.select[0]) : null;
    if (id) return id.measure;
    const last = this.unsent().at(-1);
    const bar = last?.to ?? last?.measure;
    return typeof bar === "number" ? bar : null;
  }

  private fresh(page: number): boolean {
    return this.shown.has(page) && !this.stale.has(page);
  }

  private enqueue(asked: Asked[]): Promise<void> {
    this.queue = asked;
    if (this.pumping) return this.pumping;
    // A pump with nothing to wait for finishes inside this call, before it
    // could be kept: it is kept only if it is still running.  (It used to be
    // kept regardless, finished, and every later page was asked of it and
    // never drawn: Play's pages stopped coming after a choice taken found
    // every page kept, Task 12.)
    let finished = false, pump: Promise<void> | null = null;
    pump = (async () => {
      try {
        for (let next = this.queue.shift(); next; next = this.queue.shift()) {
          if (!this.fresh(next.page)) await this.ask(next.page, next.kept, true).catch(() => {});
        }
      } finally { finished = true; if (this.pumping === pump) this.pumping = null; }
    })();
    if (!finished) this.pumping = pump;
    return pump;
  }

  /** `later`: a page a turn can reach, which gives way to a press's. */
  private ask(page: number, fromKept: boolean, later = false): Promise<Preview> {
    const here = this.shown.get(page);
    if (here && !this.stale.has(page)) { this.touch(page); return Promise.resolve(here); }
    // The state of the edits as they are now, which may be a press ahead of
    // `this.state`: what comes back is kept under the state it was drawn from.
    const version = this.version, view = this.viewNow, print = this.print, ops = this.unsent();
    const state = stateKey(version, ops), key = pageKey(state, print, page);
    const asked = this.asking.get(key);
    if (asked) return asked;
    const current = () => this.state === state && this.print === print;
    const work = (async () => {
      if (fromKept && !off["no-kept"]) {
        await coming.get(key)?.catch(() => {});
        // (a page no edit has touched: drawn already, under the version's name)
        if (this.since && state === this.state && !this.kept.has(key)) await this.carry(page, state, print);
        const id = this.kept.idOf(key);
        const got = await this.kept.get(key).catch(() => null);
        // (a page kept unread is what the server answered: the last one, where there were fewer)
        if (got && (got.page ?? page) === page && !this.movedSince(page, got)) {
          if (current()) { this.hold(page, got, true); this.stored.add(page); const now = this.kept.idOf(key); if (now && (!id || now === id)) this.ids.set(page, now); }   // (no name before: it was only in the app's own files)
          return got;
        }
      }
      const got = await this.desk.post<Preview>(version, "preview", { ops, view, page },
        off["server-draws"] ? { server: true } : later && ops.length ? { later } : undefined);
      if (current()) {
        this.hold(got.page ?? page, got, false);
        const at = got.page ?? page;
        this.writes = this.writes.then(() => this.kept.put(pageKey(state, print, at), got)).then(
          () => {
            if (!current()) return;
            this.stored.add(at);
            const id = this.kept.idOf(pageKey(state, print, at));
            if (id && this.shown.get(at) === got) this.ids.set(at, id);
          }, () => {});
      }
      return got;
    })().finally(() => this.asking.delete(key));
    this.asking.set(key, work);
    return work;
  }

  /** A page drawn for this state held: the oldest let go past sixteen, never a ready page. */
  private hold(page: number, got: Preview, fromKept: boolean): void {
    this.pages = got.pages;
    // (a saved version's page has that version's bars, whatever it was counted from when it was drawn: those kept on the
    // device by an app before 0.9.3 say nothing of it, and were taken for counted from the new version)
    got.of ??= this.version;
    got.is = this.state === this.version ? this.version : undefined;
    this.tell(got);
    // a page kept from last time does not overrule where the pages begin as
    // drawn now: the editor finds a page holding less than thought as it draws
    if (got.starts && (!fromKept || !this.starts.length)) {
      // A page drawn may hold more or less than was thought, and a page
      // held whose bars that moves is drawn again: kept as it was, it
      // showed bars the page before now holds too (the owner, 2026-12-12:
      // a page break taken out, its bars on "end of page 3 and start of page 4").
      const was = this.laid, again: number[] = [];
      const now: Laid = { starts: got.starts, origins: got.origins, whose: got.whose, sheets: got.sheets };
      for (const p of this.shown.keys()) {
        if (p === page || this.stale.has(p)) continue;
        if (!sameSpan({ ...was, origins: now.origins }, now, p)) {
          this.stale.add(p);
          this.stored.delete(p);
          if (this.ready.includes(p)) again.push(p);
        }
      }
      this.lay(now);
      if (again.length) this.askAgain(again);
    }
    if (!fromKept || !this.origins.length) this.origins = got.origins;
    const held = new Map(this.shown);
    held.set(page, got);
    this.ids.delete(page);
    this.stale.delete(page);
    this.touch(page);
    this.shown = held;
    Drawing.makeRoom(this, page);
  }

  private told = "";
  private tell(p: Preview): void {
    if (!p.is || !p.of || p.is === p.of || this.told === p.is) return;
    this.told = p.is;
    this.savedAs?.(p.is, p.of, p.sheets ? null : p.origins);
  }

  /** A page kept that begins or ends elsewhere than the pages now do. */
  private movedSince(page: number, got: Preview): boolean {
    if (!this.starts.length || !got.starts) return false;
    return !sameSpan(got, { ...this.laid, origins: got.origins }, page);
  }

  /** Ready pages drawn again after what is still to ask, not in its place. */
  private askAgain(pages: number[]): void {
    const more = pages.filter((p) => !this.queue.some((q) => q.page === p)).map((page) => ({ page, kept: false }));
    if (this.pumping) this.queue.push(...more);
    else void this.enqueue(more);
  }

  private touch(page: number): void {
    this.order = this.order.filter((p) => p !== page).concat(page);
    this.used.set(page, ++clock);
  }

  /** Past sixteen over every drawing: the page used longest ago goes, one no
   *  turn can reach first, and never the one just drawn. */
  private static makeRoom(keep: Drawing, page: number): void {
    for (;;) {
      let total = 0;
      for (const d of live) total += d.shown.size;
      if (total <= IN_MEMORY) return;
      let gone: [Drawing, number] | null = null, best = [Infinity, Infinity];
      for (const one of live) {
        const d = one as Drawing;
        for (const p of d.shown.keys()) {
          if (d === keep && p === page) continue;
          const rank = [d.ready.includes(p) ? 1 : 0, d.used.get(p) ?? 0];
          if (rank[0] < best[0] || (rank[0] === best[0] && rank[1] < best[1])) { best = rank; gone = [d, p]; }
        }
      }
      if (!gone) return;
      gone[0].letGo(gone[1]);
    }
  }

  private letGo(page: number): void {
    const held = new Map(this.shown);
    held.delete(page);
    this.shown = held;
    this.stored.delete(page); this.stale.delete(page); this.used.delete(page); this.ids.delete(page);
    this.order = this.order.filter((p) => p !== page);
  }
}
