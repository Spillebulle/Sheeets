// Edit's state on the piece screen (Task 12): one edit session for each piece
// edited, on its entry's live drawing, and one autosave for each piece, made
// on first need and kept until the screen closes, so that a press made just
// before Edit is left is still done and sent, and Edit entered again finds
// everything where it was.
//
// A press reaches the device (`Autosave.pressed`, which writes storage at
// once) only after the frame that shows it is painted (carried from Task 11).
// A mode change, leaving the piece and the app going to the background send
// what is unsent at once, after the presses still queued are done; nothing on
// the way to the screen waits for that.
import type { Api } from "../api";
import { desk } from "../client.svelte";
import { flat, type History } from "../editor";
import type { Version } from "../types";
import { Autosave, readUnsent } from "./autosave.svelte";
import { EditSession } from "./editsession.svelte";
import { keptEdits, type Entries, type Entry } from "./entries.svelte";
import { stateKey } from "./kept";

/** What autosave asks when another device saved the piece and the edits here do not plainly go on top. */
export type Asked = { changes: number; at: number; answer: (to: "on-top" | "discard") => void };

/** After the next frame is on the screen (or 50 ms, where none comes). */
export const painted = () => new Promise<void>((done) => {
  const t = setTimeout(done, 50);
  requestAnimationFrame(() => setTimeout(() => { clearTimeout(t); done(); }, 0));
});

export class Editing {
  /** By piece. */
  saves = $state.raw(new Map<string, Autosave>());
  asking = $state.raw<Asked | null>(null);
  private sessions = new Map<string, EditSession>();
  private pending = new Map<string, History>();
  private stop: () => void = () => {};

  constructor(private api: Api, private entries: Entries, pieceId: string) {
    entries.editsOf = (id) => {
      const s = this.sessions.get(id);
      return s ? { on: s.target().version, ops: s.unsent() } : keptEdits(id);
    };
    // Edits kept from last time are sent at once, Edit or not.
    if (pieceId && readUnsent(localStorage, pieceId)) this.autosaveOf(pieceId, "");
    if (typeof window !== "undefined") {
      const away = () => { if (document.visibilityState === "hidden") this.flushAll(); };
      const gone = () => this.flushAll();
      document.addEventListener("visibilitychange", away);
      window.addEventListener("pagehide", gone);
      this.stop = () => { document.removeEventListener("visibilitychange", away); window.removeEventListener("pagehide", gone); };
    }
  }

  autosave(pieceId: string): Autosave | null { return this.saves.get(pieceId) ?? null; }
  session(pieceId: string): EditSession | null { return this.sessions.get(pieceId) ?? null; }

  /** The piece's autosave, made now if it has none: on what it kept, or on `versionId`. */
  autosaveOf(pieceId: string, versionId: string): Autosave {
    const had = this.saves.get(pieceId);
    if (had) return had;
    const a = new Autosave({ api: this.api, storage: localStorage, pieceId, base: { id: versionId } as Version,
      ask: (q) => new Promise((answer) => { this.asking = { ...q, answer: (to) => { this.asking = null; answer(to); } }; }) });
    a.onversion = (id, history, sent, moved) => this.versionMade(pieceId, id, history, sent, moved);
    a.ondropped = (history) => { void this.sessions.get(pieceId)?.dropped(history); };
    this.saves = new Map([...this.saves, [pieceId, a]]);
    return a;
  }

  /** The entry's session, made now if it has none: on the edits autosave
   *  kept, and on the entry's drawing, which is moved to what they are where
   *  it was drawn without them (an old editor's draft taken in). */
  sessionOf(e: Entry): EditSession | null {
    const had = this.sessions.get(e.pieceId);
    if (had) return had;
    if (!e.drawing || !e.versionId || !e.version) return null;
    const a = this.autosaveOf(e.pieceId, e.versionId), kept = a.unsent;
    const baseId = kept?.base ?? e.versionId;
    const base: Version = e.version.id === baseId ? e.version : { ...e.version, id: baseId };
    const s: EditSession = new EditSession({ desk, drawing: e.drawing, base, history: kept?.history, onpush: (h) => this.pressed(e.pieceId, h) });
    s.view = e.drawing.view;
    this.sessions.set(e.pieceId, s);
    if (base !== e.version) this.api.get<Version>(`/api/versions/${baseId}`).then((v) => s.setBase(v), () => {});
    const { version, ops } = s.target();
    if (e.drawing.state !== stateKey(version, ops)) void e.drawing.reload(version);
    return s;
  }

  /** Send what is unsent now, once the presses queued are done: a mode change, leaving. */
  flush(pieceId: string): void {
    const s = this.sessions.get(pieceId), a = this.saves.get(pieceId);
    if (!a) return;
    void (s ? s.idle() : Promise.resolve()).then(() => { this.pressNow(pieceId); void a.flush(); });
  }

  flushAll(): void {
    for (const id of this.saves.keys()) { this.pressNow(id); void this.saves.get(id)!.flush(); this.flush(id); }
  }

  /** The screen has gone: what is unsent is sent, and nothing listens any more. */
  close(): void {
    this.flushAll();
    this.stop();
    for (const a of this.saves.values()) setTimeout(() => a.close(), 0);
  }

  // ------------------------------------------------------------ inside

  private pressed(pieceId: string, h: History): void {
    const first = !this.pending.has(pieceId);
    this.pending.set(pieceId, h);
    if (first) void painted().then(() => this.pressNow(pieceId));
  }

  private pressNow(pieceId: string): void {
    const h = this.pending.get(pieceId);
    if (!h) return;
    this.pending.delete(pieceId);
    this.saves.get(pieceId)?.pressed(h);
  }

  private versionMade(pieceId: string, id: string, history: History, sent: number, moved: boolean): void {
    const s = this.sessions.get(pieceId);
    if (moved) {
      if (s) { s.rebased(id, history); this.api.get<Version>(`/api/versions/${id}`).then((v) => s.setBase(v), () => {}); }
      else void this.entries.list.find((e) => e.pieceId === pieceId)?.drawing?.reload(id);
    } else if (s) void s.saved(id, flat(history).slice(0, sent));
    else {
      // Sent from what was kept, before Edit was opened: the drawing is renamed
      // once the device no longer holds them (autosave clears it next).
      const d = this.entries.list.find((e) => e.pieceId === pieceId)?.drawing;
      if (d) setTimeout(() => void d.saved(id), 0);
    }
    this.entries.batchSaved(pieceId, id);
  }
}
