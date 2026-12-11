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
import type { Api } from "../api";
import { desk } from "../client.svelte";
import { flat, type Op } from "../editor";
import { Markings, markingsFor, marksSender } from "../markstore";
import { shapeSeen } from "../offline/link.svelte";
import type { PageIndex } from "../marks";
import { ahead, indexPath, remembered } from "../pages";
import { BUILT_IN, inForce, NOTHING, placeOf, printOf, viewOf, type AllPrefs, type Prefs } from "../prefs";
import { loadPrefs } from "../prefstore";
import { step } from "../timing";
import type { Setlist } from "../setlists";
import type { Piece, Version } from "../types";
import { loadBookmark } from "../viewer";
import { readUnsent } from "./autosave.svelte";
import { Drawing } from "./drawing.svelte";
import { keptStore, renewed, type KeptStore } from "./kept";
import { rowUntil } from "./rows";
import { drawingToShare, drawingsOf, entriesOf } from "./shared";

export type Entry = {
  key: string; n: number; pieceId: string; title: string; note: string; piece: Piece | null; versionId: string | null;
  version: Version | null; drawing: Drawing | null; doubts: number[]; scanPages: number;
  /** How many pages it has where it has no drawing yet: from its index. */
  counted: number;
  surface: "score" | "scan"; marks: Markings; rev: number; problem: string; hidden: string[];
};
type Size = { width: number; height: number };

/** The drawings this device keeps, opened once for the whole visit. */
let kept: Promise<KeptStore> | null = null;
const keptOnce = () => (kept ??= keptStore());

/** The edits made here and not sent yet, as autosave kept them on the
 *  device, on the version they were made on: Play shows them too. */
export function keptEdits(pieceId: string): { on: string; ops: Op[] } | null {
  try { const u = readUnsent(localStorage, pieceId); return u ? { on: u.base, ops: flat(u.history) } : null; } catch { return null; }
}

const NOT_SENT = "This piece is on this device only. It can be opened when it has been sent to the server.";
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
  /** The piece itself, as soon as it is here: Edit and Check do not wait for Play's open. */
  row = $state.raw<Piece | null>(null);
  /** What is drawn of a piece besides its version: the edits not sent yet,
   *  on the version they follow.  The screen puts its edit session's in
   *  place of what was kept on the device once it has one. */
  editsOf: (pieceId: string) => { on: string; ops: Op[] } | null = keptEdits;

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
      ahead<Piece>(api, `/api/pieces/${ids.pieceId}`).then((p) => {
        this.row = p;
        // (an older version is not the current one: its row is asked for in `load`)
        if (p.current_version_id && !this.older) ahead(api, `/api/versions/${p.current_version_id}`).catch(() => {});
      }, () => {});
    }
  }

  get setlistId(): string { return this.ids.setlistId ?? ""; }
  get pieceId(): string { return this.ids.pieceId ?? ""; }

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
    return new Drawing({ desk, kept: await keptOnce(), version: on, unsent: () => this.editsOf(pieceId)?.ops ?? [], view: viewOf(print), opens });
  }

  /** How many pages a version has in an entry's print, from its index. */
  private async countOf(e: Entry, versionId: string): Promise<number> {
    return (await remembered<PageIndex>(this.api, indexPath(versionId, this.prof(e)))).pages;
  }

  /** The pages a turn can reach are of these entries, `playing` the one shown:
   *  each that has no drawing gets one, one at a time, the one shown first. */
  reach(playing: number, near: number[]): void {
    for (const n of new Set([playing, ...near])) {
      const e = this.list[n];
      // (the piece played gets one on the original too: Edit opens on it)
      if (!e?.versionId || e.drawing || (e.surface !== "score" && n !== playing) || this.building.has(e.key) || this.closed) continue;
      const key = e.key, versionId = e.versionId;
      this.building.add(key);
      this.made = this.made.then(async () => {
        const k = this.indexOf(key);
        if (k < 0 || this.closed || this.list[k].drawing || this.list[k].versionId !== versionId) return;
        // The piece in the set list again: its drawing, which its edit session edits (`shared.ts`).
        const print = this.prof(this.list[k]);
        const shared = drawingToShare(this.list, this.list[k], versionId, print, (o) => this.printed.get(o));
        if (shared) { this.printed.set(key, print); this.patch(k, { drawing: shared }); return; }
        const drawing = await this.drawingFor(this.list[k], versionId, k === this.playing && !this.older);
        const at = this.indexOf(key);
        if (this.closed || at < 0 || this.list[at].drawing) { drawing.close(); return; }
        this.patch(at, { drawing });
      }).catch(() => {}).finally(() => this.building.delete(key));
    }
    if (playing === this.playing) return;
    const was = this.list[this.playing]?.drawing, now = this.list[playing]?.drawing;
    // (the piece again, on its one drawing: it keeps the device's editor)
    if (was !== now) { was?.focus(false); now?.focus(true); }
    this.playing = playing;
  }

  /** The screen has gone: every drawing lets its pages go. */
  close(): void {
    this.closed = true;
    for (const d of drawingsOf(this.list)) d.close();
  }

  /** A page of a drawing, or its first where that page is not there: the
   *  pages, and where each begins, come with it. */
  private async first(d: Drawing, page: number): Promise<void> {
    try { await d.want(Math.max(1, page)); }
    catch (error) { if (page > 1) await d.want(1); else throw error; }
  }

  private doubtsOf(version: Version): number[] {
    return version.doubts.filter((d) => d.state === "open" && !d.resolved && typeof d.measure === "number").map((d) => d.measure as number);
  }

  private async load(i: number, opened: boolean): Promise<void> {
    const blank = this.list[i];
    try {
      const piece = await remembered<Piece>(this.api, `/api/pieces/${blank.pieceId}`);
      step("open: piece come");
      const versionId = (!this.setlistId && this.ids.versionId) || piece.current_version_id;
      // (an older version opens on its first page, its reading: the place kept is the current version's)
      const bookmark = this.older ? null : loadBookmark(piece.id);
      let drawing: Drawing | null = null, problem = "", counted = 0;
      // The page does not wait for what is marked on it (the doubts); it is
      // taken once the entry has its version, which it can arrive before.
      const versionCome = versionId ? remembered<Version>(this.api, `/api/versions/${versionId}`) : null;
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
      // A piece that is in a set list twice is one set of markings.  (An
      // older version has none: the piece's are shared by its screens, and
      // taking them here would take their callback from the current one.)
      const marks = this.older ? blank.marks : markingsFor(piece.id, () => {
        this.list = this.list.map((e) => (e.pieceId === piece.id ? { ...e, rev: e.rev + 1 } : e));
      });
      if (!this.older) { await marks.recalled(); step("open: markings recalled"); }
      this.patch(i, {
        piece, versionId, title: blank.title || piece.title, scanPages, surface, marks, drawing, counted,
        hidden: bookmark?.hidden ?? [],
        problem: !drawn && !scanPages ? (problem || (piece.unsent && NOT_SENT) || NOT_READ) : "",
      });
      if (!this.older) marks.sync(this.sender({ pieceId: piece.id, versionId }));
      versionCome?.then((version) => {
        const k = this.indexOf(blank.key);
        if (k >= 0 && this.list[k].versionId === versionId) this.patch(k, { version, doubts: this.doubtsOf(version) });
      }, () => {});
    } catch (e) {
      this.patch(i, { problem: (e as Error).message });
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
    let shown = { entry: 0, page: 1 };
    try {
      let wanted: { pieceId: string; title: string; note: string }[];
      // What does not hang on the screen's shape is asked for while that settles
      // (the piece and its version were asked for when the screen was made).
      const prefsCome = loadPrefs(this.api);
      prefsCome.catch(() => {});
      keptOnce();
      // Pages kept from a drawing code that drew differently are let go, and
      // those on screen drawn again, once the device's editor says how it draws.
      void desk.drawnBy().then(async (by) => {
        if (by && await renewed(await keptOnce(), by)) for (const d of drawingsOf(this.list)) void d.redraw();
      }).catch(() => {});
      // The screen first: the pages are drawn in its shape.
      step("open: asked");
      await settled();
      step("open: screen settled");
      this.sheet = measure();
      shapeSeen(this.sheet);
      // The settings first: what a piece opens on and how it is printed are among them.
      try { this.prefsAll = await prefsCome; step("open: settings come"); }
      catch (e) { this.notice = `The viewer's settings could not be fetched (${(e as Error).message}); the built-in ones are in use.`; }
      if (this.setlistId) {
        const setlist = await remembered<Setlist>(this.api, `/api/setlists/${this.setlistId}`);
        this.setlist = setlist;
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
      await Promise.all(this.list.map((_, i) => this.load(i, i === first)));
      const e = this.list[first];
      let page = 1;
      if (!this.setlistId && !this.older && e?.piece) {
        const bookmark = loadBookmark(e.piece.id);
        if (bookmark) {
          page = bookmark.surface === e.surface ? bookmark.page : 1;
          const at = e.surface === "score" && bookmark.bar !== null ? this.pageOfStored(e, bookmark.bar) : null;
          if (at) page = at;
        }
      }
      shown = { entry: first, page };
      const pages = e ? (e.surface === "score" ? e.drawing?.pages || e.counted : e.scanPages) : 0;
      if (!this.setlistId && e?.problem && !pages) this.fatal = e.problem;
    } catch (e) { this.fatal = (e as Error).message; }
    finally { this.loading = false; }
    return shown;
  }

  /** Where the bars of the version are among the drawing's (they differ by
   *  the edits not sent yet): a stored bar's page, or null. */
  pageOfStored(e: Entry, stored: number): number | null {
    const d = e.drawing;
    if (!d || !d.starts.length) return null;
    const origins = [...d.shown.values()][0]?.origins ?? [];
    const at = origins.indexOf(stored);
    return d.pageOf(at < 0 ? stored : at);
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
          this.countOf(e, versionId).then((counted) => {
            const k = this.indexOf(key);
            if (k >= 0 && !this.list[k].drawing && this.list[k].counted !== counted) this.patch(k, { counted });
          }, () => {});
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
