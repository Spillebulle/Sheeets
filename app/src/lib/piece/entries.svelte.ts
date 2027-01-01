// What the piece screen holds: one piece, or a set list from end to end.
// Each entry is a piece with its version, its markings and its one live
// drawing (`drawing.svelte.ts`); the pages, where each begins and where the
// bars are come from that drawing, not from pictures the server drew.
//
// Moved out of the stand (Viewer.svelte, 0.6.2), bodies kept: the same
// questions in the same order, so opening is no slower.  What changed is
// what a piece's pages are: the first page of the entry opened on is asked
// of its drawing, which takes it from what this device kept of it last time
// before asking anybody to draw it.
//
// A set list's other pieces are not drawn at open (Task 9 fix round 1: every
// piece opened the device's editor and drew a page at once).  How many pages
// each has comes from its index, as in 0.6.2; its drawing is made when a turn
// can reach it (`reach`), one at a time, and only the piece played has the
// device's editor.
//
// In the app it opens on what the device has kept (`first.ts`): the piece's
// row, its version, the settings, the set list.  The server is asked behind
// them, and what it says differently is taken in without leaving the page
// (`pieceCame`).
import type { Api } from "../api";
import { desk, shell } from "../client.svelte";
import { askedOn } from "../doubts";
import { flat, type Op } from "../editor";
import { storedIn } from "./papers";
import { Markings, markingsFor, marksSender, savedAs } from "../markstore";
import { printAddress } from "../desk";
import { between } from "../quiet";
import { shapeSeen } from "../offline/link.svelte";
import type { PageIndex } from "../marks";
import { deviceFirst, type First } from "../first";
import { PATIENCE } from "../offline/local";
import { indexPath, remembered } from "../pages";
import { BUILT_IN, inForce, levelOf, NOTHING, placeOf, printOf, viewOf, withLevel, withValues, type AllPrefs, type Overrides, type Prefs, type Scope } from "../prefs";
import { keptPrefs, loadPrefs } from "../prefstore";
import { step } from "../timing";
import type { Setlist } from "../setlists";
import type { Piece, Version } from "../types";
import { loadBookmark } from "../viewer";
import { readUnsent } from "./autosave.svelte";
import { bringPage, Drawing, FILL_QUIET } from "./drawing.svelte";
import { keptOnce, pageKey, renewed, type KeptStore } from "./kept";
import { rowUntil } from "./rows";
import { drawingToShare, drawingsOf, entriesOf } from "./shared";

export type Entry = {
  key: string; n: number; pieceId: string; title: string; note: string; piece: Piece | null; versionId: string | null;
  version: Version | null; drawing: Drawing | null; doubts: { measure: number; part: string | null }[]; scanPages: number;
  /** How many pages it has where it has no drawing yet: from its index. */
  counted: number;
  surface: "score" | "scan"; marks: Markings; rev: number; problem: string; hidden: string[];
};
type Size = { width: number; height: number };

/** The edits made here and not sent yet, as autosave kept them on the
 *  device, on the version they were made on: Play shows them too. */
export function keptEdits(pieceId: string): { on: string; ops: Op[] } | null {
  try { const u = readUnsent(localStorage, pieceId); return u ? { on: u.base, ops: flat(u.history) } : null; } catch { return null; }
}

const NOT_SENT = "This piece is on this device only. It can be opened when it has been sent to the server.";
export const PIECE_GONE = "This piece has been deleted on another device. What is shown is the copy on this one.";
export const LIST_GONE = "This set list has been deleted on another device. What is shown is the copy on this one.";
export const LIST_CHANGED = "This set list was changed on another device. Open it again to play it as it is now.";
/** How long a page of a piece never seen here waits for the server to say what is written on it. */
const MARKS_WAIT = 400;
const NOT_READ = "This piece has not been read yet and has no original to show.";

export class Entries {
  list = $state.raw<Entry[]>([]);
  setlist = $state.raw<Setlist | null>(null);
  // How the viewer behaves: common, this set list's, each piece's (`prefs.ts`).
  prefsAll = $state.raw<AllPrefs>(NOTHING);
  // The size of the screen the pages are laid out for.  Not the stage's: the
  // tray and a keyboard take from that, and the music must not move to other
  // lines because somebody writes on it.
  sheet = $state.raw<Size>({ width: 0, height: 0 });
  loading = $state(true);
  fatal = $state("");
  notice = $state("");
  /** What the server said, asked behind the copy, that the stand does not show: the piece gone, the set list another. */
  away = $state("");
  /** What is in force for each piece being played.  Worked out when asked,
   *  not a `$derived`: a load still running after the screen has gone reads
   *  it, and a derived of a screen that has gone is inert (Task 9, 14 Svelte
   *  warnings in one measuring run).  Stand keeps it in a derived of its own. */
  get effs(): Prefs[] { return this.list.map((e) => inForce(this.prefsAll, this.setlistId || null, e.pieceId).values); }

  private printed = new Map<string, string>();      // the print each entry's drawing is of, by key
  private asking = false;
  private building = new Set<string>();             // entries whose drawing is being made, by key
  private made: Promise<unknown> = Promise.resolve();   // drawings are made one after another
  private playing = -1;                             // the entry played: it has the device's editor
  private closed = false;
  private isOpen: () => void = () => {};
  private opened = new Promise<void>((done) => { this.isOpen = done; });    // the first page is on the stand
  /** The piece itself, as soon as it is here: Edit and Check do not wait for Play's open. */
  row = $state.raw<Piece | null>(null);
  /** What is drawn of a piece besides its version: the edits not sent yet,
   *  on the version they follow.  The screen puts its edit session's in
   *  place of what was kept on the device once it has one. */
  editsOf: (pieceId: string) => { on: string; ops: Op[] } | null = keptEdits;

  /** The piece's current version is another than the one shown, saved on
   *  another device.  Its edits' keeper decides (`Editing.elsewhere`); a
   *  screen with none simply goes over to it. */
  elsewhere: (pieceId: string, versionId: string) => void = (pieceId, versionId) => {
    const i = this.list.findIndex((e) => e.pieceId === pieceId);
    if (i >= 0) void this.versionMade(i, versionId);
  };
  /** The settings to open in before the server is asked: the app's. */
  prefsHere: () => AllPrefs | null = () => (shell ? keptPrefs() : null);
  /** Other settings came: the stand keeps the player on the same music while they are taken in. */
  onprefs: ((take: () => void) => void) | null = null;
  /** What was asked for the opening and answered a moment ago, or not yet:
   *  the screen asks for its piece before the stand does. */
  private asks = new Map<string, Promise<First<unknown>>>();

  /** The set list's entry to open on. */
  readonly start: number;
  /** A version of a piece that is not the current one, opened from its
   *  history (`piece/<id>/play/v/<version>`): played as it is, with none of
   *  the edits not sent yet on it, drawn by the server or from what this
   *  device kept (the device's editor stays laid out for the current
   *  version), with no markings and no place kept (the current version's are
   *  the piece's, and this is not it). */
  readonly older: boolean;

  constructor(private api: Api, private ids: { pieceId?: string; setlistId?: string; versionId?: string; entry?: number }) {
    this.start = ids.entry ?? 0;
    this.older = !!ids.versionId && !ids.setlistId;
    if (this.older) this.editsOf = () => null;
    if (ids.pieceId) {
      this.opening<Piece>(`/api/pieces/${ids.pieceId}`).then(({ value: p }) => {
        this.row = p;
        // (an older version is not the current one: its row is asked for in `load`)
        if (p.current_version_id && !this.older) this.opening(`/api/versions/${p.current_version_id}`).catch(() => {});
      }, () => {});
    }
  }

  get setlistId(): string { return this.ids.setlistId ?? ""; }
  get pieceId(): string { return this.ids.pieceId ?? ""; }

  /** Something the opening needs: from the device where it is there. */
  private opening<T>(path: string): Promise<First<T>> {
    const had = this.asks.get(path) as Promise<First<T>> | undefined;
    if (had) return had;
    const asked = deviceFirst<T>(this.api, path, () => remembered<T>(this.api, path));
    this.asks.set(path, asked);
    const done = () => setTimeout(() => { if (this.asks.get(path) === asked) this.asks.delete(path); }, 2000);
    asked.then(done, done);
    return asked;
  }

  /** The server's row of a piece shown from the copy, where it is another. */
  private pieceCame(now: Piece): void {
    if (this.closed) return;
    const shown = this.list.find((e) => e.pieceId === now.id);
    const keep = (was: string | null) => ({ ...now, current_version_id: was ?? now.current_version_id });
    if (this.row?.id === now.id) this.row = keep(this.row.current_version_id);
    if (!shown) return;
    this.list = this.list.map((e) => (e.pieceId !== now.id ? e
      : { ...e, title: this.setlistId ? e.title : now.title, scanPages: now.scan_pages ?? 0, piece: e.versionId ? keep(e.versionId) : e.piece }));
    if (this.older || !now.current_version_id) return;
    if (!shown.versionId) void this.refreshUnread();
    else if (now.current_version_id !== shown.versionId) this.elsewhere(now.id, now.current_version_id);
  }

  /** How many pages the entries of a piece with no drawing have now. */
  recount(pieceId: string): void {
    for (const e of this.list) {
      if (e.pieceId !== pieceId || e.drawing || !e.versionId) continue;
      const key = e.key, versionId = e.versionId;
      this.countOf(e, versionId).then((counted) => this.counted(key, versionId, counted), () => {});
    }
  }
  private counted(key: string, versionId: string, counted: number): void {
    const k = this.indexOf(key);
    if (k >= 0 && !this.list[k].drawing && this.list[k].versionId === versionId && this.list[k].counted !== counted) this.patch(k, { counted });
  }

  // The settings from the server, while they are asked for behind the copy's,
  // and what was changed here meanwhile: a level is sent whole, so one worked
  // out from the copy would undo what another device set in it.
  private prefsAsked: Promise<AllPrefs | null> | null = null;
  private pressed: { scope: Scope; values: Overrides }[] = [];

  private prefsCame(now: AllPrefs | null): AllPrefs | null {
    this.prefsAsked = null;
    const pressed = this.pressed.splice(0);
    if (!now) return null;
    let all = now;
    for (const { scope, values } of pressed) all = withLevel(all, scope, withValues(levelOf(all, scope), values, scope.level));
    if (this.closed || JSON.stringify(all) === JSON.stringify(this.prefsAll)) return all;
    const take = () => { this.prefsAll = all; this.reprint(this.sheet, all); };
    if (this.onprefs) this.onprefs(take); else take();
    return all;
  }

  /** A setting changed here: every level as it is to be sent from, and the
   *  level, once the server's are known (or have been waited for long enough). */
  async prefsToSend(all: AllPrefs, scope: Scope, values: Overrides, set: Overrides): Promise<{ all: AllPrefs; set: Overrides }> {
    if (!this.prefsAsked) return { all, set };
    this.pressed.push({ scope, values });
    const now = await Promise.race([this.prefsAsked, new Promise<null>((done) => setTimeout(() => done(null), PATIENCE))]);
    return now ? { all: now, set: levelOf(now, scope) } : { all, set };
  }

  /** How a piece is printed: its page size and what is left off it. */
  print(values: Prefs, size: Size = this.sheet): string {
    return printOf(values, placeOf(values, size.width, size.height));
  }
  prof(e: Entry): string { return this.print(this.effs[e.n] ?? BUILT_IN); }

  patch(i: number, changes: Partial<Entry>): void {
    this.list = this.list.map((e, k) => (k === i ? { ...e, ...changes } : e));
  }
  indexOf(key: string): number { return this.list.findIndex((e) => e.key === key); }

  sender(e: { pieceId: string; versionId: string | null }) { return marksSender(this.api, e.pieceId, e.versionId); }

  /** The drawing of one version of an entry, in the print in force for it. */
  private async drawingFor(e: Entry, versionId: string, opens = !this.older): Promise<Drawing> {
    const print = this.prof(e), pieceId = e.pieceId;
    this.printed.set(e.key, print);
    // Edits kept from last time are drawn on the version they were made on
    // (a batch sent since is in it again), so the drawing is what was left.
    const on = this.editsOf(pieceId)?.on ?? versionId;
    return new Drawing({ desk, kept: await keptOnce(), version: on, unsent: () => this.editsOf(pieceId)?.ops ?? [], view: viewOf(print), opens, fills: shell && !this.older,
      ...(this.older ? {} : { savedAs: (is: string, of: string, bars: (number | null)[] | null) => savedAs(pieceId, is, of, bars) }) });
  }

  /** How many pages a version has in an entry's print, from its index. */
  private async countOf(e: Entry, versionId: string): Promise<number> {
    const { value, later } = await this.opening<PageIndex>(indexPath(versionId, this.prof(e)));
    later.then((now) => { if (now) this.counted(e.key, versionId, now.pages); }, () => {});
    return value.pages;
  }

  /** The pages a turn can reach are of these entries, `playing` the one shown:
   *  each that has no drawing gets one, one at a time, the one shown first. */
  reach(playing: number, near: number[]): void {
    const wanted: string[] = [];
    for (const n of new Set([playing, ...near])) {
      const e = this.list[n];
      // (the piece played gets one on the original too: Edit opens on it)
      if (!e?.versionId || e.drawing || (e.surface !== "score" && n !== playing) || this.building.has(e.key) || this.closed) continue;
      this.building.add(e.key);
      wanted.push(e.key);
    }
    // (put in together: one after another the stand was worked out again for each, and a turn
    // came to a piece whose drawing was not made yet)
    if (wanted.length) this.made = this.made.then(async () => {
      let list = this.list;
      const reload: [Drawing, string][] = [], fresh: Drawing[] = [];
      for (const key of wanted) {
        const k = list.findIndex((e) => e.key === key), e = list[k];
        // (the version it is of now: the server may have said another since the turn)
        const versionId = e?.versionId;
        if (!versionId || this.closed || e.drawing) continue;
        // The piece in the set list again: its drawing, which its edit session edits (`shared.ts`).
        const print = this.prof(e);
        let drawing = drawingToShare(list, e, versionId, print, (o) => this.printed.get(o));
        if (drawing) this.printed.set(key, print);
        else {
          drawing = await this.drawingFor(e, versionId, k === this.playing && !this.older);
          fresh.push(drawing);
          const now = this.list.find((x) => x.key === key)?.versionId;
          if (now && now !== versionId && !this.editsOf(e.pieceId)?.ops.length) reload.push([drawing, now]);
        }
        const made = drawing;
        list = list.map((x) => (x.key === key ? { ...x, drawing: made } : x));
      }
      const has = new Map(list.filter((e) => e.drawing).map((e) => [e.key, e.drawing]));
      if (!this.closed) this.list = this.list.map((e) => (!e.drawing && has.get(e.key) ? { ...e, drawing: has.get(e.key)! } : e));
      for (const d of fresh) if (!this.list.some((e) => e.drawing === d)) d.close();
      for (const [d, now] of reload) if (this.list.some((e) => e.drawing === d)) void d.reload(now);
    }).catch(() => {}).finally(() => { for (const key of wanted) this.building.delete(key); });
    if (playing === this.playing) return;
    const was = this.list[this.playing]?.drawing, now = this.list[playing]?.drawing;
    // (the piece again, on its one drawing: it keeps the device's editor)
    if (was !== now) { was?.focus(false); now?.focus(true); }
    this.playing = playing;
  }

  /** A set list opened: what the device lacks of its pages fetched, the piece
   *  played first, then the next and the one before, then the rest, before
   *  the library's own filling (`ahead.ts`, which waits 30 s on a piece's
   *  screen).  One page at a time, none begun within 3 s of a press. */
  private async fillList(): Promise<void> {
    if (!shell || this.older || !this.setlistId) return;
    const kept = await keptOnce(), given = new Set<string>();
    const began = performance.now();
    for (let first = true; ; first = false) {
      const { still, stop } = between(FILL_QUIET, began, first ? 500 : 0);
      this.notFill = stop;
      await still;
      if (this.closed) return;
      const next = this.lacking(kept, given);
      if (!next) return;
      const { version, print, page } = next;
      try { await bringPage(desk, kept, version, viewOf(print), page); }
      catch (error) { if (!(error as { status?: number }).status) return; }
      given.add(`${version}|${print}|${page}`);
    }
  }
  private notFill: () => void = () => {};
  /** The next page of the set list the device has not: counted out from the piece played. */
  private lacking(kept: KeptStore, given: Set<string>): { version: string; print: string; page: number } | null {
    const at = Math.max(0, this.playing), order = [at, at + 1, at - 1, ...this.list.map((_, k) => k)];
    for (const n of order) {
      const e = this.list[n];
      if (!e?.versionId || this.editsOf(e.pieceId)?.ops.length) continue;
      const print = this.prof(e), pages = e.drawing?.pages || e.counted;
      for (let page = 1; page <= pages; page++) {
        if (!given.has(`${e.versionId}|${print}|${page}`) && !kept.has(pageKey(e.versionId, printAddress(viewOf(print)), page))) return { version: e.versionId, print, page };
      }
    }
    return null;
  }

  /** The screen has gone: every drawing lets its pages go. */
  close(): void {
    this.closed = true;
    this.notFill();
    clearTimeout(this.comes);
    for (const d of drawingsOf(this.list)) d.close();
  }

  /** A page of a drawing, or its first where that page is not there: the
   *  pages, and where each begins, come with it. */
  private async first(d: Drawing, page: number): Promise<void> {
    try { await d.want(Math.max(1, page)); }
    catch (error) { if (page > 1) await d.want(1); else throw error; }
  }

  private doubtsOf(version: Version): Entry["doubts"] {
    return version.doubts.filter((d) => d.state === "open" && !d.resolved && typeof d.measure === "number").flatMap((d) => askedOn(d).map((measure) => ({ measure, part: d.part ?? null })));
  }

  /** What came of entries behind the one opened, put in together (`settle`):
   *  each by itself the stand was worked out again for every piece of the
   *  set list, and its opening was as long as the list. */
  private coming: { key: string; changes: Partial<Entry> }[] = [];
  private comes: ReturnType<typeof setTimeout> | undefined;
  private put(key: string, changes: Partial<Entry>, together: boolean): void {
    if (!together) { const k = this.indexOf(key); if (k >= 0) this.patch(k, changes); return; }
    this.coming.push({ key, changes });
    this.comes ??= setTimeout(() => this.settle(), 60);
  }
  private settle(): void {
    clearTimeout(this.comes);
    this.comes = undefined;
    const came = new Map<string, Partial<Entry>>();
    for (const { key, changes } of this.coming.splice(0)) came.set(key, { ...came.get(key), ...changes });
    if (!came.size || this.closed) return;
    const take = () => { this.list = this.list.map((e) => (came.has(e.key) ? { ...e, ...came.get(e.key) } : e)); };
    // (pieces before the one shown: its place among the pages moves)
    if (!this.loading && this.onprefs && this.list.slice(0, Math.max(0, this.playing)).some((e) => came.has(e.key))) this.onprefs(take); else take();
  }

  private async load(i: number, opened: boolean, together = false): Promise<void> {
    const blank = this.list[i];
    try {
      const { value: piece, later, kept: here } = await this.opening<Piece>(`/api/pieces/${blank.pieceId}`);
      step("open: piece come");
      const versionId = (!this.setlistId && this.ids.versionId) || piece.current_version_id;
      // (an older version opens on its first page, its reading: the place kept is the current version's)
      const bookmark = this.older ? null : loadBookmark(piece.id);
      let drawing: Drawing | null = null, problem = "", counted = 0;
      // A piece that is in a set list twice is one set of markings.  (An
      // older version has none: the piece's are shared by its screens, and
      // taking them here would take their callback from the current one.)
      const marks = this.older ? blank.marks : markingsFor(piece.id, () => {
        this.list = this.list.map((e) => (e.pieceId === piece.id ? { ...e, rev: e.rev + 1 } : e));
      });
      // What is written on the piece is asked for beside its page, not after it: the page is shown with it.
      let asked = false;
      const written = this.older ? null : marks.recalled().then(() => {
        step("open: markings recalled");
        if (marks.known || this.closed) return;
        asked = true;
        return marks.sync(this.sender({ pieceId: piece.id, versionId }));
      });
      // The page does not wait for what is marked on it (the doubts); it is
      // taken once the entry has its version, which it can arrive before.
      const versionCome = versionId ? this.opening<Version>(`/api/versions/${versionId}`) : null;
      versionCome?.catch(() => {});
      // A piece that opens on its original shows it without waiting for the
      // reading to be drawn: a 90-page part whose reading the server could
      // not draw kept its original white for 15-19 s on the owner's tablet,
      // waiting for a drawing it did not show (2026-12-11).  Its drawing is
      // made after, by `reach`, as for the other entries of a set list.
      const opens = this.effs[blank.n]?.surface ?? "last";
      const scanFirst = !this.older && opened && !!versionId && (piece.scan_pages ?? 0) > 0
        && (opens === "scan" || (opens === "last" && bookmark?.surface === "scan"));
      if (versionId && opened && !scanFirst) {
        drawing = await this.drawingFor(blank, versionId);
        step("open: drawing made");
        // (the screen went while it was made: an older version left before its first page, review Task 18)
        if (this.closed) { drawing.close(); return; }
        try { await this.first(drawing, bookmark?.surface === "score" ? bookmark.page : 1); step("open: first page drawn"); }
        catch (e) { problem = (e as Error).message; }
      } else if (versionId && !scanFirst) {
        try { counted = await this.countOf(blank, versionId); }
        catch (e) { problem = (e as Error).message; }
      }
      const drawn = (drawing ? drawing.pages : counted) > 0;
      const scanPages = piece.scan_pages ?? 0;
      let surface: "score" | "scan" = this.older ? "score" : opens === "last" ? bookmark?.surface ?? (drawn ? "score" : "scan") : opens;
      if (surface === "score" && !drawn && !scanFirst) surface = "scan";
      if (surface === "scan" && !scanPages && drawn) surface = "score";
      // (never on this device, they come from the server as the page does: a bare page first and its markings after it is
      // what the owner saw, 2027-01-01.  A server that says nothing of them does not keep the music back for long; a piece
      // the device has, whose markings it has too, and the others of a set list, not on the screen, wait for no server)
      if (written && (here || !opened)) await marks.recalled();
      else if (written) {
        let t: ReturnType<typeof setTimeout> | undefined;
        await Promise.race([written, new Promise((go) => { t = setTimeout(go, MARKS_WAIT); })]);
        clearTimeout(t);
      }
      this.put(blank.key, {
        piece, versionId, title: blank.title || piece.title, scanPages, surface, marks, drawing, counted,
        hidden: bookmark?.hidden ?? [],
        problem: !drawn && !scanPages ? (problem || (piece.unsent && NOT_SENT) || NOT_READ) : "",
      }, together);
      if (!this.older && !asked) marks.sync(this.sender({ pieceId: piece.id, versionId }));
      versionCome?.then(({ value: version, later: newer }) => {
        const k = this.indexOf(blank.key), was = this.coming.find((c) => c.key === blank.key && c.changes.versionId)?.changes.versionId ?? this.list[k]?.versionId;
        if (k >= 0 && was === versionId) this.put(blank.key, { version, doubts: this.doubtsOf(version) }, together);
        // (a doubt answered on another device)
        newer.then((row) => { if (row && !this.closed) this.rowCame(piece.id, versionId!, row); }, () => {});
      }, () => {});
      later.then((now) => { if (now) this.pieceCame(now); }, (e) => { if ((e as { status?: number }).status === 404) this.away = PIECE_GONE; });
    } catch (e) {
      this.put(blank.key, { problem: (e as Error).message }, together);
    }
  }

  /**
   * Everything the screen opens on.  `measure` is the size the pages are laid
   * out for, `settled` resolves once the screen has stopped changing size
   * (full screen takes a tablet a few frames), `start` the set list's entry.
   * Resolves to the entry and page to show first.
   */
  async open(measure: () => Size, settled: () => Promise<void>, start: number): Promise<{ entry: number; page: number }> {
    this.loading = true; this.fatal = "";
    let shown = { entry: 0, page: 1 }, rest: number[] = [];
    try {
      let wanted: { pieceId: string; title: string; note: string }[];
      // What does not hang on the screen's shape is asked for while that settles
      // (the piece and its version were asked for when the screen was made).
      const prefsCome = loadPrefs(this.api), here = this.prefsHere();
      prefsCome.catch(() => {});
      // As this device last had them, and the server's once the piece is on the stand.
      if (here) this.prefsAsked = prefsCome.catch(() => null).then((now) => this.opened.then(() => this.prefsCame(now)));
      keptOnce();
      // Pages kept from a drawing code that drew differently are let go, and
      // those on screen drawn again, once the device's editor says how it draws
      // (it is not started for this: `Desk.openSoon`).
      void desk.drawnByOnceUp().then(async (by) => {
        if (by && !this.closed && await renewed(await keptOnce(), by)) for (const d of drawingsOf(this.list)) void d.redraw();
      }).catch(() => {});
      // The screen first: the pages are drawn in its shape.
      step("open: asked");
      await settled();
      step("open: screen settled");
      this.sheet = measure();
      shapeSeen(this.sheet);
      // The settings first: what a piece opens on and how it is printed are among them.
      try { this.prefsAll = here ?? await prefsCome; step("open: settings come"); }
      catch (e) { this.notice = `The viewer's settings could not be fetched (${(e as Error).message}); the built-in ones are in use.`; }
      if (this.setlistId) {
        const { value: setlist, later } = await this.opening<Setlist>(`/api/setlists/${this.setlistId}`);
        this.setlist = setlist;
        // What is being played stays as it is: pages are not moved under a player.
        const order = (l: Setlist) => l.items.map((i) => i.piece_id).join();
        later.then((now) => { if (now && order(now) !== order(setlist)) this.away = LIST_CHANGED; },
          (e) => { if ((e as { status?: number }).status === 404) this.away = LIST_GONE; });
        wanted = setlist.items.map((item) => ({ pieceId: item.piece_id, title: item.title ?? "", note: item.note }));
        if (!wanted.length) { this.fatal = "This set list is empty."; return shown; }
      } else wanted = [{ pieceId: this.pieceId, title: "", note: "" }];
      this.list = wanted.map((w, i) => ({
        key: `${i}:${w.pieceId}`, n: i, ...w, piece: null, versionId: null, version: null, drawing: null, doubts: [], scanPages: 0, counted: 0,
        surface: "score", marks: new Markings(`unopened-${i}`, { load: () => ({ pending: [], refused: [] }), save: () => {} }),
        rev: 0, problem: "", hidden: [],
      }));
      const first = Math.max(0, Math.min(start, this.list.length - 1));
      this.playing = first;
      // The piece opened on, alone: the others behind it, the nearest first, once its page is on the stand.
      // (the next beside it: a turn made the moment the first page shows comes to it)
      const next = this.list[first + 1] ? this.load(first + 1, false, true) : null;
      if (next) this.beside = next;
      await this.load(first, true);
      rest = this.list.map((_, i) => i).filter((i) => i !== first && i !== first + 1).sort((a, b) => Math.abs(a - first) - Math.abs(b - first) || b - a);
      const e = this.list[first];
      let page = 1;
      if (!this.setlistId && !this.older && e?.piece) {
        const bookmark = loadBookmark(e.piece.id);
        if (bookmark) {
          page = bookmark.surface === e.surface ? bookmark.page : 1;
          const at = e.surface === "score" && bookmark.bar !== null ? this.pageOfStored(e, bookmark.bar, bookmark.paper) : null;
          if (at) page = at;
        }
      }
      shown = { entry: first, page };
      const pages = e ? (e.surface === "score" ? e.drawing?.pages || e.counted : e.scanPages) : 0;
      if (!this.setlistId && e?.problem && !pages) this.fatal = e.problem;
    } catch (e) { this.fatal = (e as Error).message; }
    finally { this.loading = false; this.isOpen(); void this.others(rest).then(() => this.fillList()).catch(() => {}); }
    return shown;
  }

  /** The set list's other pieces: how many pages each has, its row, its
   *  markings.  Four at a time, so that the next is here for the first turn. */
  private beside: Promise<unknown> = Promise.resolve();
  private async others(rest: number[]): Promise<void> {
    const left = [...rest];
    const one = async () => { for (let i = left.shift(); i !== undefined && !this.closed; i = left.shift()) await this.load(i, false, true); };
    // (the next piece as soon as it is here)
    await Promise.all([one(), one(), one(), this.beside.then(() => this.settle())]);
    this.settle();
    // (a drawing is next to nothing until a page of it is asked for)
    if (!this.closed && this.list.length > 1) this.reach(this.playing, this.list.map((_, i) => i));
  }

  /** Where the bars of the version are among the drawing's (they differ by
   *  the edits not sent yet): a stored bar's page, or null. */
  pageOfStored(e: Entry, stored: number, paper = 0): number | null {
    const d = e.drawing;
    if (!d || !d.starts.length) return null;
    const first = [...d.shown.values()][0], at = first ? storedIn(first, e.versionId, paper).indexOf(stored) : -1;
    return d.pageOf(at < 0 ? stored : at, paper);
  }

  /** Another size or other settings: each drawing whose print they change
   *  is drawn in the new one.  Says whether any was. */
  reprint(size: Size = this.sheet, prefs: AllPrefs = this.prefsAll): boolean {
    let changed = false;
    const done = new Set<unknown>();          // a drawing two entries share is set to the print once
    for (const e of this.list) {
      if (!e.drawing) {
        // no drawing yet: only how many pages it has in the new print
        if (e.versionId) {
          const key = e.key, versionId = e.versionId;
          this.countOf(e, versionId).then((counted) => this.counted(key, versionId, counted), () => {});
        }
        continue;
      }
      const print = this.print(inForce(prefs, this.setlistId || null, e.pieceId).values, size);
      if (this.printed.get(e.key) === print) continue;
      this.printed.set(e.key, print);
      if (done.has(e.drawing)) continue;
      done.add(e.drawing);
      e.drawing.setView(viewOf(print));
      changed = true;
    }
    return changed;
  }

  // A piece opened before it was read has only its original.  Whether it has
  // been read since is asked when the bar is shown, when the tab is seen
  // again and when the network comes back: never on a timer while a page is
  // being read.  What is on the stand does not change; the reading becomes
  // something that can be chosen.
  async refreshUnread(): Promise<void> {
    if (this.asking || this.loading) return;
    this.asking = true;
    try {
      for (const blank of this.list) {
        if (!blank.piece || blank.versionId) continue;
        try {
          const piece = await this.api.get<Piece>(`/api/pieces/${blank.pieceId}`);
          const versionId = piece.current_version_id;
          if (!versionId) continue;
          // how many pages it has; its drawing is made when a turn can reach it (`reach`)
          const counted = await this.countOf(blank, versionId);
          const version = await this.api.get<Version>(`/api/versions/${versionId}`);
          const i = this.indexOf(blank.key);
          if (i >= 0 && counted) this.patch(i, { piece, versionId, version, doubts: this.doubtsOf(version), counted, problem: "" });
        } catch { /* asked again the next time */ }
      }
    } finally { this.asking = false; }
  }

  /** A version was made of an entry elsewhere (a choice taken, edits saved):
   *  its drawing goes over to it, the pages kept on the device first. */
  async versionMade(i: number, versionId: string): Promise<void> {
    const e = this.list[i];
    if (!e) return;
    const version = await this.api.get<Version>(`/api/versions/${versionId}`).catch(() => null);
    // (a copy of the piece elsewhere in the set list may hold its drawing)
    const had = e.drawing ?? drawingsOf(entriesOf(this.list, e.pieceId).map((k) => this.list[k]))[0] ?? null;
    const drawing = had ?? await this.drawingFor(e, versionId);
    if (had) await drawing.reload(versionId); else await this.first(drawing, 1);
    if (this.indexOf(e.key) < 0) return;
    // Every copy of the piece in a set list: the one drawing, the new version.
    const copies = new Set(entriesOf(this.list, e.pieceId));
    this.list = this.list.map((x, k) => (!copies.has(k) ? x : { ...x, versionId, drawing: x.key === e.key || x.drawing ? drawing : null,
      ...(version ? { version, doubts: this.doubtsOf(version) } : {}), piece: x.piece ? { ...x.piece, current_version_id: versionId } : x.piece }));
    // The markings follow their bars into it: the server's maps to this version.
    e.marks.sync(this.sender({ pieceId: e.pieceId, versionId }));
    if (!version) {
      // (its row is waited for after an undo: fetched again until it comes)
      const still = () => !this.closed && this.list[this.indexOf(e.key)]?.versionId === versionId;
      void rowUntil(() => this.api.get<Version>(`/api/versions/${versionId}`), still).then((row) => { if (row) this.rowCame(e.pieceId, versionId, row); });
    }
  }

  /** A version's row has come: every copy of the piece still on that version takes it. */
  private rowCame(pieceId: string, versionId: string, row: Version): void {
    this.list = this.list.map((x) => (x.pieceId === pieceId && x.versionId === versionId ? { ...x, version: row, doubts: this.doubtsOf(row) } : x));
  }

  /** A batch of edits made a version: the entry is of it, and the drawing,
   *  renamed by the edit session, draws nothing.  Its row and the markings'
   *  bars follow in the background. */
  batchSaved(pieceId: string, versionId: string): void {
    const e = this.list.find((x) => x.pieceId === pieceId);
    if (!e) return;
    // (every copy of the piece in a set list: they share its drawing and its session)
    this.list = this.list.map((x) => (x.pieceId === pieceId ? { ...x, versionId, piece: x.piece ? { ...x.piece, current_version_id: versionId } : x.piece } : x));
    if (this.row?.id === pieceId) this.row = { ...this.row, current_version_id: versionId };
    // Fetched again until it comes (`rowUntil`): Check waits for this row
    // after a choice that moves bars.
    const still = () => !this.closed && this.list[this.indexOf(e.key)]?.versionId === versionId;
    void rowUntil(() => this.api.get<Version>(`/api/versions/${versionId}`), still).then((version) => { if (version) this.rowCame(pieceId, versionId, version); });
    e.marks.sync(this.sender({ pieceId, versionId }));
  }
}
