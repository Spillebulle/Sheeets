// What the piece screen holds: one piece, or a set list from end to end.
// Each entry is a piece with its version, its markings and its one live
// drawing (`drawing.svelte.ts`); the pages, where each begins and where the
// bars are come from that drawing, not from pictures the server drew.
//
// Moved out of the stand (Viewer.svelte, 0.6.2), bodies kept: the same
// questions in the same order, so opening is no slower.  What changed is
// what a piece's pages are: the first page of each entry is asked of its
// drawing, which takes it from what this device kept of it last time before
// asking anybody to draw it.
import type { Api } from "../api";
import { desk } from "../client.svelte";
import { flat, loadDraft } from "../editor";
import { Markings, markingsFor, marksSender } from "../markstore";
import { shapeSeen } from "../offline/link.svelte";
import { ahead, remembered } from "../pages";
import { BUILT_IN, inForce, NOTHING, placeOf, printOf, viewOf, type AllPrefs, type Prefs } from "../prefs";
import { loadPrefs } from "../prefstore";
import type { Setlist } from "../setlists";
import type { Piece, Version } from "../types";
import { loadBookmark } from "../viewer";
import { Drawing } from "./drawing.svelte";
import { keptStore, stateKey, type KeptStore } from "./kept";

export type Entry = {
  key: string; n: number; pieceId: string; title: string; note: string; piece: Piece | null; versionId: string | null;
  version: Version | null; drawing: Drawing | null; doubts: number[]; scanPages: number;
  surface: "score" | "scan"; marks: Markings; rev: number; problem: string; hidden: string[];
};
type Size = { width: number; height: number };

/** The drawings this device keeps, opened once for the whole visit. */
let kept: Promise<KeptStore> | null = null;
const keptOnce = () => (kept ??= keptStore());

/** The edits made here and not saved yet: Play shows them too. */
const unsentOf = (versionId: string) => {
  try { return flat(loadDraft(localStorage, versionId)); } catch { return []; }
};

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

  /** The set list's entry to open on. */
  readonly start: number;

  constructor(private api: Api, private ids: { pieceId?: string; setlistId?: string; versionId?: string; entry?: number }) {
    this.start = ids.entry ?? 0;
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
  private async drawingFor(e: Entry, versionId: string): Promise<Drawing> {
    const print = this.prof(e);
    this.printed.set(e.key, print);
    return new Drawing({ desk, kept: await keptOnce(), version: versionId, unsent: () => unsentOf(versionId), view: viewOf(print) });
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

  private async load(i: number): Promise<void> {
    const blank = this.list[i];
    try {
      const piece = await remembered<Piece>(this.api, `/api/pieces/${blank.pieceId}`);
      const versionId = (!this.setlistId && this.ids.versionId) || piece.current_version_id;
      const bookmark = loadBookmark(piece.id);
      let drawing: Drawing | null = null, problem = "";
      // The page does not wait for what is marked on it (the doubts); it is
      // taken once the entry has its version, which it can arrive before.
      const versionCome = versionId ? remembered<Version>(this.api, `/api/versions/${versionId}`) : null;
      versionCome?.catch(() => {});
      if (versionId) {
        drawing = await this.drawingFor(blank, versionId);
        try { await this.first(drawing, bookmark?.surface === "score" ? bookmark.page : 1); }
        catch (e) { problem = (e as Error).message; }
      }
      const drawn = (drawing?.pages ?? 0) > 0;
      const scanPages = piece.scan_pages ?? 0;
      const opens = this.effs[blank.n]?.surface ?? "last";
      let surface: "score" | "scan" = opens === "last" ? bookmark?.surface ?? (drawn ? "score" : "scan") : opens;
      if (surface === "score" && !drawn) surface = "scan";
      if (surface === "scan" && !scanPages && drawn) surface = "score";
      // A piece that is in a set list twice is one set of markings.
      const marks = markingsFor(piece.id, () => {
        this.list = this.list.map((e) => (e.pieceId === piece.id ? { ...e, rev: e.rev + 1 } : e));
      });
      await marks.recalled();
      this.patch(i, {
        piece, versionId, title: blank.title || piece.title, scanPages, surface, marks, drawing,
        hidden: bookmark?.hidden ?? [],
        problem: !drawn && !scanPages ? (problem || (piece.unsent && NOT_SENT) || NOT_READ) : "",
      });
      marks.sync(this.sender({ pieceId: piece.id, versionId }));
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
      // What does not hang on the screen's shape is asked for while that settles.
      const prefsCome = loadPrefs(this.api);
      prefsCome.catch(() => {});
      if (!this.setlistId) ahead<Piece>(this.api, `/api/pieces/${this.pieceId}`).then((p) => { if (p.current_version_id) ahead(this.api, `/api/versions/${p.current_version_id}`).catch(() => {}); }, () => {});
      keptOnce();
      // The screen first: the pages are drawn in its shape.
      await settled();
      this.sheet = measure();
      shapeSeen(this.sheet);
      // The settings first: what a piece opens on and how it is printed are among them.
      try { this.prefsAll = await prefsCome; }
      catch (e) { this.notice = `The viewer's settings could not be fetched (${(e as Error).message}); the built-in ones are in use.`; }
      if (this.setlistId) {
        const setlist = await remembered<Setlist>(this.api, `/api/setlists/${this.setlistId}`);
        this.setlist = setlist;
        wanted = setlist.items.map((item) => ({ pieceId: item.piece_id, title: item.title ?? "", note: item.note }));
        if (!wanted.length) { this.fatal = "This set list is empty."; return shown; }
      } else wanted = [{ pieceId: this.pieceId, title: "", note: "" }];
      this.list = wanted.map((w, i) => ({
        key: `${i}:${w.pieceId}`, n: i, ...w, piece: null, versionId: null, version: null, drawing: null, doubts: [], scanPages: 0,
        surface: "score", marks: new Markings(`unopened-${i}`, { load: () => ({ pending: [], refused: [] }), save: () => {} }),
        rev: 0, problem: "", hidden: [],
      }));
      await Promise.all(this.list.map((_, i) => this.load(i)));
      const first = Math.max(0, Math.min(start, this.list.length - 1));
      const e = this.list[first];
      let page = 1;
      if (!this.setlistId && e?.piece) {
        const bookmark = loadBookmark(e.piece.id);
        if (bookmark) {
          page = bookmark.surface === e.surface ? bookmark.page : 1;
          const at = e.surface === "score" && bookmark.bar !== null ? this.pageOfStored(e, bookmark.bar) : null;
          if (at) page = at;
        }
      }
      shown = { entry: first, page };
      const pages = e ? (e.surface === "score" ? e.drawing?.pages ?? 0 : e.scanPages) : 0;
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
    for (const e of this.list) {
      if (!e.drawing) continue;
      const print = this.print(inForce(prefs, this.setlistId || null, e.pieceId).values, size);
      if (this.printed.get(e.key) === print) continue;
      this.printed.set(e.key, print);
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
          const drawing = await this.drawingFor(blank, versionId);
          await this.first(drawing, 1);
          const version = await this.api.get<Version>(`/api/versions/${versionId}`);
          const i = this.indexOf(blank.key);
          if (i >= 0 && drawing.pages) this.patch(i, { piece, versionId, version, doubts: this.doubtsOf(version), drawing, problem: "" });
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
    const drawing = e.drawing ?? await this.drawingFor(e, versionId);
    if (e.drawing) await drawing.reload(versionId); else await this.first(drawing, 1);
    const k = this.indexOf(e.key);
    if (k < 0) return;
    this.patch(k, { versionId, drawing, ...(version ? { version, doubts: this.doubtsOf(version) } : {}), piece: e.piece ? { ...e.piece, current_version_id: versionId } : e.piece });
    // The markings follow their bars into it: the server's maps to this version.
    e.marks.sync(this.sender({ pieceId: e.pieceId, versionId }));
  }

  /** Back from a screen that may have made a version or left edits unsaved:
   *  the drawing follows what is there now, and draws nothing that did not change. */
  async caughtUp(i: number): Promise<void> {
    const e = this.list[i];
    if (!e?.piece) return;
    const piece = await this.api.get<Piece>(`/api/pieces/${e.pieceId}`).catch(() => null);
    const now = piece?.current_version_id ?? null;
    if (now && now !== e.versionId && !this.ids.versionId) { await this.versionMade(i, now); return; }
    const d = e.drawing, v = e.versionId;
    if (d && v && d.state !== stateOf(v)) await d.reload(v);
  }
}

const stateOf = (versionId: string) => stateKey(versionId, unsentOf(versionId));
