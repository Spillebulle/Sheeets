// The edits being made to one piece: the history, what was last drawn of it,
// and the presses waiting their turn.  It lasts as long as the piece's
// screen, not as long as the tools on it, so that a press made just before
// Edit is left is still done, and Edit entered again finds everything where
// it was (the one-screen plan, Task 10).
//
// The bodies are the 0.6.2 editor's (`routes/Editor.svelte`), moved: the
// queue, the snapshots that let undo and redo show a state seen before with
// no trip (450-500 ms each with the processor slowed six times, 2026-12-05),
// the page told before it is drawn (`quickly`) and drawn behind (`drawSoon`).
// Saving is not here, and neither is keeping the edits on the device: every
// change of the history is handed to `onpush`, whose owner does both.
//
// The page a press drew goes to the live drawing (`drawing.edited`), which
// keeps every other page the press could not have changed.  So the session's
// `view` must be the drawing's print.
import { paperOf } from "./papers";
import { ApiError } from "../api";
import { printAddress } from "../desk";
import { dropFrom, emptyHistory, flat, push, redo, undo, type Bar, type History, type Op, type Preview } from "../editor";
import type { Version } from "../types";
import type { DeskLike, Drawing } from "./drawing.svelte";
import { foresee, foreseeOver, refusal, type Foreseen } from "./foresee";
import { stateKey } from "./kept";
import { barsIn, lineOf, linesOf, settledPage, withLine, type Line, type LineWhere, type Standing } from "./line";
import { compared, drawingId, patchOf, splitBars } from "./patch";
import { whenQuiet } from "../quiet";

/** A bar a press changes, worked out here (`foresee.ts`): as it was, as it is
 *  now, the same bar in the parts beside it and the part's bars round it. */
export type Ahead = { was: Bar; now: Foreseen; others: Bar[]; around: [Bar | null, Bar | null] };

/** Which of several printed parts a page is of, for the editor to draw its line (`paper_desk.along`). */
const ofPaper = (p: Preview) => (p.whose ? { paper: paperOf(p, p.page) } : {});
export type Where = { page?: number; focus?: { part: number; measure: number } };
export const UNREACHABLE = "Editing needs the server or this device's editor, and neither can be reached. Play still works.";

type Deps = {
  desk: DeskLike;
  /** The entry's live drawing, which every page drawn goes to (null in tests of the session alone). */
  drawing: Drawing | null;
  base: Version;
  history?: History;
  /** Every change of the history: a press, an undo, a redo, a step refused. */
  onpush: (h: History) => void;
};

/** Operations that change notes inside the bar they name and nothing past
 *  it, where they name one bar (the coordinator's ruling on Task 7: a clef,
 *  key or time, a tie or a slur reaching across, or bars put in or taken out
 *  change pages after their own). */
const INSIDE = new Set(["pitch", "move", "duration", "length", "rest", "note", "head", "cue", "tuplet", "divide", "tremolo", "accidental",
  "insert", "delete", "write", "grace", "fermata", "mark", "sticking", "dynamic", "lyric", "chord-symbol", "sign", "text", "transpose",
  "clear", "slur", "line", "trill-line", "beam", "bracket"]);
const inside = (o: Op): boolean => INSIDE.has(o.op) && (o.to_measure === undefined || o.to_measure === o.measure)
  && !(o.op === "text" && o.kind === "instrument");

const EMPTY: Op[] = [];

/** The same in all it says, whatever order its fields are in. */
function alike(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (!a || !b || typeof a !== "object" || typeof b !== "object" || Array.isArray(a) !== Array.isArray(b)) return false;
  const [x, y] = [a as Record<string, unknown>, b as Record<string, unknown>], keys = Object.keys(x);
  return keys.length === Object.keys(y).length && keys.every((k) => alike(x[k], y[k]));
}

/** How long nothing has been pressed before a page put together here is drawn
 *  whole once and held against it (`EditSession.checkSoon`). */
export const CHECK_QUIET = 1500;                   // (before the save, which comes 3 s after the last press)
/** Pages put together one from the other before that is done: it is a page drawn that nobody waits for. */
const CHECK_AFTER = 4;
/** And after a save, which comes in a pause of its own (`autosave.QUIET_MS`): the page as the version saved is laid out
 *  is what the next press is told from, and one made before it is there has its page drawn (all 19 of a run on the owner's
 *  tablet with a save after each press, 2026-12-22). */
const SAVED_QUIET = 250;
/** And before a page drawn is measured for the presses to come. */
const MEASURE_QUIET = 700;
/** Presses in a row whose page had to be drawn after all, before it is no longer waited to hear. */
const MISSES = 2;

/** Operations whose line can be drawn before their page (`desk.LINED`). */
const LINED = new Set(["pitch", "move", "duration", "rest", "note", "head", "cue", "tie", "tuplet", "tremolo", "accidental", "insert",
  "delete", "fermata", "write", "length", "divide", "clear", "grace", "mark", "sticking", "beam", "bracket", "slur", "line", "trill-line",
  "dynamic", "lyric", "chord-symbol", "sign", "text", "transpose"]);
/** The bars an operation names; null where its line cannot be drawn alone. */
function barsOf(o: Op): number[] | null {
  if (!LINED.has(o.op) || typeof o.measure !== "number" || (o.op === "text" && o.kind === "instrument")) return null;
  return typeof o.to_measure === "number" ? [o.measure, o.to_measure] : [o.measure];
}

export class EditSession {
  base = $state.raw<Version>(null as unknown as Version);
  /** The base's id, which `rebased` sets before its row is here. */
  baseId = $state("");
  history = $state.raw<History>(emptyHistory());
  preview = $state.raw<Preview | null>(null);
  /** Bars seen since the last edit, on this page and on others: a selection may reach over several pages. */
  known = $state.raw(new Map<string, Bar>());
  busy = $state(false);
  /** The page is being drawn again behind the bars told. */
  redrawing = $state(false);
  error = $state("");
  note = $state("");
  view = $state.raw<Record<string, string>>({});
  /** The view the last page asked for was drawn in, as `JSON.stringify` writes it. */
  get drawnAs(): string { return this.lastView; }

  private desk: DeskLike;
  private drawing: Drawing | null;
  private onpush: (h: History) => void;
  private waiting: Promise<unknown> = Promise.resolve();
  // Each page asked for counts one up, so that a drawing behind (`drawSoon`)
  // that comes back after another page was asked for is not shown.
  private asked = 0;
  private pressedAgain = false;

  // The pages drawn for the last few states of the history.  A state is
  // named by its last step, which is never the last step of another state: a
  // step undone and replaced by a new one is gone for good.
  private lastView = "";
  // One up at every move of the base: an answer from before it is not shown or kept.
  private moves = 0;
  private snaps = new Map<Op[], { preview: Preview; view: string }>();
  // The history the drawing was last given a page of.
  private drawnFor: History;
  // Saved in batches: the version the last one made, and the operations it
  // holds (states: what is unsent, and the parts offered, follow a save).
  private previous = $state("");
  private sentOps = $state.raw<Op[]>([]);
  // The batches before the last, oldest first: an undo back past a save is
  // drawn from the version saved before it, which the device's editor still
  // holds, and not from the base, which it had to fetch and read again while
  // the presses after it waited (2026-12-22).
  private batches: { version: string; ops: Op[] }[] = [];

  // What the page shown is of: the last step of its history, and the base's moves by then.
  private pageOf: { state: Op[]; moves: number } | null = null;
  // The bars pressed since the page shown was drawn that are not on it yet;
  // null where a press was made whose line cannot be drawn alone.
  private unshown: Set<number> | null = new Set();
  // Presses whose bars were worked out here (`ahead`) and the desk has not
  // told yet; `counting`: one of them moved the numbers of its bar's notes.
  private untold = false;
  /** What the editor had before each of them, for an undo made before the page is drawn. */
  private before = new Map<Op[], { known: Map<string, Bar>; preview: Preview }>();
  private counting = false;
  private asking: Promise<unknown> | null = null;
  private lining = false;
  private linedAgain = false;
  private lineWork: Promise<void> = Promise.resolve();
  // The last page that is as it is drawn whole, and what it is of: what the
  // device tells the page after the next press from (`desk.settle`).
  private exact: { preview: Preview; ops: Op[]; state: Op[]; moves: number; view: string; stands?: ReturnType<typeof linesOf> } | null = null;
  private misses = 0;
  /** Pages put together since one was drawn whole. */
  private unproven = 0;
  /** A press made a line higher or lower, and the page shown was not measured (`measureSoon`). */
  private unmeasured = false;
  private notMeasured: () => void = () => {};
  private unchecked: () => void = () => {};
  /** The version the last batch made, or the base: what the piece is on the server now. */
  get savedId(): string { return this.previous; }

  constructor(deps: Deps) {
    this.desk = deps.desk;
    this.drawing = deps.drawing;
    this.onpush = deps.onpush;
    this.base = deps.base;
    this.baseId = deps.base.id;
    this.previous = deps.base.id;
    this.history = deps.history ?? emptyHistory();
    this.drawnFor = this.history;
  }

  // ------------------------------------------------------------ the queue

  /** Presses asked for and not done yet. */
  private queued = 0;
  /** Nothing was done in it, and nothing is being done. */
  get untouched(): boolean { return !this.queued && !this.history.done.length && !this.history.undone.length; }

  /** Work done in the order it was asked for, so that typing faster than the page is drawn loses nothing. */
  queue(work: () => unknown): Promise<unknown> {
    this.queued++;
    this.waiting = this.waiting.then(work).catch((e) => { this.error = (e as Error).message; }).finally(() => { this.queued--; this.mid = null; });
    return this.waiting;
  }

  /** Every press queued is done. */
  async idle(): Promise<void> {
    for (let was = this.waiting; ; was = this.waiting) {
      await was;
      if (was === this.waiting) return;
    }
  }

  // What a press draws is on the screen before the session has it: its frame
  // has no room for more.  Until then a page drawn for the presses before it
  // is not shown (it would take the press off the screen for a moment).
  private mid: Promise<unknown> | null = null;
  /** A press is on its way: drawn already, and pushed once `until` has come. */
  async held(until: Promise<unknown>): Promise<void> { this.mid = until; await until; }
  /** The history is no longer what it was, or is about to be another. */
  private past(h: History): boolean { return !!this.mid || h !== this.history; }

  // ------------------------------------------------------------ the history

  /** A press: into the history, and handed on at once. */
  push(step: Op[]): void {
    for (const o of step) this.waits(o);
    this.setHistory(push(this.history, step));
  }
  /** The bars an operation changes are not on the page shown yet. */
  private waits(o: Op): void {
    const bars = barsOf(o);
    if (bars) for (const m of bars) this.unshown?.add(m);
    else this.unshown = null;
  }

  /** The operations not in a version yet: after those the last batch sent,
   *  where the history still begins with them. */
  unsent(): Op[] {
    const all = flat(this.history);
    return this.onPrevious(all) ? all.slice(this.sentOps.length) : all;
  }

  /** Where a page is drawn from: the version the last batch made and what
   *  came after it, or, where an undo has gone back past that batch, the base
   *  and every operation left. */
  target(): { version: string; ops: Op[]; from: number } {
    const all = flat(this.history), on = this.batchUnder(all);
    return { version: on.version, ops: all.slice(on.ops.length), from: on.ops.length };
  }

  /** The last version made here whose operations the history still begins with; the base, with none. */
  private batchUnder(all: Op[]): { version: string; ops: Op[] } {
    if (this.sentOps.length && this.onPrevious(all)) return { version: this.previous, ops: this.sentOps };
    return [...this.batches].reverse().find((b) => b.ops.length <= all.length && b.ops.every((o, k) => all[k] === o))
      ?? { version: this.baseId, ops: EMPTY };
  }

  /** A batch made a version: the base with `posted` on it, the operations
   *  as they were posted (an undo or a press during the trip does not change
   *  what the version holds).  The device's editor and the drawing are moved
   *  onto it, the drawing named by what is still unsent (Task 7's carried
   *  minor: not by every operation).  Where the history no longer begins with
   *  what was posted, pages are drawn from the batch before or the base, and so is the drawing. */
  //
  // One batch after the other: the device takes one in once the version before
  // it lies there, and until then pages are drawn from that one with every
  // edit since, which the server too has laid out and a version a moment old not.
  saved(versionId: string, posted: Op[]): Promise<void> {
    const moves = this.moves, before = this.saving;
    return this.saving = (async () => {
      await before?.catch(() => {});
      if (moves === this.moves) await this.taken(versionId, posted, moves);
    })();
  }
  private saving: Promise<void> | null = null;
  private async taken(versionId: string, posted: Op[], moves: number): Promise<void> {
    const on = this.batchUnder(posted);
    await this.desk.saved(on.version, posted.slice(on.ops.length), versionId);
    if (moves !== this.moves) return;
    const all = flat(this.history), drawn = this.drawing?.state === stateKey(on.version, all.slice(on.ops.length));
    if (this.desk.settles && this.stood) this.checkSoon(true);
    // (by code that knows of one version only, an undo past this save is counted from the base: its pages are laid
    // out already, and those of a version made a moment ago took the server 10 s, 2026-12-22)
    if (this.sentOps.length && this.desk.versions !== false) this.batches = [...this.batches, { version: this.previous, ops: this.sentOps }].slice(-2);
    this.previous = versionId;
    this.sentOps = posted;
    if (!this.drawing) return;
    if (this.onPrevious(all)) {
      if (drawn && all.length === posted.length && this.preview) this.preview = { ...this.preview, is: versionId };
      // (a press whose page could not be drawn, with no network, is not on its way: the version's pages are asked for)
      if (!drawn && !this.redrawing && !this.busy && !this.queued) { this.drawnFor = this.history; await this.drawing.reload(versionId); }
      else await this.drawing.saved(versionId, !drawn);
    } else {
      const { version, ops } = this.target();
      if (this.drawing.state !== stateKey(version, ops)) await this.drawing.reload(version);
    }
  }

  /** The base moved under the edits (a choice taken, a rebase): the history
   *  is the one given, on it, and nothing drawn for the old base is shown
   *  again.  The version's row follows (`setBase`); nothing is fetched here. */
  rebased(onto: string, history: History): void {
    this.baseId = onto;
    this.previous = onto;
    this.sentOps = [];
    this.batches = [];
    this.history = history;
    this.drawnFor = history;
    this.snaps.clear();
    this.asked += 1;
    this.moves += 1;
    if (this.drawing && this.drawing.state !== stateKey(onto, this.unsent())) void this.drawing.reload(onto);
  }

  /** A page the live drawing has, drawn for the history as it is now, taken
   *  as the page shown with no trip: Edit entered, or a page turned to that
   *  was ready.  False where the drawing's state is not the history's (a
   *  press still on its way), and the page must be asked for (`refresh`). */
  seen(p: Preview): boolean {
    if (!this.drawing) return false;
    const { version, ops } = this.target();
    if (this.drawing.state !== stateKey(version, ops) || this.drawing.printed !== printAddress(this.view)) return false;
    this.asked += 1;                               // a drawing on its way for another page is not shown
    this.lastView = JSON.stringify(this.view);
    this.keepSnap(this.history, p, this.lastView);
    this.known = new Map([...this.known, ...p.bars.map((b) => [b.id, b] as const)]);
    this.whole(p);
    return true;
  }

  /** The page shown is this one, of the history and in the print there are now:
   *  Edit is entered on it with no trip.  The drawing may say otherwise: an
   *  undo past a save has it drawn again under another name, and the first
   *  key after entering waited 0.2 to 1.3 s for that (the owner's tablet, 2026-12-22). */
  standing(page: number): boolean {
    return this.preview?.page === page && this.pageOf?.state === this.stateOf(this.history) && this.pageOf.moves === this.moves
      && this.lastView === JSON.stringify(this.view);
  }

  /** The history after the server refused one of its operations (Autosave's
   *  `ondropped`): taken as it is, and the page drawn again. */
  dropped(h: History): Promise<Preview | null> {
    this.setHistory(h);
    return this.refresh({ page: this.preview?.page ?? 1 }, true);
  }

  /** The base's row, once it is here: only the row of the base there is now. */
  setBase(v: Version): void {
    if (v.id === this.baseId) this.base = v;
  }

  /** `off`: what the step drew ahead is off the page again (`Page.takeBack`),
   *  which so shows the state before it: no page has to be drawn first. */
  async stepBack(where: Where | null = null, off = false): Promise<Preview | null> {
    if (!this.history.done.length) return null;
    const had = this.before.get(this.stateOf(this.history));
    this.setHistory(undo(this.history)); this.note = "";
    if (off && had && this.preview?.svg === had.preview.svg) {
      this.known = had.known;
      this.preview = { ...had.preview, svg: this.preview.svg };
      this.stands();
      this.untold = true;
      this.drawSoon();
      return this.preview;
    }
    return this.fromSnap() ?? await this.refresh(where ?? { page: this.preview?.page ?? 1 }, true);
  }

  /** The page an undo goes back to, or a redo on to, where it is drawn already. */
  snapBeside(by: -1 | 1): Preview | null {
    const h = by < 0 ? undo(this.history) : redo(this.history), snap = h === this.history ? undefined : this.snaps.get(this.stateOf(h));
    return snap?.view === JSON.stringify(this.view) ? snap.preview : null;
  }
  /** The last step undone taken again, its bars worked out here (`foreseen`): `ahead` follows, as after a press. */
  again(): void {
    for (const o of this.history.undone[this.history.undone.length - 1] ?? []) this.waits(o);
    this.setHistory(redo(this.history));
  }

  async stepAgain(): Promise<Preview | null> {
    if (!this.history.undone.length) return null;
    this.setHistory(redo(this.history)); this.note = "";
    return this.fromSnap() ?? await this.refresh(null, true);
  }

  // ------------------------------------------------------------ ahead of the desk

  /** Why a press cannot be made, where that is certain here (`foresee.refusal`): it is then nobody's question. */
  refusal(step: Op[]): string | null {
    const seen = new Set<string>();
    for (const op of step) {
      const at = `${op.part} ${op.measure}`, bar = seen.has(at) ? undefined : [...this.known.values()].find((b) => b.part === op.part && b.measure === op.measure);
      seen.add(at);                                // (an operation before it in the same bar may have made it possible)
      const over = (by: -1 | 1) => (bar!.measure + by < 0 || (this.preview && bar!.measure + by >= this.preview.measures) ? null
        : [...this.known.values()].find((b) => b.part === op.part && b.measure === bar!.measure + by));
      const no = bar ? refusal(bar, op, step.length > 1 ? undefined : over) : null;
      if (no) return no;
    }
    return null;
  }

  /** The bars a press makes, worked out here at once; null where one of its
   *  operations is not certain here, and the press waits for the desk's answer. */
  foreseen(step: Op[]): Ahead[] | null {
    if (this.workedOut.known !== this.known) this.workedOut = { known: this.known, by: new Map() };
    const key = JSON.stringify([this.preview?.measures, step]), had = this.workedOut.by.get(key);
    if (had !== undefined) return had;
    const made = this.foresee(step);
    this.workedOut.by.set(key, made);
    return made;
  }
  /** What the presses asked about make, of the bars there are now: asked beforehand (`Page.beforehand`), the press has it. */
  private workedOut = { known: null as Map<string, Bar> | null, by: new Map<string, Ahead[] | null>() };
  private foresee(step: Op[]): Ahead[] | null {
    const now = this.preview;
    if (!now || !this.desk.quick) return null;
    const made = new Map<string, { was: Bar; now: Foreseen }>();
    let last: string[] = [];
    const at = (part: unknown, measure: number): Bar | undefined => {
      for (const b of this.known.values()) if (b.part === part && b.measure === measure) return made.get(b.id)?.now.bar ?? b;
      return undefined;
    };
    for (const op of step) {
      if (typeof op.measure !== "number" || (op.to_measure !== undefined && op.to_measure !== op.measure)) return null;
      const measure = op.measure, bar = at(op.part, measure);
      if (!bar) return null;
      const voice = (staff: number, layer: number): string | null => {
        for (const b of this.known.values()) if (b.part === op.part) for (const e of b.events) if (e.staff === staff && e.layer === layer) return e.voice;
        return null;
      };
      const beside = (by: -1 | 1) => (measure + by < 0 || measure + by >= now.measures ? null : at(op.part, measure + by));
      const alone = foresee(bar, op, voice, beside), after = alone || op.op !== "tie" ? null : beside(1), both = after ? foreseeOver(bar, op, after) : null;
      if (!alone && !both) return null;
      const put = (bar: Bar, got: Foreseen) => {
        const before = made.get(bar.id);
        made.set(bar.id, { was: before?.was ?? bar, now: before ? { ...got, from: got.from.map((i) => (i === null ? null : before.now.from[i])), counted: got.counted || before.now.counted } : got });
      };
      put(bar, alone ?? both![0]);
      if (both) put(after!, both[1]);
      last = (alone ?? both![0]).select;
    }
    if (!made.size) return null;
    const all = [...this.known.values()];
    return [...made.values()].map(({ was, now: got }) => ({ was, now: { ...got, select: last },
      others: all.filter((b) => b.measure === was.measure && b.part !== was.part), around: [at(was.part, was.measure - 1) ?? null, at(was.part, was.measure + 1) ?? null] }));
  }

  /** The bars worked out for the press just pushed, taken as told: the page
   *  is as the editor has it until the desk's answer (`told`). */
  ahead(list: Ahead[]): Preview {
    const fresh = new Map(list.map((a) => [a.now.bar.id, a.now.bar] as const)), now = this.preview!;
    this.before.set(this.stateOf(this.history), { known: this.known, preview: now });
    while (this.before.size > 16) this.before.delete(this.before.keys().next().value!);
    this.known = new Map([...this.known, ...fresh]);
    this.preview = { ...now, select: list[0].now.select, bars: now.bars.map((b) => fresh.get(b.id) ?? b) };
    this.stands();
    this.untold = true;
    this.counting ||= list.some((a) => a.now.counted);
    return this.preview;
  }

  /** The desk's own answer for the presses taken ahead, one question at a
   *  time and always for the last press.  False where one of them cannot be
   *  made: it is out of the history, and the page has to be put back.
   *  `drawing`: the page is being drawn behind too; where this device's
   *  editor is not up yet it is not, and the server's page is the answer. */
  told(after?: Promise<unknown>, drawing = true): Promise<boolean> {
    const work = async (): Promise<boolean> => {
      for (let gate = after; this.untold; gate = undefined) {
        const now = this.history, got = await this.quickly(gate);
        if (got === false) { this.sure(); return false; }
        if (this.past(now)) { await this.mid; continue; }
        // (up by now: the page is still to be drawn)
        if (got && !drawing && !this.redrawing) this.drawSoon();
        // (no answer: the page drawn behind tells the bars)
        if (!got && !this.redrawing) {
          const refused = this.refusals;
          await this.refresh({ page: this.preview?.page ?? 1 }, true, true);
          if (refused !== this.refusals) { this.sure(); return false; }
          if (this.past(now)) { await this.mid; continue; }
        }
        if (got || !this.redrawing) { if (now === this.history) this.sure(); }
        // (the page on its way tells it: asked again only for another press.  Asked every 20 ms, a tie put 60 questions to it.)
        else while (this.redrawing && this.untold && now === this.history) await new Promise((done) => setTimeout(done, 20));
      }
      return true;
    };
    const mine = (this.asking ?? Promise.resolve()).then(work);
    this.asking = mine.catch(() => {});
    return mine;
  }
  private sure(): void { this.untold = false; this.counting = false; }
  /** A press put in, took out or changed the length of notes, and the desk has not told the bar yet. */
  get unsettled(): boolean { return this.counting; }
  /** Every press taken ahead is told: before a press that names a note by its number. */
  async settled(): Promise<void> { while (this.counting && this.asking) await this.asking; }

  // ------------------------------------------------------------ the pages

  /** The state the history is in now, from a page drawn for it before. */
  fromSnap(): Preview | null {
    const snap = this.snaps.get(this.stateOf(this.history));
    if (!snap || snap.view !== JSON.stringify(this.view)) return null;
    this.asked += 1;                               // a drawing on its way for another state is not shown
    this.known = new Map(snap.preview.bars.map((b) => [b.id, b] as const));
    this.whole(snap.preview);
    this.toDrawing(this.history, snap.preview);
    return snap.preview;
  }

  /** Steps taken out of the history because they cannot be made. */
  private refusals = 0;
  /** The version with the edits so far, drawn.  `behind`: what the screen shows
   *  is ahead of it, and a page from before the last press is not shown. */
  async refresh(where: Where | null, changed = false, behind = false): Promise<Preview | null> {
    this.busy = true; this.error = "";
    this.asked += 1;
    let skipped = 0;                               // operations in the version drawn from, not posted
    const moves = this.moves, of = this.history;
    try {
      this.lastView = JSON.stringify(this.view);
      const how = this.lastView, { version, ops, from } = this.target();
      skipped = from;
      const got = await this.desk.post<Preview>(version, "preview", { ops, view: this.view, ...(where ?? {}) });
      // the base moved meanwhile: a page of the old one is neither shown nor kept
      if (moves !== this.moves) return null;
      this.keepSnap(of, got, how);
      if (behind && this.past(of)) return null;
      this.known = new Map([...(changed ? [] : this.known), ...got.bars.map((b) => [b.id, b] as const)]);
      this.whole(got, of);
      if (of === this.history) this.toDrawing(of, got);
      return got;
    } catch (e) {
      if (moves !== this.moves) return null;       // refused or failed on the old base: nothing of it holds
      const refused = this.refusedOp(e);
      // (pressed on meanwhile: the question is put again with those)
      if (behind && of !== this.history) return null;
      if (refused !== null) {
        this.refusals += 1;
        // It cannot be done: the list goes on without that step.
        this.setHistory(dropFrom(this.history, skipped + refused));
        this.note = (e as Error).message;
        if (this.preview === null) await this.refresh({ page: 1 });
      } else this.error = e instanceof ApiError && e.status === 0 ? UNREACHABLE : (e as Error).message;
      return null;
    } finally { this.busy = false; }
  }

  /** The bars a press changed, told by this device before the page is drawn
   *  (`desk.quick`): the page on the screen stays, with what the press wrote
   *  drawn over it, and the page drawn again follows (`drawSoon`).  Null
   *  where the page has to be drawn first; false where the edit cannot be made.
   *  `after`: the question is put at once, and its answer taken only once
   *  that has come (the press's frame, so that the worker answers while the
   *  frame is made, and its answer is not worked through in it). */
  async quickly(after?: Promise<unknown>): Promise<Preview | null | false> {
    if (!this.preview) return null;
    let skipped = 0, asked = this.history;
    const moves = this.moves;
    try {
      const { version, ops, from } = this.target(), of = this.history;
      asked = of;
      skipped = from;
      const got = await this.desk.quick<Pick<Preview, "bars" | "said" | "select" | "flags" | "measures">>(version, ops).finally(() => after);
      const now = this.preview;
      if (!got || !now || moves !== this.moves || this.past(of)) return null;
      const fresh = new Map(got.bars.filter((b) => !this.untold || !alike(this.known.get(b.id), b)).map((b) => [b.id, b] as const));
      // (worked out ahead and right: nothing on the screen has to be gone through again)
      if (this.untold && !fresh.size && alike([now.select, now.flags, now.measures, now.said], [got.select, got.flags, got.measures, got.said])) return now;
      this.known = new Map([...this.known, ...fresh]);
      this.preview = { ...now, ...got, bars: now.bars.map((b) => fresh.get(b.id) ?? b) };
      return this.preview;
    } catch (e) {
      const refused = this.refusedOp(e);
      if (refused === null || moves !== this.moves || asked !== this.history) return null;
      this.setHistory(dropFrom(this.history, skipped + refused));
      this.note = (e as Error).message;
      return false;
    }
  }

  /** Edit is entered: the device's editor got ready for the first press. */
  warm(): void {
    const { version, ops } = this.target();
    void this.desk.warm?.(version, ops);
  }

  /** A page drawn whole is the one shown: every press up to it is on it. */
  private whole(got: Preview, of = this.history): void {
    this.preview = got;
    this.stands(of);
    this.unshown = new Set();
    this.exact = { preview: got, ops: flat(of), state: this.stateOf(of), moves: this.moves, view: this.lastView };
    this.sure();
  }
  /** The page shown is the one drawn whole, of the history as it is now. */
  private get stood(): boolean {
    const e = this.exact;
    return !!e && e.state === this.stateOf(this.history) && e.moves === this.moves && e.view === JSON.stringify(this.view) && e.preview.svg === this.preview?.svg;
  }
  /** What the device needs to tell the page from the last one drawn: that
   *  one's edits, of those counted `from` a version, and how it stands.  Null
   *  where the edits since are no longer only added to it. */
  private since(from: number): { was: number; lines: number[]; tops: number[]; frame: unknown } | null {
    const e = this.exact, all = flat(this.history);
    if (!this.desk.settles || !e || e.moves !== this.moves || e.view !== JSON.stringify(this.view) || e.ops.length < from
      || e.ops.length > all.length || !e.ops.every((o, k) => all[k] === o)) return null;
    e.stands ??= linesOf(e.preview.svg);
    return e.stands && { was: e.ops.length - from, ...e.stands, frame: e.preview.frame ?? null };
  }

  /** The page put together from the last one drawn, the line pressed and
   *  where its lines stand, taken as the page: it is the one a drawing of
   *  the whole would give (`desk.Desk.settle`), and none is made.  False
   *  where that cannot be done and the page has to be drawn. */
  private async takeSettled(got: Line<Bar>, page: Standing<Bar>, where: LineWhere, still: () => boolean, version: string): Promise<boolean> {
    const e = this.exact, of = this.history;
    if (!page.tops || !e?.stands) return false;
    const svg = settledPage(e.preview.svg, got, where, e.stands.tops, page.tops);
    if (!svg) return false;
    // (its flags, what is selected and said are `quick`'s to tell, which was asked before the line)
    if (!page.told && this.untold && this.asking) await Promise.race([this.asking, new Promise((done) => setTimeout(done, 500))]);
    if (!still() || !this.preview || (!page.told && this.untold)) return false;
    const now = this.preview, bars = new Map(now.bars.map((b) => [b.id, b] as const)), drawn = page.told ? barsIn(svg) : null;
    if (drawn) for (const [id, b] of bars) if (!drawn.has(b.measure)) bars.delete(id);
    for (const b of page.told ? page.told.bars.filter((b) => drawn!.has(b.measure)) : got.bars) if (drawn || bars.has(b.id)) bars.set(b.id, b);
    const next: Preview = { ...now, ...page.told, ...(page.told ? { of: version, is: undefined } : {}), svg, lined: undefined, frame: page.frame,
      bars: drawn ? [...bars.values()].sort((a, b) => a.p - b.p || a.measure - b.measure) : [...bars.values()] };
    this.known = new Map([...this.known, ...next.bars.map((b) => [b.id, b] as const)]);
    this.whole(next);
    this.exact!.stands = { lines: e.stands.lines, tops: page.tops };
    this.keepSnap(of, next, this.lastView);
    this.toDrawing(of, next);
    this.misses = 0;
    this.unproven += 1;
    performance.mark?.("page exact settled");
    this.unchecked();
    if (this.unproven >= CHECK_AFTER) this.checkSoon();
    return true;
  }

  /** The page drawn measured in a pause, where the last presses showed that it is needed: the next ones can then say
   *  where its lines stand.  As much work as a page drawn, once for the page and not for every press on it. */
  private measureSoon(): void {
    this.notMeasured();
    if (!this.unmeasured || !this.desk.ruler) return;
    this.notMeasured = whenQuiet(() => {
      const e = this.exact, { version, ops, from } = this.target(), since = this.since(from);
      if (!e || !since || !this.stood || !e.preview.frame) return;
      const where = { from: since.lines[0], through: e.preview.through, first: since.lines[0], end: since.lines[1] ?? e.preview.through, ...since, ...ofPaper(e.preview) };
      void this.desk.ruler!(version, ops, this.view, where).then((plain) => {
        // (as long as no other page was drawn meanwhile: the ones put together from it since say so themselves)
        if (this.exact === e && plain) { e.preview.frame = { ...(e.preview.frame as object), plain }; this.unmeasured = false; }
      });
    }, MEASURE_QUIET, MEASURE_QUIET);
  }

  /** Pages put together here are held against one drawn whole, once a pause:
   *  the worker that draws then has the edits too, and were one ever not
   *  what a drawing gives, it is put right.  `saved`: the version was, which
   *  its pages are laid out by from then on; how this one is then is asked
   *  for the next press to be told by, and a page that would be laid out
   *  otherwise stays as it is until then. */
  private checkSoon(saved = false): void {
    this.unchecked();
    this.unchecked = whenQuiet(() => {
      const e = this.exact, now = this.history;
      if (!e || !this.stood) return;
      const { version, ops } = this.target();
      void this.desk.post<Preview>(version, "preview", { ops, view: this.view, page: e.preview.page }, { device: true, later: true }).then((got) => {
        if (this.exact !== e || this.past(now) || !this.stood) return;
        const p = patchOf(e.preview.svg, got.svg);
        this.unproven = 0;
        const same = () => { e.preview.frame = got.frame; if (!saved) performance.mark?.("page settled right"); };
        if (p && !p.bars.length && !p.systems?.length && !p.moved?.length) { same(); return; }
        // (a slur's bend a tenth of a pixel otherwise: it goes by how far down the page it was drawn)
        const plain = (text: string) => text.replace(/ d="M[^"]*C[^"]*"/g, ""), mine = splitBars(e.preview.svg)?.bars ?? [], theirs = splitBars(got.svg)?.bars ?? [];
        const a = drawingId(e.preview.svg) ?? "", b = drawingId(got.svg) ?? "";
        const bends = mine.length === theirs.length && mine.every((bar, k) => plain(compared(bar.text, a)) === plain(compared(theirs[k].text, b)));
        if (bends) { same(); return; }
        if (saved) {
          // The version saved is spaced otherwise (its bars are no longer marked as worked on).  The page shown stays
          // until the next press, which is told from the one now drawn, where the same bars are on the same lines.
          const was = linesOf(e.preview.svg), is = linesOf(got.svg);
          if (was && is && got.through === e.preview.through && got.page === e.preview.page && alike(was.lines, is.lines)) this.exact = { ...e, preview: got, stands: is };
          return;
        }
        performance.mark?.("page settled wrong");
        console.warn("A page put together on this device was not the one drawn: put right.");
        this.keepSnap(now, got, e.view);
        this.known = new Map([...this.known, ...got.bars.map((b) => [b.id, b] as const)]);
        this.whole(got);
        this.toDrawing(now, got);
      }).catch(() => {});
    }, saved ? SAVED_QUIET : CHECK_QUIET, saved ? SAVED_QUIET : CHECK_QUIET);
  }

  /** The line pressed drawn again and put into the page shown, before the
   *  page is (`desk.line`): one at a time, for the last press there is.  What
   *  it makes is only shown, never kept or handed on: the page drawn behind
   *  it (`drawSoon`) replaces it.  Nothing is shown where a press is on no
   *  line or on another than the ones before it whose page is not here yet. */
  private lineSoon(after?: Promise<unknown>): void {
    if (!this.desk.line) return;
    if (this.lining) { this.linedAgain = true; return; }
    this.lining = true;
    this.lineWork = (async () => {
      try {
        do {
          this.linedAgain = false;
          const on = this.preview, bars = this.unshown, now = this.history, at = this.asked, moves = this.moves;
          const where = on && bars?.size ? lineOf(on.svg, bars, on.through) : null;
          if (!on || !where) continue;
          const { version, ops, from } = this.target(), drawn = [...bars!], since = this.since(from), asked = { ...where, ...since, ...ofPaper(on) };
          const still = () => !this.past(now) && at === this.asked && moves === this.moves;
          const got = await this.desk.line!<Line<Bar>>(version, ops, this.view, asked).finally(() => after);
          if (!got && still()) { this.misses += 1; performance.mark?.("page not settled: no line"); }
          if (!got || !still() || this.preview?.svg !== on.svg) continue;
          if (since && got.page?.tops && await this.takeSettled(got, got.page, where, still, version)) continue;
          if (!still() || this.preview?.svg !== on.svg) continue;
          const svg = withLine(on.svg, got, where);
          if (!svg) continue;
          const fresh = new Map(got.bars.map((b) => [b.id, b] as const));
          this.known = new Map([...this.known, ...fresh]);
          this.preview = { ...this.preview, svg, lined: true, bars: this.preview.bars.map((b) => fresh.get(b.id) ?? b) };
          for (const m of drawn) this.unshown?.delete(m);
          const need = got.page?.need;
          if (need === "was") {
            const page = await this.desk.settle!<Standing<Bar>>(version, ops, this.view, asked);
            if (!still() || (page && await this.takeSettled(got, page, where, still, version))) continue;
            this.unmeasured ||= page?.need === "plain";
          } else this.unmeasured ||= need === "plain";
          this.misses += 1;
          performance.mark?.(`page not settled: ${since ? need ?? "no page" : "nothing to tell it from"}`);
        } while (this.linedAgain);
      } finally { this.lining = false; }
    })();
  }

  /** Draw the page again behind what the screen shows, once for all the
   *  presses made while it was being drawn; the page goes to the drawing.
   *  `after`: as `quickly`'s, for the first page asked: posted at once,
   *  taken once that has come. */
  drawSoon(after?: Promise<unknown>): void {
    this.lineSoon(after);
    if (this.redrawing) { this.pressedAgain = true; return; }
    this.redrawing = true;
    void (async () => {
      try {
        let first: Promise<unknown> | undefined = after;
        do {
          // The page may be told without being drawn (`takeSettled`): that is a tenth of the work.  Where the last few
          // were not, it is drawn meanwhile.
          while (this.lining && this.desk.settles && this.misses < MISSES) await this.lineWork;
          this.pressedAgain = false;
          if (this.stood) continue;
          const now = this.history, at = this.asked, moves = this.moves, how = JSON.stringify(this.view), { version, ops } = this.target();
          const gate = first; first = undefined;
          const got = await this.desk.post<Preview>(version, "preview", { ops, view: this.view }, gate ? { after: gate } : undefined).finally(() => gate);
          if (this.stood) continue;                // (told by its line meanwhile)
          if (moves === this.moves) this.keepSnap(now, got, how);
          // Pressed again meanwhile, or another page asked for: not this one.
          if (this.pressedAgain || this.past(now) || at !== this.asked || moves !== this.moves) continue;
          this.known = new Map([...this.known, ...got.bars.map((b) => [b.id, b] as const)]);
          this.whole(got);
          this.unproven = 0;
          performance.mark?.("page exact drawn");
          this.measureSoon();
          this.toDrawing(now, got);
        } while (this.pressedAgain);
      } catch (e) { if (!(e instanceof ApiError && e.status === 409)) this.error = (e as Error).message; }
      finally { this.redrawing = false; }
    })();
  }

  // ------------------------------------------------------------ inside

  /** The page shown is of the history as it is now. */
  private stands(of = this.history): void { this.pageOf = { state: this.stateOf(of), moves: this.moves }; }

  private setHistory(h: History): void {
    const was = this.target().version;
    this.mid = null;
    this.history = h;
    // an undo back past a batch, or a redo forward over it again: the drawing's version is the other one
    if (this.drawing && this.sentOps.length && was !== this.target().version) void this.drawing.reload(this.target().version);
    this.onpush(h);
  }

  /** The history still begins with the operations the last batch holds. */
  private onPrevious(all: Op[]): boolean {
    return all.length >= this.sentOps.length && this.sentOps.every((o, k) => all[k] === o);
  }

  private stateOf(h: History): Op[] { return h.done[h.done.length - 1] ?? EMPTY; }

  private keepSnap(of: History, got: Preview, how: string): void {
    const key = this.stateOf(of);
    this.snaps.delete(key);
    this.snaps.set(key, { preview: got, view: how });
    while (this.snaps.size > 16) this.snaps.delete(this.snaps.keys().next().value!);
  }

  /** A page drawn for history `of` (the history now) to the drawing, where
   *  the drawing has a page of another: local where every step between the
   *  two changed notes inside their own bar. */
  private toDrawing(of: History, got: Preview): void {
    if (!this.drawing || of === this.drawnFor) return;
    const was = this.drawnFor.done, now = of.done;
    let same = 0;
    while (same < was.length && same < now.length && was[same] === now[same]) same++;
    const steps = [...was.slice(same), ...now.slice(same)], local = steps.every((step) => step.every(inside));
    const bars = local ? steps.flat().map((o) => o.measure) : [];
    this.drawnFor = of;
    const named = steps.flat().map((o) => (o.alone as string[] | undefined) ?? (o.part ? [o.part] : null));
    this.drawing.edited(got, { local, bars: local && bars.every((b) => typeof b === "number") ? bars as number[] : null,
      parts: got.sheets && named.every((p) => !!p) ? (named as string[][]).flat() : null });
  }

  private refusedOp(e: unknown): number | null {
    const detail = e instanceof ApiError && e.status === 409 ? (e.detail as { op?: number } | undefined) : undefined;
    return detail && typeof detail.op === "number" ? detail.op : null;
  }
}
