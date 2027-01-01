// The markings of one piece on this device: what is there, what has not
// reached the server yet, and the history of what was done.
//
// A marking is added, taken off, or put back as it was; it is never changed.
// Every change goes into a queue first and the queue is kept in the
// browser's storage, so a marking drawn with no network (or a tab closed
// before it was sent) is sent the next time the piece is open.  The history
// (`history.ts`) goes through the same queue and is kept by the server with
// the piece: undo works after a reload, and on another device.
import {
  jumpPlan, ordered, redoTarget, replay, reversal, taken, undoTarget,
  type Action, type ActionKind, type ActionRecord, type ActionState,
} from "./history";
import type { Api } from "./api";
import { packed, unpacked, worked, type KeptLink, type Link, type Maps } from "./barlinks";
import { newId, type Marking, type Put } from "./marks";

export type Op =
  | { op: "add"; annotation: Marking } | { op: "remove"; id: string } | { op: "restore"; id: string }
  | { op: "action"; action: ActionRecord } | { op: "state"; id: string; state: ActionState };
/** One thing the player did: what it put on the page and what it took off. */
export type Step = { added: Marking[]; removed: Marking[] };
/** What the history says of a step. */
export type Said = { kind: ActionKind; label: string; surface: "score" | "scan"; page: number | null };
export type PulledHistory = { cursor: number; actions: Action[]; held: Record<string, Marking>; more?: boolean };
export type Pulled = {
  cursor: number; added: Marking[]; removed: string[]; maps?: Record<string, (number | null)[]>; history?: PulledHistory;
  /** The version `maps` lead to: the one asked about. */
  of?: string;
};

/** Drawn on a page whose bars are not known yet (it is not drawn, or not measured): where it lies on the page, until it
 *  can be said which bar that is.  It is on the page and on the device meanwhile. */
export type Loose = Put & { removed: string[]; said: Said };

/** `links`: saves made here whose places the server has not told of yet (`barlinks.ts`). */
export type Kept = { pending: Op[]; refused: Op[]; loose?: Loose[]; links?: KeptLink[] };
/** Whether there is nothing in it to keep. */
export const nothingKept = (kept: Kept): boolean => !kept.pending.length && !kept.refused.length && !kept.loose?.length && !kept.links?.length;
/** A piece's markings as last seen, for opening it with no network. */
export type Seen = {
  live: Marking[]; gone: Marking[]; actions: Action[]; more: boolean; cursor: number; past: number;
  maps: Record<string, (number | null)[]>; mapped?: string;
};

export interface Keeper {
  load(piece: string): Kept;
  save(piece: string, kept: Kept): void;
  /** The app keeps what it has seen too; a browser tab does not. */
  keep?(piece: string, seen: Seen | null): void;
  recall?(piece: string): Promise<Seen | undefined>;
}

const KEY = "sheeets.marks.";

/** The queue in the browser's storage.  Where storage is blocked the queue
 *  lives for this visit only. */
export const browserKeeper: Keeper = {
  load(piece) {
    try {
      const found = JSON.parse(localStorage.getItem(KEY + piece) ?? "null");
      if (found && Array.isArray(found.pending)) return { ...found, refused: found.refused ?? [] };
    } catch { /* nothing kept */ }
    return { pending: [], refused: [] };
  },
  save(piece, kept) {
    try {
      if (!nothingKept(kept)) localStorage.setItem(KEY + piece, JSON.stringify(kept));
      else localStorage.removeItem(KEY + piece);
    } catch { /* this visit only */ }
  },
};

/** Send these, and say what has happened since the two cursors (the
 *  markings' and the history's). */
export type Sender = ((ops: Op[], after: number, history: number) => Promise<Pulled>) & { of?: string };

const NONE: Maps = {};

export class Markings {
  live = new Map<string, Marking>();
  /** Markings that are off the page and that a row of the history can put back. */
  gone = new Map<string, Marking>();
  /** The history held here, oldest first, without the dropped rows. */
  actions: Action[] = [];
  /** Whether the server holds rows older than the oldest one here. */
  more = false;
  cursor = 0;
  past = 0;
  maps: Record<string, (number | null)[]> = {};
  /** The version `maps` lead to, where that is known (kept by an app before 0.9.3 it is not), and those of the last few
   *  versions asked about: after a save the pages are still the version before's for a moment. */
  private mapped: string | undefined;
  private held = new Map<string, Maps>();
  /** The saves made here, newest last: those some marking was drawn on, and the last. */
  private links: Link[] = [];
  /** The version the saves of a stay are counted from, where no link says it. */
  private base = "";
  /** Worked out from the links, and not told by the server yet: `true` where everything known before is in it. */
  private own = new Map<string, boolean>();
  /** Whether it is known where the bars of other versions are in this one. */
  knows(version: string): boolean { return this.held.has(version) ? this.own.get(version) !== false : this.mapped === undefined; }
  /** Where they are, by version: none where it is not known. */
  mapsTo(version: string): Maps { return this.held.get(version) ?? (this.mapped === undefined ? this.maps : NONE); }
  /** Whether a bar that is not in them may be there all the same: the server has not said yet. */
  unsure(version: string): boolean { return !this.knows(version) || this.own.has(version); }
  private holdMaps(version: string | undefined): void {
    this.mapped = version;
    if (version === undefined) return;
    this.held.delete(version);
    this.held.set(version, this.maps);
    this.own.delete(version);
    this.letGo();
  }
  // The version a stay in Edit began on is what every save of it is counted from: it never goes.  (Of four it was the
  // first to, at the fifth save, and every marking left the page until the server answered: 2027-01-01.)
  private letGo(): void {
    const base = new Set([this.base, ...this.links.map((l) => l.of)]);
    for (const version of [...this.held.keys()].slice(0, -4)) if (!base.has(version)) { this.held.delete(version); this.own.delete(version); }
  }

  /** A save made `is` of these bars of `of`: where everything is in it is known from now on.  (`bars` null: a piece of
   *  several printed parts.  The server says where they are; until then its pages speak of `of`, which is kept.) */
  link(is: string, of: string, bars: (number | null)[] | null): void {
    if (!bars) { this.base = of; return; }
    if (is === of || (this.held.has(is) && !this.own.has(is)) || this.links.some((l) => l.is === is && l.of === of)) return;
    const used = new Set<string>();
    for (const some of [this.live, this.gone]) for (const m of some.values()) if (m.anchor.surface === "score") used.add(m.anchor.version);
    this.links = [...this.links.filter((l) => l.is !== is && (used.has(l.is) || l.is === this.mapped)), { is, of, bars: [...bars] }];
    this.work();
    this.save();
    this.onChange();
  }
  /** What the links say of the versions the server has not told of; and where the bars of each save are in the others. */
  private work(): void {
    for (const l of this.links) {
      if (this.held.has(l.is) && !this.own.has(l.is)) continue;
      const before = [l.of, ...this.links.filter((o) => o.of === l.of && o.is !== l.is).map((o) => o.is)];
      const whole = before.some((v) => this.held.has(v) && this.knows(v)) || this.mapped === undefined;
      this.held.set(l.is, worked(l, this.links, (v) => this.held.get(v) ?? (this.mapped === undefined ? this.maps : undefined)));
      this.own.set(l.is, whole);
    }
    // (an undo back past a save shows the version before again, with what was drawn on the one after it)
    for (const l of this.links) {
      const had = this.held.get(l.of);
      if (had && !had[l.is]) this.held.set(l.of, { ...had, [l.is]: l.bars });
    }
    this.letGo();
  }
  /** Kept until the server has told of the last of them. */
  private linksKept(): KeptLink[] {
    const last = this.links.at(-1);
    return last && this.own.has(last.is) ? this.links.map(packed) : [];
  }

  /** Drawn where no bar is known yet (`Loose`). */
  loose: Loose[] = [];
  hold(one: Loose): void {
    // (one that lay loose already, moved: it stands for what that one stood for)
    const off = this.loose.filter((had) => one.removed.includes(had.m.id));
    const removed = [...one.removed.filter((id) => !off.some((had) => had.m.id === id)), ...off.flatMap((had) => had.removed)];
    this.loose = [...this.loose.filter((had) => !off.includes(had)), { ...one, removed }];
    this.save();
    this.onChange();
  }
  /** What lies on a page whose bars are known now is put in its bar.  `at`: the marking with its anchor, null where there is still none. */
  settle(page: number, pages: number, at: (one: Loose) => Marking | null): boolean {
    let some = false;
    for (const one of this.loose) {
      if (one.page !== page && !(one.page > pages && page === pages)) continue;
      const made = at(one);
      if (!made) continue;
      // (kept twice for a moment rather than not at all: the same name, so it is one marking)
      this.act({ added: [made], removed: one.removed.flatMap((id) => this.live.get(id) ?? []) }, one.said);
      this.loose = this.loose.filter((o) => o !== one);
      this.save();
      some = true;
    }
    if (some) this.onChange();
    return some;
  }
  private save(): void {
    const links = this.linksKept();
    this.keeper.save(this.piece, { pending: this.pending, refused: this.refused, ...(this.loose.length ? { loose: this.loose } : {}), ...(links.length ? { links } : {}) });
  }
  pending: Op[];
  refused: Op[];
  /** Why the last send did not go through, or "". */
  trouble = "";
  private sending: Promise<void> | null = null;

  constructor(readonly piece: string, private keeper: Keeper = browserKeeper, public onChange: () => void = () => {}) {
    const kept = keeper.load(piece);
    this.pending = kept.pending;
    this.refused = kept.refused;
    this.loose = (kept.loose ?? []).filter((one) => !this.pending.some((op) => op.op === "add" && op.annotation.id === one.m.id));
    this.links = (kept.links ?? []).map(unpacked);
    // What was drawn and not yet sent is on the page from the start.
    for (const op of this.pending) this.fold(op);
    if (this.links.length) { this.mapped = ""; this.work(); }
  }

  /** What is written on the piece is here: this device saw it before, or the server has said. */
  known = false;
  /** What the keeper holds of what was seen is what is here. */
  private seenIs = false;
  private recalling: Promise<void> | null = null;
  /** What this device saw the last time is on the page, and only what is new
   *  since then is asked for.  Before the first `sync`. */
  recalled(): Promise<void> {
    this.recalling ??= (async () => {
      const seen = await this.keeper.recall?.(this.piece).catch(() => undefined);
      if (seen) this.known = true;
      if (!seen || this.cursor || this.past) return;
      for (const m of seen.live) if (!this.live.has(m.id)) this.live.set(m.id, m);
      for (const m of seen.gone) if (!this.live.has(m.id)) this.gone.set(m.id, m);
      this.seenIs = !this.pending.length;
      const mine = this.actions.filter((a) => !seen.actions.some((s) => s.id === a.id));
      this.actions = ordered([...seen.actions, ...mine]);
      Object.assign(this, { more: seen.more, cursor: seen.cursor, past: seen.past, maps: seen.maps });
      this.holdMaps(seen.mapped);
      this.work();
      for (const op of this.pending) this.fold(op);
      this.loose = this.loose.filter((one) => !this.live.has(one.m.id) && !this.gone.has(one.m.id));
      this.onChange();
    })();
    return this.recalling;
  }

  private fold(op: Op): void {
    if (op.op === "add") { this.live.set(op.annotation.id, op.annotation); this.gone.delete(op.annotation.id); }
    else if (op.op === "remove") {
      const body = this.live.get(op.id);
      if (body) { this.gone.set(op.id, body); this.live.delete(op.id); }
    } else if (op.op === "restore") {
      // A marking put back that this device never saw is on the page once the server has said what it is.
      const body = this.gone.get(op.id);
      if (body) { this.live.set(op.id, body); this.gone.delete(op.id); }
    } else if (op.op === "action") {
      if (!this.actions.some((a) => a.id === op.action.id)) {
        this.actions.push({ ...op.action, seq: null, at: op.action.at ?? Date.now() / 1000, state: "done", mine: true });
      }
    } else {
      this.actions = ordered(this.actions.map((a) => (a.id === op.id ? { ...a, state: op.state } : a)));
    }
  }

  private queue(ops: Op[]): void {
    if (ops.length) this.seenIs = false;
    for (const op of ops) { this.fold(op); this.pending.push(op); }
    this.save();
    this.onChange();
  }

  /** Do one thing.  It becomes the newest row of the history, and the rows
   *  that were undone and could have been redone are dropped. */
  act(step: Step, said: Said): Action | null {
    const [was] = step.removed, [made] = step.added;
    if (was && made && made.anchor === was.anchor) {
      // (another size, colour or wording of one that lies loose, or did when it was taken hold of)
      const lies = this.loose.find((one) => one.m.id === was.id), now = this.live.get(was.id);
      if (lies) { this.hold({ ...lies, m: made, removed: [was.id] }); return null; }
      if (now && now.anchor !== was.anchor) step = { ...step, added: [{ ...made, anchor: now.anchor, ...(now.kind === "span" ? { to: now.to, d: now.d } : {}) } as Marking] };
    }
    const removed = step.removed.filter((m) => this.live.has(m.id));
    const lay = this.loose.length;
    if (lay) {
      // (one that lies loose, moved or rubbed out: what it stood for goes with it)
      const off = this.loose.filter((one) => step.removed.some((m) => m.id === one.m.id));
      for (const one of off) for (const id of one.removed) { const m = this.live.get(id); if (m && !removed.includes(m)) removed.push(m); }
      if (off.length) this.loose = this.loose.filter((one) => !off.includes(one));
    }
    if (!step.added.length && !removed.length) { if (lay !== this.loose.length) { this.save(); this.onChange(); } return null; }
    const record: ActionRecord = { id: newId(), ...said, added: step.added.map((m) => m.id), removed: removed.map((m) => m.id), at: Date.now() / 1000 };
    this.queue([
      ...this.actions.filter((a) => a.state === "undone").map((a): Op => ({ op: "state", id: a.id, state: "dropped" })),
      ...removed.map((m): Op => ({ op: "remove", id: m.id })),
      ...step.added.map((m): Op => ({ op: "add", annotation: m })),
      { op: "action", action: record },
    ]);
    return this.actions.find((a) => a.id === record.id) ?? null;
  }

  get canUndo(): boolean { return this.loose.length > 0 || undoTarget(this.actions) !== null; }
  get canRedo(): boolean { return redoTarget(this.actions) !== null; }

  private has = (id: string) => this.live.has(id);

  /** Take back the last row that is done.  `missed`: how many of its
   *  markings something later had already changed. */
  undo(): { action: Action; missed: number } | null {
    const last = this.loose.at(-1);
    if (last) {
      this.loose = this.loose.slice(0, -1);
      this.save();
      this.onChange();
      return { action: { id: newId(), ...last.said, added: [last.m.id], removed: last.removed, at: Date.now() / 1000, seq: null, state: "undone", mine: true }, missed: 0 };
    }
    const action = undoTarget(this.actions);
    if (!action) return null;
    const { ops, missed } = reversal(action, this.has);
    this.queue(ops);
    return { action, missed };
  }

  /** Do again the first row that is undone. */
  redo(): { action: Action; missed: number } | null {
    const action = redoTarget(this.actions);
    if (!action) return null;
    const { ops, missed } = replay(action, this.has);
    this.queue(ops);
    return { action, missed };
  }

  /** Go to the piece as it was just after the row at `index` of the history
   *  held here (-1: before the oldest row held).  Returns how many rows it
   *  took. */
  jump(index: number): number {
    const plan = jumpPlan(this.actions, index);
    const ops: Op[] = [];
    // each step is worked out on the page as the steps before it leave it
    const here = new Set(this.live.keys());
    const live = (id: string) => here.has(id);
    for (const { action, to } of plan) {
      const made = to === "undone" ? reversal(action, live) : replay(action, live);
      for (const op of made.ops) {
        if (op.op === "remove") here.delete(op.id);
        else if (op.op === "restore") here.add(op.id);
        ops.push(op);
      }
    }
    if (ops.length) this.queue(ops);
    return plan.length;
  }

  /** Take in what the server says has happened.  What is still waiting to
   *  be sent from here stays as this device has it. */
  merge(pulled: Pulled): void {
    // Nothing new since it was last kept: not written again.  Every opening
    // of a piece wrote all its markings (84 ms of the tablet's main thread
    // for 5,039 of them, 2026-12-21) to say what was already there.
    const h = pulled.history;
    const nothing = this.seenIs && !pulled.added.length && !pulled.removed.length && pulled.cursor <= this.cursor
      && (!h || (!h.actions.length && !Object.keys(h.held).length && h.cursor <= this.past && (h.more === undefined || h.more === this.more)))
      && (!pulled.maps || (pulled.of === this.mapped && JSON.stringify(pulled.maps) === JSON.stringify(this.maps)));
    for (const m of pulled.added) { this.live.set(m.id, m); this.gone.delete(m.id); }
    for (const id of pulled.removed) {
      const body = this.live.get(id);
      if (body) { this.gone.set(id, body); this.live.delete(id); }
    }
    if (pulled.history) {
      this.actions = taken(this.actions.filter((a) => a.seq !== null || this.pending.some((op) => op.op === "action" && op.action.id === a.id)),
                           pulled.history.actions);
      for (const [id, body] of Object.entries(pulled.history.held)) if (!this.live.has(id)) this.gone.set(id, body);
      this.past = Math.max(this.past, pulled.history.cursor);
      if (pulled.history.more !== undefined) this.more = pulled.history.more;
    }
    for (const op of this.pending) this.fold(op);
    this.cursor = Math.max(this.cursor, pulled.cursor);
    this.known = true;
    if (pulled.maps) {
      const kept = this.linksKept().length;
      this.maps = pulled.maps; this.holdMaps(pulled.of);
      this.work();                                    // (a save made since is worked out from it)
      if (kept && !this.linksKept().length) this.save();
    }
    if (!nothing) this.keeper.keep?.(this.piece, {
      live: [...this.live.values()], gone: [...this.gone.values()], actions: [...this.actions], more: this.more,
      cursor: this.cursor, past: this.past, maps: this.maps, ...(this.mapped ? { mapped: this.mapped } : {}),
    });
    this.seenIs = !!this.keeper.keep && !this.pending.length;
    this.onChange();
  }

  /** Rows older than the oldest held here, fetched and put before it. */
  async older(fetch: (before: number) => Promise<{ actions: Action[]; held: Record<string, Marking>; more: boolean }>): Promise<void> {
    const first = this.actions.find((a) => a.seq !== null)?.seq;
    if (first === undefined || first === null) return;
    const found = await fetch(first);
    this.actions = taken(this.actions, found.actions);
    for (const [id, body] of Object.entries(found.held)) if (!this.live.has(id)) this.gone.set(id, body);
    this.more = found.more;
    this.seenIs = false;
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
    // (asked for another version meanwhile, a save made since: its places are asked for too.  They were not, and came
    // with the next marking drawn)
    if (this.sending) return this.sending.then(() => (this.pending.length || (send.of && !this.trouble && (!this.held.has(send.of) || this.own.has(send.of))) ? this.sync(send) : undefined));
    const lot = this.pending.slice(0, 500);
    this.sending = send(lot, this.cursor, this.past).then((pulled) => {
      this.pending = this.pending.slice(lot.length);
      this.trouble = "";
      this.save();
      this.merge(pulled);
    }, (error: { status?: number; message?: string }) => {
      const status = error?.status ?? 0;
      if (lot.length && (status === 422 || status === 413 || status === 404)) {
        this.refused.push(...lot);
        this.pending = this.pending.slice(lot.length);
        this.save();
        this.keeper.keep?.(this.piece, null);       // it has what was refused in it
        this.seenIs = false;
        this.trouble = `${lot.length} change${lot.length === 1 ? " was" : "s were"} refused by the server and kept on this device: ${error?.message ?? ""}`;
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
let keeper = browserKeeper;
/** The app keeps its markings in its own copy (`offline/link.svelte.ts`). */
export function keepMarkingsIn(other: Keeper): void { keeper = other; opened.clear(); }

export function marksSender(api: Pick<Api, "get" | "post">, piece: string, version: string | null): Sender {
  const send: Sender = async (ops, after, history) => ({ ...await (ops.length
    ? api.post<Pulled>(`/api/pieces/${piece}/annotations`, { ops, after, version: version ?? undefined, history })
    : api.get<Pulled>(`/api/pieces/${piece}/annotations?after=${after}&history=${history}${version ? `&version=${version}` : ""}`)), ...(version ? { of: version } : {}) });
  if (version) send.of = version;
  return send;
}

/** Send what was drawn on a piece and take in what others drew, without
 *  opening it.  It is the same object the viewer has, if it has it. */
export async function markingsKept(api: Pick<Api, "get" | "post">, piece: string, version: string | null): Promise<Markings> {
  const marks = opened.get(piece) ?? new Markings(piece, keeper);
  opened.set(piece, marks);
  await marks.recalled();
  await marks.sync(marksSender(api, piece, version));
  return marks;
}

/** A save made here, for the piece's markings (`Markings.link`). */
export function savedAs(piece: string, is: string, of: string, bars: (number | null)[] | null): void {
  let found = opened.get(piece);
  if (!found) { found = new Markings(piece, keeper); opened.set(piece, found); }
  found.link(is, of, bars);
}

/** A piece's markings looked at without opening it (`piece/firstlook.ts`): the object its screen will have. */
export function heldMarkings(piece: string): Markings {
  let found = opened.get(piece);
  if (!found) { found = new Markings(piece, keeper); opened.set(piece, found); }
  return found;
}

/** The markings of a piece for as long as the tab lives: opened again (with
 *  or without a network) they are what they were, history included. */
export function markingsFor(piece: string, onChange: () => void): Markings {
  let found = opened.get(piece);
  if (!found) { found = new Markings(piece, keeper); opened.set(piece, found); }
  found.onChange = onChange;
  return found;
}
