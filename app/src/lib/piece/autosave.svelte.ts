// Edits save themselves: no Save button (the one-screen plan, Task 11).
//
// Every press is on the device at once (`sheeets.unsent.<piece>`), so that
// closing the app, losing the network or restarting the device loses
// nothing.  A batch goes to the server QUIET_MS after the last press, and at
// once when the host says so (`flush`: a mode change, leaving the piece) or
// the page is hidden or going away.  Each batch makes a version; the server
// keeps the older ones.
//
// Nothing here runs in a press's frame but the write to the device, and the
// host calls `pressed` after the frame is painted (as the editor writes its
// draft, Task 10).  Sending is on a timer, and the network is the browser's.
//
// Where another device saved the piece in the meantime (409, `moved`), the
// edits not yet in a version go on top of that version when they still
// apply: the bars and staves are the same in number and no bar they touch was
// changed (`rebaseApplies`).  Otherwise nothing is sent and the owner is
// asked.  The rebase is made *on* the other device's version (posted to its
// own address, with `base` the version the edits followed), so that the new
// version's parent is that version and its changes are kept; the server
// refuses a rebase posted anywhere else.
//
// A choice (a doubt's take) names the version it was made on as `previous`,
// as a batch does, and the server refuses it with the same 409 where another
// device saved since (Task 22).  The refusal goes the way a batch's does: on
// top of the other device's version where that save left the choice's bar
// alone, and otherwise the owner is asked.  Make current names `previous`
// too, and is refused, not asked about.
//
// Where no screen shows the piece (`sender.svelte.ts`), the same autosave goes
// on sending, but whatever needs the owner (another device's version, an
// operation or a choice refused) is left on the device for the piece's screen.
import { ApiError, type Api } from "../api";
import { emptyHistory, flat, forgetLegacyDraft, loadLegacyDraft, type History, type Keeper, type Op } from "../editor";
import type { Version } from "../types";

export const QUIET_MS = 3000;
/** How often what is unsent is tried again while there is no connection, or
 *  after the server refused it for a reason a later try may not have. */
export const RETRY_MS = 15000;
/** The first wait after the server failed (a 5xx, as during a deploy),
 *  doubled at each failure up to BACKOFF_MAX_MS. */
export const BACKOFF_MS = 2000;
export const BACKOFF_MAX_MS = 60000;

export type Line = "Saved" | "Saving" | "Not sent yet: no connection" | "Not sent yet: waiting for the server" | `Saving failed: ${string}`;
/** A choice to take: the doubt, the instrument chosen, and the bar it is about
 *  where it names one (held against what another device changed).  `write`: a
 *  text the doubt left out for want of a bar, to write at the bar picked. */
export type Take = { doubt: number; instrument?: string; part?: string; measure?: number; write?: { part: string; measure: number; text: string };
  /** The card chosen where it is not the doubt's own offer (`offers.chosen_offer`). */
  offer?: string };
/** What is on the device under `sheeets.unsent.<pieceId>`.  `posted` is the
 *  operations `previous` holds, kept only where the history no longer begins
 *  with them (an undo went back past the last batch). */
export type Unsent = {
  pieceId: string; base: string; previous: string; history: History; sent: number; at: number; takes: Take[]; posted?: Op[];
};
/** `GET /api/versions/{old}/diff/{new}`, as much of it as is read here. */
export type Diff = {
  bars_old: number; bars_new: number; staves_old: number; staves_new: number;
  changes: { part: string; new: number | null; old?: number | null }[];
};
/** "later": no screen to ask on any more; kept on the device, unsent, for the piece's screen. */
type Ask = (q: { changes: number; at: number }) => Promise<"on-top" | "discard" | "later">;
type Deps = { api: Pick<Api, "get" | "post" | "put">; storage: Keeper; pieceId: string; base: Version; now?: () => number; ask: Ask;
  /** Leaving the page sends what is unsent (true, the default), or only writes it to the device, where the
   *  owner sends it in one batch with the presses still queued (`editing.svelte.ts`). */
  sendsOnLeave?: boolean;
  /** No screen shows the piece (`leave`). */
  headless?: boolean;
  /** Edits of a piece the server no longer has (deleted, here or on another
   *  device) are let go of where no screen shows it, instead of being tried
   *  at every start.  Only where every edit kept on the device is the signed-in
   *  owner's (the app forgets them at sign-out; a browser keeps them for
   *  whoever signs in next, and does not set this). */
  dropsGone?: boolean };

export const TAKEN_NOTE = "Undo starts again from the choice just taken.";
export const TAKES_DROPPED = "The choice waiting to be sent was dropped, and the other device's version kept.";
export const REBASED_NOTE = "Your changes went on top of a version saved on another device; undo stops there.";
/** Why an older version was not made current (`makeCurrent`). */
export const CURRENT_UNSENT = "Changes made here are not sent yet: this version can be made current once they are saved.";
export const CURRENT_MOVED = "Another device saved this piece since, and its version stays current. Open the history again to see it.";
export const CURRENT_OFFLINE = "There is no connection: this version was not made current.";
/** An undo back past a batch cannot be made on another device's version. */
export const undoLost = (n: number): string =>
  `The undo of ${n === 1 ? "1 change" : `${n} changes`} saved before could not be carried over to the other device's version.`;

/** Where each piece's unsent edits are kept: this, then the piece's id. */
export const UNSENT = "sheeets.unsent.";
const keyOf = (pieceId: string) => `${UNSENT}${pieceId}`;

const hasBar = (o: Op): boolean => typeof o.part === "string" && typeof o.measure === "number";

/** "part:measure" for every bar each operation names, a range all of them.
 *  A range reaching to another part (`to_part`: a clear or paste over several
 *  staves) acts on every part between the two, and the order of parts is the
 *  server's: its bars are "*:measure", every part. */
export function touched(ops: Op[]): Set<string> {
  const bars = new Set<string>();
  for (const o of ops) {
    if (!hasBar(o)) continue;
    const last = typeof o.to_measure === "number" ? o.to_measure : o.measure!;
    const part = o.to_part !== undefined && o.to_part !== o.part ? "*" : o.part;
    for (let m = Math.min(o.measure!, last); m <= Math.max(o.measure!, last); m++) bars.add(`${part}:${m}`);
  }
  return bars;
}

/** The operations can go on top of the other version unchanged: the bars and
 *  staves are as many, no bar they touch was changed, and none of them names
 *  no bar (a detail of the piece may be anywhere) where anything changed. */
export function rebaseApplies(diff: Diff, ops: Op[]): boolean {
  if (diff.bars_old !== diff.bars_new || diff.staves_old !== diff.staves_new) return false;
  if (!diff.changes.length) return true;
  if (!ops.every(hasBar)) return false;
  const bars = touched(ops);
  const hit = (part: string, m: number | null | undefined) => m != null && (bars.has(`${part}:${m}`) || bars.has(`*:${m}`));
  return !diff.changes.some((c) => hit(c.part, c.new) || hit(c.part, c.old));
}

const same = (a: Op, b: Op): boolean => a === b || JSON.stringify(a) === JSON.stringify(b);
/** How many operations the two lists begin with in common. */
function common(a: Op[], b: Op[]): number {
  let k = 0;
  while (k < a.length && k < b.length && same(a[k], b[k])) k++;
  return k;
}

/** The steps of `h` that hold its operations after the first `from`, one
 *  step each as pressed (a step the line falls inside, the part after it). */
function stepsAfter(h: History, from: number): Op[][] {
  const steps: Op[][] = [];
  let seen = 0;
  for (const s of h.done) {
    if (seen >= from) steps.push(s);
    else if (seen + s.length > from) steps.push(s.slice(from - seen));
    seen += s.length;
  }
  return steps;
}

/** What autosave kept on the device for a piece, if anything. */
export function readUnsent(storage: Keeper, pieceId: string): Unsent | null {
  try {
    const u = JSON.parse(storage.getItem(keyOf(pieceId)) ?? "null");
    if (u && typeof u.base === "string" && typeof u.previous === "string" && typeof u.sent === "number"
      && Array.isArray(u.history?.done) && Array.isArray(u.history?.undone) && Array.isArray(u.takes)) return u as Unsent;
  } catch { /* nothing usable kept */ }
  return null;
}

/** How many changes and choices kept edits hold that no version has. */
export function changesKept(u: Unsent): number {
  const ops = flat(u.history), posted = u.posted ?? ops.slice(0, u.sent), held = common(ops, posted);
  return ops.length - held + posted.length - held + u.takes.length;
}

type Waiting = Take & { done?: (v: string | null) => void };

export class Autosave {
  unsent = $state.raw<Unsent | null>(null);
  line = $state<Line>("Saved");
  /** Operations not yet in a version (an undo of a sent one counts). */
  changes = $state(0);
  /** Said once, after the base moved. */
  note = $state("");
  /** A version was made: a batch (moved false), or a choice taken or a rebase
   *  (moved true: the base moved and `history` is the new undo stack). */
  onversion: (versionId: string, history: History, sent: number, moved: boolean) => void = () => {};
  /** The server refused one operation (`reason`): it is gone from the
   *  history, which is now `history`, and everything else goes on saving. */
  ondropped: (history: History, reason: string) => void = () => {};

  private api: Deps["api"];
  private storage: Keeper;
  private pieceId: string;
  private now: () => number;
  private ask: Ask;
  private base: string;
  private previous: string;
  private history: History = emptyHistory();
  /** The operations `previous` holds, and how many. */
  private posted: Op[] = [];
  private sent = 0;
  private at = 0;
  private takes: Waiting[] = [];
  private legacy: string | null = null;
  private asking = false;
  private chain: Promise<void> = Promise.resolve();
  private quiet: ReturnType<typeof setTimeout> | null = null;
  private every: ReturnType<typeof setInterval> | null = null;
  private later: ReturnType<typeof setTimeout> | null = null;
  private failures = 0;
  /** How many times a send met another device's version (`moved`). */
  private metOther = 0;
  private stop: () => void = () => {};
  private sendsOnLeave: boolean;
  private headless: boolean;
  private dropsGone: boolean;

  constructor(deps: Deps) {
    this.sendsOnLeave = deps.sendsOnLeave ?? true;
    this.headless = deps.headless ?? false;
    this.dropsGone = deps.dropsGone ?? false;
    this.api = deps.api;
    this.storage = deps.storage;
    this.pieceId = deps.pieceId;
    this.now = deps.now ?? Date.now;
    this.ask = deps.ask;
    this.base = this.previous = deps.base.id;
    const kept = readUnsent(this.storage, this.pieceId);
    if (kept) {
      // Made and not sent before the app was closed.
      this.base = kept.base; this.previous = kept.previous; this.history = kept.history; this.sent = kept.sent;
      this.at = kept.at; this.takes = kept.takes.map((t) => ({ ...t }));
      this.posted = kept.posted ?? flat(kept.history).slice(0, kept.sent);
      this.unsent = kept;
      this.count();
      this.line = "Saving";
      this.trying(true);
      queueMicrotask(() => this.retry());
    } else {
      const steps = loadLegacyDraft(this.storage, this.base);
      if (steps.length) {
        // The 0.6.2 editor's draft for this version: unsent edits on it.
        this.legacy = this.base;
        this.history = { done: steps, undone: [] };
        this.at = this.now();
        this.count(); this.keep();
        this.line = "Saving";
        queueMicrotask(() => this.retry());
      }
    }
    this.listen();
  }

  /** The history after a press, an undo or a redo: on the device now, sent
   *  QUIET_MS after the last. */
  pressed(history: History): void {
    this.history = history;
    this.at = this.now();
    this.count();
    this.settle();
    if (this.quiet) clearTimeout(this.quiet);
    this.quiet = this.changes ? setTimeout(() => { this.quiet = null; void this.flush(); }, QUIET_MS) : null;
  }

  /** Send what is unsent now: a mode change, leaving, hidden, pagehide. */
  flush(): Promise<void> {
    if (this.quiet) { clearTimeout(this.quiet); this.quiet = null; }
    this.chain = this.chain.then(() => this.send()).catch((e) => { console.error("autosave", e); });
    return this.chain;
  }

  /** Take what doubt `doubt` offers, after the edits before it and on top of
   *  them.  With no connection it waits and resolves when it is made.  The
   *  new version's id, or null where the server refused it. */
  take(doubt: number, instrument?: string, bar?: { part: string | null; measure: number | null },
    write?: { part: string; measure: number; text: string }, offer?: string): Promise<string | null> {
    return new Promise((done) => {
      const at = bar && bar.part !== null && bar.measure !== null ? { part: bar.part, measure: bar.measure } : {};
      this.takes.push({ doubt, ...(instrument ? { instrument } : {}), ...at, ...(write ? { write } : {}), ...(offer ? { offer } : {}), done });
      this.at = this.now();
      this.keep();
      void this.flush();
    });
  }

  /** The piece was set back here to `versionId` (a choice undone): the base
   *  moves there, as after a take.  Refused (false) while anything is unsent,
   *  which was made on the version being left. */
  setBack(versionId: string): boolean {
    if (this.changes || this.takes.length || this.asking) return false;
    this.moveTo(versionId, emptyHistory(), "");
    this.made(versionId, this.history, 0, true);
    this.settle();
    return true;
  }

  /** An older version made the piece's current one (the history's "Make
   *  current"), as an undone choice sets the piece back (`setBack`): what is
   *  unsent is sent first, and nothing is changed while anything is still
   *  unsent, or where the piece's current version is no longer `known`, the
   *  one this device shows: another device's newer version is never put
   *  aside unseen: the PUT says which version this device shows as current
   *  (`previous`), and the server refuses it where another device saved
   *  since (Task 22).  Null when made, else why not, in a sentence. */
  async makeCurrent(versionId: string, known: string): Promise<string | null> {
    const was = this.previous, met = this.metOther;
    await this.flush();
    // Its own flush met another device's version (a 409): gone on top of it
    // unasked, or the edits here dropped for it.  Either way that version was
    // never shown here, and is not to be put aside unseen (review, Task 18).
    if (this.metOther !== met) return CURRENT_MOVED;
    if (this.changes || this.takes.length || this.asking) return CURRENT_UNSENT;
    // (plain batches posted on the version shown made a version of this device's own: it is not another device's)
    const mine = this.previous !== was && was === known ? this.previous : null;
    const why = (e: unknown) => (e instanceof ApiError && e.status === 0 ? CURRENT_OFFLINE
      : e instanceof ApiError && e.status === 409 ? CURRENT_MOVED : (e as Error).message);
    try {
      await this.api.put(`/api/pieces/${this.pieceId}`, { current_version_id: versionId, previous: mine ?? known });
    } catch (e) { return why(e); }
    // (a press made during the trip, which the screen does not offer, would
    // meet the version as another device's, through the 409 a batch gets)
    this.setBack(versionId);
    return null;
  }

  /** Nothing was done here on the version this began on: it can be moved to
   *  another (`setBack`) and nothing is lost, an undo step neither. */
  get untouched(): boolean {
    return !this.changes && !this.takes.length && !this.asking && !this.history.done.length && !this.history.undone.length;
  }

  /** On "online", and every RETRY_MS while unsent and not sent. */
  retry(): void {
    if (!this.asking && (this.changes || this.takes.length)) void this.flush();
  }

  /** No screen shows the piece any more: it goes on sending (on leaving the
   *  page too), and what would be asked or said is left for the piece's screen. */
  leave(): void {
    this.headless = true;
    this.sendsOnLeave = true;
    this.ask = () => Promise.resolve("later");
  }

  /** A screen shows the piece again: it asks, and is asked now what was left. */
  show(ask: Ask, sendsOnLeave: boolean): void {
    this.headless = false;
    this.ask = ask;
    this.sendsOnLeave = sendsOnLeave;
    queueMicrotask(() => this.retry());
  }

  close(): void {
    this.stop();
    if (this.quiet) clearTimeout(this.quiet);
    if (this.later) clearTimeout(this.later);
    this.trying(false);
  }

  // ------------------------------------------------------------ sending

  private async send(): Promise<void> {
    if (this.asking) return;
    // One batch: a press made during its trip waits for its own quiet time.
    if (this.changes && !(await this.batch())) return;
    while (this.takes.length) {
      while (this.changes) if (!(await this.batch())) return;
      if (!(await this.takeOne())) return;
    }
  }

  /** One batch: true where it was made (or nothing was left to send). */
  private async batch(): Promise<boolean> {
    const h = this.history, ops = flat(h);
    if (!this.changes) return true;
    if (this.line === "Saved") this.line = "Saving";
    let got: { version: string };
    try {
      got = await this.api.post<{ version: string }>(`/api/versions/${this.base}/edits`,
        { ops, previous: this.previous, since: this.sent });
    } catch (e) {
      return this.refused(e, h, ops);
    }
    this.previous = got.version; this.posted = ops; this.sent = ops.length;
    this.count();
    this.made(got.version, h, this.sent, false);
    this.sentOk();
    return true;
  }

  /** A post of `posted` (from history `h`) failed.  Nothing the owner did is
   *  dropped, but for one operation the server names as impossible. */
  private async refused(e: unknown, h: History, posted: Op[]): Promise<boolean> {
    const status = e instanceof ApiError ? e.status : -1;
    if (status === 0) { this.offline(); return false; }
    if (status >= 500 || status === 408 || status === 429) { this.waitForServer(); return false; }
    if (this.headless) return status === 404 ? this.goneOrLeft() : this.leftForScreen();
    const detail =(e instanceof ApiError ? e.detail : undefined) as { moved?: unknown; op?: unknown } | undefined;
    if (status === 409 && typeof detail?.moved === "string") return this.moved(detail.moved, h);
    if (typeof detail?.op === "number" && posted[detail.op] && this.drop(posted[detail.op], (e as Error).message)) {
      return this.changes ? this.batch() : (this.sentOk(), true);
    }
    this.failed((e as Error).message);
    return false;
  }

  /** The operation `o` out of the history, as the editor drops a refused step
   *  (but only it: the steps after it stay). */
  private drop(o: Op, reason: string): boolean {
    const now = this.history, at = now.done.findIndex((s) => s.includes(o));
    if (at < 0) return false;
    const left = now.done[at].filter((x) => x !== o);
    const done = [...now.done.slice(0, at), ...(left.length ? [left] : []), ...now.done.slice(at + 1)];
    this.history = { done, undone: now.undone };
    if (this.posted.includes(o)) this.posted = this.posted.filter((x) => x !== o);
    this.note = reason;
    this.count();
    this.keep();
    this.ondropped(this.history, reason);
    return true;
  }

  /** Another device saved since `previous`.  `also`: what else is to go on
   *  top of it (a choice's bar). */
  private async moved(moved: string, h: History, also: Op[] = []): Promise<boolean> {
    this.metOther += 1;
    const ops = flat(h), held = common(ops, this.posted);
    if (held === this.posted.length) {
      let diff: Diff | null = null;                // null: cannot tell, so ask
      try { diff = await this.api.get<Diff>(`/api/versions/${this.previous}/diff/${moved}`); }
      catch (e) {
        const status = e instanceof ApiError ? e.status : -1;
        if (status === 0) { this.offline(); return false; }
        if (status >= 500 || status === 408 || status === 429) { this.waitForServer(); return false; }
      }
      if (diff && rebaseApplies(diff, [...ops.slice(held), ...also])) return this.onTop(moved, h);
    }
    this.asking = true;
    this.keep();
    let said: "on-top" | "discard" | "later";
    // A choice waiting is one of "mine" as an edit is.
    try { said = await this.ask({ changes: this.changes + this.takes.length, at: this.at }); } finally { this.asking = false; }
    if (said === "later") { this.keep(); return false; }
    if (said === "on-top") return this.onTop(moved, this.history);
    // Dropped, and the choices waiting with them: each was made looking at the version left.
    const dropped = this.takes.splice(0);
    this.moveTo(moved, emptyHistory(), dropped.length ? TAKES_DROPPED : "");
    for (const t of dropped) t.done?.(null);
    this.made(moved, this.history, 0, true);
    this.sentOk();
    return true;
  }

  /** The operations of `h` that `previous` does not hold, posted on `moved`. */
  private async onTop(moved: string, h: History): Promise<boolean> {
    const ops = flat(h), held = common(ops, this.posted), rest = ops.slice(held), was = this.previous;
    // Undos of what was sent cannot be made on another device's version: said.
    const lost = this.posted.length - held;
    if (!rest.length) {
      this.moveTo(moved, this.carried(h, []), lost ? undoLost(lost) : "");
      this.made(moved, this.history, 0, true);
      this.sentOk();
      return true;
    }
    let got: { version: string };
    try {
      got = await this.api.post(`/api/versions/${moved}/edits`, { ops: rest, previous: moved, since: 0, base: was });
    } catch (e) { return this.refused(e, this.history, rest); }
    this.moveTo(moved, this.carried(h, stepsAfter(h, held)), lost ? `${REBASED_NOTE} ${undoLost(lost)}` : REBASED_NOTE);
    this.previous = got.version; this.posted = rest; this.sent = rest.length;
    this.count();
    this.made(got.version, this.history, this.sent, true);
    this.sentOk();
    return true;
  }

  private async takeOne(): Promise<boolean> {
    const t = this.takes[0], h = this.history;
    let got: { version: string };
    try {
      // The server refuses it (409, the version now current) where another
      // device saved since `previous`, the version this device shows.
      got = await this.api.post(`/api/versions/${this.previous}/doubts/${t.doubt}/take`,
        { previous: this.previous, ...(t.instrument ? { instrument: t.instrument } : {}), ...(t.write ?? {}), ...(t.offer ? { offer: t.offer } : {}) });
    } catch (e) {
      const status = e instanceof ApiError ? e.status : -1;
      if (status === 0) { this.offline(); return false; }
      if (status >= 500 || status === 408 || status === 429) { this.waitForServer(); return false; }
      if (this.headless) return status === 404 ? this.goneOrLeft() : this.leftForScreen();
      const moved =(e instanceof ApiError ? e.detail as { moved?: unknown } | undefined : undefined)?.moved;
      if (status === 409 && typeof moved === "string") {
        return this.moved(moved, h, [t.part !== undefined && t.measure !== undefined ? { op: "take", part: t.part, measure: t.measure } : { op: "take" }]);
      }
      this.takes.shift();
      this.note = (e as Error).message;
      t.done?.(null);
      this.settle();
      return true;
    }
    this.takes.shift();
    this.moveTo(got.version, this.carried(h, []), TAKEN_NOTE);
    this.made(got.version, this.history, 0, true);
    this.sentOk();
    t.done?.(got.version);
    return true;
  }

  // ------------------------------------------------------------ the state

  /** The base moved to `to`, holding everything sent: the history begins again. */
  private moveTo(to: string, history: History, note: string): void {
    this.base = this.previous = to;
    this.history = history; this.posted = []; this.sent = 0;
    if (note) this.note = note;
    this.count();
  }

  /** `steps`, then any press made since `h` was sent (the trip takes time).
   *  Those presses are not held against what the new version changed: they
   *  were made looking at the old one, and go into the next batch as they are. */
  private carried(h: History, steps: Op[][]): History {
    const now = this.history;
    const after = now.done.length > h.done.length && h.done.every((s, k) => now.done[k] === s) ? now.done.slice(h.done.length) : [];
    return { done: [...steps, ...after], undone: [] };
  }

  private made(versionId: string, history: History, sent: number, moved: boolean): void {
    if (this.legacy) { forgetLegacyDraft(this.storage, this.legacy); this.legacy = null; }
    this.onversion(versionId, history, sent, moved);
  }

  private count(): void {
    const ops = flat(this.history), held = common(ops, this.posted);
    this.changes = ops.length - held + this.posted.length - held;
  }

  private sentOk(): void {
    this.line = "Saving";
    this.failures = 0;
    if (this.later) { clearTimeout(this.later); this.later = null; }
    this.trying(false);
    this.settle();
  }

  private offline(): void {
    this.line = "Not sent yet: no connection";
    this.keep();
    this.trying(true);
  }

  /** The server failed (a 5xx, as while it restarts): tried again, waiting
   *  longer each time. */
  private waitForServer(): void {
    this.line = "Not sent yet: waiting for the server";
    this.keep();
    if (this.later) clearTimeout(this.later);
    const wait = Math.min(BACKOFF_MS * 2 ** this.failures, BACKOFF_MAX_MS);
    this.failures += 1;
    this.later = setTimeout(() => { this.later = null; this.retry(); }, wait);
  }

  /** Refused for a reason a later try may not have: kept, said, and tried on
   *  the next press, a flush, or every RETRY_MS. */
  private failed(reason: string): void {
    this.line = `Saving failed: ${reason}`;
    this.keep();
    this.trying(true);
  }

  /** Refused where no screen shows the piece: kept as it is, and tried again
   *  only by the app's sender (start, the connection back, the offline look)
   *  or the piece's screen, which asks or says why. */
  private leftForScreen(): boolean {
    this.keep();
    this.trying(false);
    return false;
  }

  /** The server has no such version (a 404).  Versions go only with their
   *  piece, so where the server says the piece is gone too, what was kept for
   *  it is let go of (`dropsGone`): on the owner's tablet one such edit was
   *  posted, and refused, at every start (2026-12-11).  Anything else (no
   *  answer, the piece still there) keeps it for the piece's screen. */
  private async goneOrLeft(): Promise<boolean> {
    if (!this.dropsGone) return this.leftForScreen();
    try {
      await this.api.get(`/api/pieces/${this.pieceId}`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) {
        console.info(`autosave: piece ${this.pieceId} is gone from the server; its unsent edits are let go of`);
        const dropped = this.takes.splice(0);
        this.history = emptyHistory(); this.posted = []; this.sent = 0;
        this.count();
        this.settle();
        for (const t of dropped) t.done?.(null);
        return false;
      }
    }
    return this.leftForScreen();
  }

  /** On the device where anything is unsent, gone from it where nothing is. */
  private settle(): void {
    if (this.changes || this.takes.length || this.asking) {
      this.keep();
      if (this.line === "Saved") this.line = "Saving";
    } else {
      this.unsent = null;
      try { this.storage.removeItem(keyOf(this.pieceId)); } catch { /* storage blocked */ }
      this.line = "Saved";
      this.trying(false);
    }
  }

  private keep(): void {
    const ops = flat(this.history);
    // (the history first: what changes with every press then lies together, behind it, and only that is written to the
    // app's own files (`offline/localkeep.ts`))
    const u: Unsent = {
      history: this.history, pieceId: this.pieceId, base: this.base, previous: this.previous, sent: this.sent, at: this.at,
      takes: this.takes.map(({ done: _, ...t }) => t),
      ...(common(ops, this.posted) === this.posted.length ? {} : { posted: this.posted }),
    };
    this.unsent = u;
    try { this.storage.setItem(keyOf(this.pieceId), JSON.stringify(u)); } catch { /* storage blocked: kept for this visit only */ }
  }

  private trying(on: boolean): void {
    if (on && !this.every) this.every = setInterval(() => this.retry(), RETRY_MS);
    else if (!on && this.every) { clearInterval(this.every); this.every = null; }
  }

  private listen(): void {
    if (typeof window === "undefined") return;
    const online = () => this.retry();
    const away = () => {
      if (this.changes || this.takes.length) { this.keep(); if (this.sendsOnLeave) void this.flush(); }
    };
    const hidden = () => { if (document.visibilityState === "hidden") away(); };
    window.addEventListener("online", online);
    window.addEventListener("pagehide", away);
    document.addEventListener("visibilitychange", hidden);
    this.stop = () => {
      window.removeEventListener("online", online);
      window.removeEventListener("pagehide", away);
      document.removeEventListener("visibilitychange", hidden);
    };
  }
}
