// The markings of one piece on this device: what is there, what has not
// reached the server yet, and undo.
//
// A marking is added or removed, never changed, so nothing here can conflict
// with another device.  Every change goes into a queue first and the queue
// is kept in the browser's storage, so a marking drawn with no network (or a
// tab closed before it was sent) is sent the next time the piece is open.
import { newId, type Marking } from "./marks";

export type Op = { op: "add"; annotation: Marking } | { op: "remove"; id: string };
/** One thing the player did: what it put on the page and what it took off. */
export type Step = { added: Marking[]; removed: Marking[] };
export type Pulled = { cursor: number; added: Marking[]; removed: string[]; maps?: Record<string, (number | null)[]> };

export type Kept = { pending: Op[]; refused: Op[] };

export interface Keeper {
  load(piece: string): Kept;
  save(piece: string, kept: Kept): void;
}

const KEY = "sheeets.marks.";

/** The queue in the browser's storage.  Where storage is blocked the queue
 *  lives for this visit only. */
export const browserKeeper: Keeper = {
  load(piece) {
    try {
      const found = JSON.parse(localStorage.getItem(KEY + piece) ?? "null");
      if (found && Array.isArray(found.pending)) return { pending: found.pending, refused: found.refused ?? [] };
    } catch { /* nothing kept */ }
    return { pending: [], refused: [] };
  },
  save(piece, kept) {
    try {
      if (kept.pending.length || kept.refused.length) localStorage.setItem(KEY + piece, JSON.stringify(kept));
      else localStorage.removeItem(KEY + piece);
    } catch { /* this visit only */ }
  },
};

export type Sender = (ops: Op[], after: number) => Promise<Pulled>;

export class Markings {
  live = new Map<string, Marking>();
  cursor = 0;
  maps: Record<string, (number | null)[]> = {};
  pending: Op[];
  refused: Op[];
  undone: Step[] = [];
  done: Step[] = [];
  /** Why the last send did not go through, or "". */
  trouble = "";
  private sending: Promise<void> | null = null;

  constructor(readonly piece: string, private keeper: Keeper = browserKeeper, public onChange: () => void = () => {}) {
    const kept = keeper.load(piece);
    this.pending = kept.pending;
    this.refused = kept.refused;
    // What was drawn and not yet sent is on the page from the start.
    for (const op of this.pending) this.fold(op);
  }

  private fold(op: Op): void {
    if (op.op === "add") this.live.set(op.annotation.id, op.annotation);
    else this.live.delete(op.id);
  }

  private queue(ops: Op[]): void {
    for (const op of ops) { this.fold(op); this.pending.push(op); }
    this.keeper.save(this.piece, { pending: this.pending, refused: this.refused });
    this.onChange();
  }

  /** Do one thing: it can be undone. */
  act(step: Step): void {
    const removed = step.removed.filter((m) => this.live.has(m.id));
    if (!step.added.length && !removed.length) return;
    this.queue([...removed.map((m): Op => ({ op: "remove", id: m.id })),
                ...step.added.map((m): Op => ({ op: "add", annotation: m }))]);
    this.done.push({ added: step.added, removed });
    this.undone = [];
  }

  /** What a marking that was taken off and put back is called now. */
  private renamed = new Map<string, string>();
  private now(id: string): string {
    for (let next = this.renamed.get(id); next !== undefined; next = this.renamed.get(id)) id = next;
    return id;
  }

  /** The step that takes `step` back.  What it removed comes back as new
   *  markings (a removed id is never used again); the new name is kept, so
   *  that an older step that drew the marking can still find it to undo. */
  private reverse(step: Step): Step {
    const gone = step.added.map((m) => this.live.get(this.now(m.id))).filter((m): m is Marking => !!m);
    const back = step.removed.map((m) => {
      const fresh = { ...m, id: newId() } as Marking;
      this.renamed.set(this.now(m.id), fresh.id);
      return fresh;
    });
    this.queue([...gone.map((m): Op => ({ op: "remove", id: m.id })),
                ...back.map((m): Op => ({ op: "add", annotation: m }))]);
    return { added: back, removed: gone };
  }

  get canUndo(): boolean { return this.done.length > 0; }
  get canRedo(): boolean { return this.undone.length > 0; }

  undo(): Step | null {
    const step = this.done.pop();
    if (!step) return null;
    const reversed = this.reverse(step);
    this.undone.push(reversed);
    return reversed;
  }

  redo(): Step | null {
    const step = this.undone.pop();
    if (!step) return null;
    const reversed = this.reverse(step);
    this.done.push(reversed);
    return reversed;
  }

  /** Take in what the server says has happened.  What is still waiting to
   *  be sent from here stays as this device has it. */
  merge(pulled: Pulled): void {
    for (const m of pulled.added) this.live.set(m.id, m);
    for (const id of pulled.removed) this.live.delete(id);
    for (const op of this.pending) this.fold(op);
    this.cursor = Math.max(this.cursor, pulled.cursor);
    if (pulled.maps) this.maps = pulled.maps;
    this.onChange();
  }

  /**
   * Send what is waiting and take in what is new.  One at a time; a change
   * made while a send is on its way goes with the next.  A send the server
   * could not be reached for leaves the queue as it was.  A send the server
   * refused (it will refuse it every time) is set aside, not thrown away,
   * so the queue behind it can go.
   */
  sync(send: Sender): Promise<void> {
    if (this.sending) return this.sending.then(() => (this.pending.length ? this.sync(send) : undefined));
    const lot = this.pending.slice(0, 500);
    this.sending = send(lot, this.cursor).then((pulled) => {
      this.pending = this.pending.slice(lot.length);
      this.trouble = "";
      this.keeper.save(this.piece, { pending: this.pending, refused: this.refused });
      this.merge(pulled);
    }, (error: { status?: number; message?: string }) => {
      const status = error?.status ?? 0;
      if (lot.length && (status === 422 || status === 413 || status === 404)) {
        this.refused.push(...lot);
        this.pending = this.pending.slice(lot.length);
        this.keeper.save(this.piece, { pending: this.pending, refused: this.refused });
        this.trouble = `${lot.length} marking${lot.length === 1 ? " was" : "s were"} refused by the server and kept on this device: ${error?.message ?? ""}`;
      } else {
        this.trouble = this.pending.length
          ? `${this.pending.length} change${this.pending.length === 1 ? "" : "s"} waiting to be sent. ${error?.message ?? ""}`.trim()
          : "";
      }
      this.onChange();
    }).finally(() => { this.sending = null; });
    return this.sending.then(() => (this.pending.length && !this.trouble ? this.sync(send) : undefined));
  }
}

const opened = new Map<string, Markings>();

/** The markings of a piece for as long as the tab lives: opened again (with
 *  or without a network) they are what they were, undo included. */
export function markingsFor(piece: string, onChange: () => void): Markings {
  let found = opened.get(piece);
  if (!found) { found = new Markings(piece); opened.set(piece, found); }
  found.onChange = onChange;
  return found;
}
