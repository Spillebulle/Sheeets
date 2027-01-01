// Check's state on the piece screen (Task 13): the doubts of one version and
// what is said about its bars (proofreading), in one place.  What the doubts
// screen and the proofreading screen each did is here, moved, so that Check
// can show the selected bar, its doubts and the list together.
//
// Nothing here fetches a page or a drawing.  `load` fetches the doubts and the
// proofreading, and only when the host calls it (in idle time, before Check is
// asked for).  A choice taken goes through the piece's autosave, after the
// edits not yet sent and on top of them; the version it makes is handed to the
// host by its id (`onversion`), and the host's fetch of that version comes
// back through `setVersion`.
//
// Answers and choices go to the server behind the screen, one at a time and in
// the order given (`lib/outbox.ts`): an answer given after a choice goes to the
// version the choice made.
import { ApiError, type Api } from "../api";
import { canUndo, nextToAnswer, request, sameBar, staysPut, toAnswer, type Choice, type Done, type Look } from "../choices";
import { barsOf, barsSaid, changedSince, doubtsOn, OFFERS, reviewOrder, type Doubt } from "../doubts";
import { barState, withMark, withRemark, withoutRemark, type PieceFeedback, type Remark } from "../feedback";
import { Outbox, isNamed, newId, realId } from "../outbox";
import { percussion } from "../percussion";
import { barsRange, joined } from "../select";
import type { Piece, Version } from "../types";
import { CURRENT_MOVED, type Autosave } from "./autosave.svelte";

/** Stored bars of the saved version: `measure` to `upTo` of `part`.  `wide`:
 *  several bars the owner selected together (Shift, or a bar held), answered
 *  as one; a multi-bar rest tapped is one bar and is not. */
export type Selected = { part: string; measure: number; upTo: number; wide?: boolean };

/** What can be said of the bars selected, all at once (the owner, 2026-12-08:
 *  the same answers for a doubt and for proofreading). */
export type BarsSaid = "right" | "wrong" | "corrected";

/** A text a doubt left out for want of a bar, waiting for the bar the owner taps. */
export type Writing = { doubt: number; text: string };

/** What is being corrected in place, once said to be wrong: the doubt it was
 *  started from (or none, for bars proofread) and its bar. */
export type Correcting = { doubt: number | null; bar: Selected };

type Deps = {
  api: Pick<Api, "get" | "put" | "post" | "del">; piece: Piece; version: Version;
  autosave: Pick<Autosave, "take" | "setBack" | "unsent" | "note">;
  /** A version was made here (a choice taken or undone): its id, at once. */
  onversion: (versionId: string) => void;
};

export const ALL_ANSWERED = "Every doubt has an answer. Still put the reading beside the original before trusting it.";

export const UNDO_WAITS = "Undo waits until what is not sent yet has been saved.";

const whereOf = (d: Doubt): string => (d.number ? barsSaid(d) : d.page ? `Page ${d.page}` : "The whole piece");

/** A doubt's choices, with the version they were asked of. */
type Asked = Look & { asked?: string };

export class Checking {
  /** The version answers and remarks go to: set at once by a choice, or by `follow`. */
  versionId = $state("");
  /** Its row, replaced when the host's fetch of it lands (`setVersion`). */
  version = $state.raw<Version>(null as unknown as Version);
  feedback = $state.raw<PieceFeedback | null>(null);
  look = $state.raw<Look | null>(null);
  selected = $state<number | null>(null);
  bar = $state.raw<Selected | null>(null);
  /** The choices made here, the last one last. */
  done = $state.raw<Done[]>([]);
  busy = $state(false);
  error = $state("");
  note = $state("");
  /** Doubts whose choice is handed to autosave and not yet made (offline it waits). */
  waiting = $state.raw<number[]>([]);
  /** Correcting in place, from "Reading is wrong": "Done" says the bar is now right. */
  correcting = $state.raw<Correcting | null>(null);
  /** A text waiting for the bar the owner taps, to be written there. */
  writing = $state.raw<Writing | null>(null);

  readonly order: Doubt[] = $derived(reviewOrder(this.version.doubts));
  readonly left: number = $derived(this.order.filter(toAnswer).length);

  private api: Deps["api"];
  private piece: Piece;
  private autosave: Deps["autosave"];
  private tellHost: Deps["onversion"];
  private looks = new Map<number, Promise<Asked>>();
  /** Doubts taken here and not yet in the version shown. */
  private taking: Doubt[] = [];
  /** Answers given here and not yet sent: kept over a version row that lands meanwhile. */
  private unsentStates = new Map<number, Doubt["state"]>();
  /** What to do when the row of `versionId` lands. */
  private then: ((v: Version) => void) | null = null;
  /** The version a choice that moves bars made, while the list waits for its
   *  row: a later version followed meanwhile does not keep it waiting. */
  private awaited: string | null = null;
  private closed = false;
  private answers: Outbox;
  private said: Outbox;
  /** The proofreading the server is known to have, for putting back what it would not take. */
  private base: PieceFeedback | null = null;

  constructor(deps: Deps) {
    this.api = deps.api;
    this.piece = deps.piece;
    this.autosave = deps.autosave;
    this.tellHost = deps.onversion;
    this.version = deps.version;
    this.versionId = deps.version.id;
    this.answers = new Outbox((failed) => this.answered(failed));
    this.said = new Outbox((failed) => {
      if (failed) this.error = failed;
      this.refresh().catch((e) => {
        this.error ||= (e as Error).message;
        if (failed && this.base) this.feedback = this.base;
      });
    });
  }

  /** The doubts and the proofreading of the version, from the server. */
  async load(): Promise<void> {
    const asked = this.versionId;
    // Each on its own: the doubts are shown though the proofreading failed.
    const [v, said] = await Promise.allSettled([this.api.get<Version>(`/api/versions/${asked}`), this.refresh()]);
    if (v.status === "fulfilled") { if (v.value.id === this.versionId) this.setVersion(v.value); }
    else this.error = (v.reason as Error).message;
    if (said.status === "rejected") this.error ||= (said.reason as Error).message;
  }

  /** The row of the version answers now go to; any other is not the one shown. */
  setVersion(v: Version): void {
    if (this.closed || (v.id !== this.versionId && v.id !== this.awaited)) return;
    this.awaited = null;
    this.version = this.unsentStates.size
      ? { ...v, doubts: v.doubts.map((d) => (this.unsentStates.has(d.index) ? { ...d, state: this.unsentStates.get(d.index)! } : d)) }
      : v;
    const then = this.then;
    this.then = null;
    then?.(this.version);
  }

  /** A version made elsewhere (an edit batch, a rebase): answers and remarks go
   *  to it from now on, and its row comes through `setVersion`. */
  follow(versionId: string): void {
    if (versionId === this.versionId) return;
    this.versionId = versionId;
    // An edit may have changed any bar: every doubt's choices are asked for
    // again, the one shown at once.
    this.looks.clear();
    const shown = this.version.doubts.find((d) => d.index === this.selected);
    if (shown && !this.busy) void this.showLook(shown);
    // Which bars differ from the reading (`changes`, for "I have corrected the
    // reading") is the new version's: asked again once, after a save, never on a turn.
    this.refresh().catch(() => {});
  }

  /** When everything said or answered here has been sent, or refused. */
  async idle(): Promise<void> { await Promise.all([this.answers.idle(), this.said.idle()]); }

  close(): void { this.closed = true; this.then = null; }

  // ------------------------------------------------------------ selecting

  /** Select a doubt, and its bar where it names one; its choices are asked for,
   *  and those of the next few doubts ahead, so that a tap is not a wait. */
  async pick(d: Doubt): Promise<void> {
    this.selectDoubt(d);
    const part = d.part ?? this.feedback?.bars[0]?.part ?? null;
    this.bar = d.measure !== null && part !== null ? { part, measure: d.measure, upTo: d.measure } : null;
    await this.showLook(d);
  }

  /** Select a bar (a tap on the music or the original): with its first doubt to
   *  answer, else its first doubt, else none. */
  pickBar(b: Selected): void {
    this.bar = b;
    const here = doubtsOn(this.order, b.part, b.measure, b.upTo);
    const d = here.find(toAnswer) ?? here[0] ?? null;
    if (!d) { this.selected = null; this.look = null; return; }
    this.selectDoubt(d);
    void this.showLook(d);
  }

  /** Another of the bars the doubt selected is about, `by` further on, round at the ends: the doubt stays. */
  step(by: 1 | -1): void {
    const d = this.version.doubts.find((x) => x.index === this.selected), bars = d ? barsOf(d) : [];
    if (!this.bar || bars.length < 2) return;
    const at = bars.indexOf(this.bar.measure), to = bars[(Math.max(at, 0) + by + bars.length) % bars.length];
    this.bar = { part: this.bar.part, measure: to, upTo: to };
  }

  /** A bar tapped on the music or the original: written to where a text waits
   *  for its bar; else the selection reaching up to it (Shift and a click, or
   *  a bar held: Edit's own way, `select.joined`); else that bar alone. */
  tapBar(b: Selected, extend = false): void {
    if (this.writing) { void this.writeAt(b.part, b.measure); return; }
    const was = this.bar;
    if (extend && was && was.part === b.part) {
      const r = joined(barsRange(0, 0, was.measure, was.upTo), barsRange(0, 0, b.measure, b.upTo));
      this.pickBar({ part: b.part, measure: r.measure, upTo: r.last, wide: r.last > r.measure });
      return;
    }
    this.pickBar(b);
  }

  /** Whether the owner changed any of these bars since the reading. */
  edited(b: Pick<Selected, "part" | "measure" | "upTo">): boolean {
    return changedSince(this.feedback?.changes, b.part, b.measure, b.upTo);
  }

  private selectDoubt(d: Doubt): void {
    this.selected = d.index;
    this.note = "";
    this.look = null;
  }

  private async showLook(d: Doubt, again = 2): Promise<void> {
    const promise = this.lookOf(d);
    const asked = promise.catch(() => ({ index: d.index, choices: [], scan: null }) as Asked);
    const ahead = this.order.slice(this.order.findIndex((x) => x.index === d.index) + 1).filter(toAnswer).slice(0, 3);
    void asked.then(async () => { for (const next of ahead) await this.lookOf(next).catch(() => {}); });
    const found = await asked;
    if (this.selected !== d.index || this.closed) return;
    // Asked of a version left since (a take undone while its choices were on
    // their way): they are that version's, and are asked again of this one.
    // (After an undo the bar offered no reading to correct from: the take's
    // version, where the bar is the other reading, answered last.)
    if (found.asked && found.asked !== this.versionId) {
      if (this.looks.get(d.index) === promise) this.looks.delete(d.index);
      if (again > 0) void this.showLook(d, again - 1);
      return;
    }
    this.look = found;
  }

  private lookOf(d: Doubt): Promise<Asked> {
    let found = this.looks.get(d.index);
    if (!found) {
      // A bar just changed is drawn from the version that is being made.
      found = (this.taking.some((t) => sameBar(t, d)) ? this.answers.idle() : Promise.resolve())
        .then(async () => { const at = this.versionId; return { ...(await this.api.get<Look>(`/api/versions/${at}/doubts/${d.index}/choices`)), asked: at }; });
      this.looks.set(d.index, found);
      found.catch(() => this.looks.delete(d.index));
    }
    return found;
  }

  /** Once a doubt is answered, on to the next one there is to answer. */
  private async advance(from: number): Promise<void> {
    const next = nextToAnswer(this.order, from);
    if (next) await this.pick(next);
    else this.note = ALL_ANSWERED;
  }

  // ------------------------------------------------------------ doubts

  /** An answer; on to the next doubt after it, but never after "wrong" (the
   *  owner, 2026-12-10: "it should let the user do the correct if they want,
   *  and move to the next on their own"). */
  answer(d: Doubt, state: Doubt["state"], advance = true): void {
    if (this.busy) return;
    this.error = "";
    this.unsentStates.set(d.index, state);
    this.answers.send(async () => {
      await this.api.put(`/api/versions/${this.versionId}/doubts/${d.index}`, { state });
      if (this.unsentStates.get(d.index) === state) this.unsentStates.delete(d.index);
    });
    this.done = [...this.done, { kind: "answer", version: this.versionId, doubt: d.index, before: d.state, after: state, where: whereOf(d) }];
    this.setState(d.index, state);
    // An answer taken back leaves the doubt open, here, to answer again.
    if (state !== "open" && state !== "wrong" && state !== "suggestion" && advance) void this.advance(d.index);
  }

  // ------------------------------------------------------------ bars

  /** What is said of the bars selected, as one of the three answers: all of
   *  them right, wrong, or corrected (right as rewritten); null where they
   *  differ or nothing is said. */
  barsState(b: Selected | null = this.bar): BarsSaid | null {
    const f = this.feedback;
    if (!b || !f) return null;
    let right = true;
    for (let m = b.measure; m <= b.upTo; m++) {
      const s = barState(f, b.part, m).state;
      if (s === "wrong") return "wrong";
      if (s !== "right") right = false;
    }
    return right ? (this.edited(b) ? "corrected" : "right") : null;
  }

  /**
   * Say one thing of every bar selected (the owner, 2026-12-08: "mark more
   * than one bar ... to mark more as correct"), and answer the doubts on them
   * with it: right marks them proofread and answers their open doubts right;
   * wrong says each is wrong and answers their open doubts wrong; corrected
   * marks them proofread, takes back any "wrong" said of them here and
   * answers their doubts still to answer or to fix "corrected".  Saying again
   * what is already said takes it back.  The screen first, the server behind.
   */
  sayBars(said: BarsSaid): void {
    const b = this.bar, f = this.feedback;
    if (!b || !f || this.busy) return;
    this.error = "";
    const at = this.versionId, part = b.part, first = b.measure, last = b.upTo;
    const numberOf = (m: number) => f.bars.find((x) => x.part === part)?.numbers[m] || String(m + 1);
    const here = (kind: Remark["kind"]) => f.remarks.filter((r) => r.version_id === f.version_id && r.part === part
      && r.measure !== null && r.measure >= first && r.measure <= last && r.kind === kind);
    let next = f;
    const sends: (() => Promise<unknown>)[] = [];
    const withdraw = (kind: Remark["kind"]) => {
      for (const r of here(kind)) { next = withoutRemark(next, r.id); sends.push(() => this.api.del(`/api/remarks/${realId(r.id)}`)); }
    };
    const mark = (state: "proofread" | "not") => {
      next = withMark(next, part, first, last, state);
      sends.push(() => this.api.post(`/api/versions/${at}/proofread`, { part, first, last, state }));
    };
    const wrongAt = (m: number) => {
      const id = newId(), body = { kind: "wrong" as const, part, measure: m, number: numberOf(m) };
      next = withRemark(next, { id, ...body });
      sends.push(async () => isNamed(id, (await this.api.post<{ id: string }>(`/api/versions/${at}/remarks`, body)).id));
    };
    const doubts = doubtsOn(this.order, part, first, last);
    const back = said === this.barsState(b);
    if (back) {
      // Taken back: the marks or the remarks, and the doubts answered so.
      if (said === "wrong") withdraw("wrong"); else mark("not");
      for (const d of doubts) if (d.state === said) this.answer(d, "open", false);
    } else if (said === "wrong") {
      withdraw("unclear");
      const already = new Set(here("wrong").map((r) => r.measure));
      for (let m = first; m <= last; m++) if (!already.has(m)) wrongAt(m);
      for (const d of doubts) if (toAnswer(d)) this.answer(d, "wrong", false);
    } else {
      withdraw("wrong"); withdraw("unclear");
      mark("proofread");
      for (const d of doubts) {
        if (said === "right" ? toAnswer(d) : toAnswer(d) || d.state === "wrong" || d.state === "suggestion") this.answer(d, said, false);
      }
    }
    if (!sends.length) return;
    this.tell(next, async () => { for (const send of sends) await send(); });
  }

  // ------------------------------------------------------------ a text written at a bar

  /** Wait for the bar the owner taps, to write one of a doubt's texts there. */
  startWrite(d: Doubt, text: string): void {
    if (!d.write?.includes(text)) return;
    this.writing = { doubt: d.index, text };
  }
  cancelWrite(): void { this.writing = null; }
  /** A text whose bar is known, written at it. */
  async writeHere(d: Doubt, text: string): Promise<void> {
    if (d.measure === null || d.part === null) return;
    this.startWrite(d, text);
    await this.writeAt(d.part, d.measure);
  }

  /** The waiting text written at bar `measure` of `part`: a new version, as a
   *  choice taken is, and undone the same way. */
  async writeAt(part: string, measure: number): Promise<void> {
    const w = this.writing;
    this.writing = null;
    if (!w) return;
    await this.take(w.doubt, undefined, { part, measure, text: w.text });
  }

  /** A card was tapped: the file's bar is "right", another is taken or, where
   *  it cannot be, marks the bar as still to fix. */
  async choose(choice: Choice): Promise<void> {
    const current = this.version.doubts.find((d) => d.index === this.selected);
    if (!current) return;
    const asked = request(choice, current);
    if (asked.kind === "take") await this.take(asked.doubt, undefined, undefined, asked.offer);
    else this.answer(current, asked.state);
  }

  // ------------------------------------------------------------ correcting in place

  /** Correcting the bar of doubt `d` (or the bars selected, for none) begins,
   *  from "Reading is wrong"; `from`, a card of another reading, is taken
   *  first, to correct from (the owner, 2026-12-10: "first select which reading
   *  was closest to start from").  False where there is no bar, or the take was
   *  refused. */
  async startCorrecting(d: Doubt | null, from: Choice | null = null): Promise<boolean> {
    const part = d?.part ?? this.bar?.part ?? this.feedback?.bars[0]?.part ?? null;
    const bar: Selected | null = d ? (d.measure !== null && part !== null ? { part, measure: d.measure, upTo: d.measure } : null) : this.bar;
    if (!bar || this.busy) return false;
    if (from?.take) {
      const before = this.done.length;
      await this.take(from.doubt, undefined, undefined, from.id, true);
      if (this.done.length === before) return false;      // refused: said in `error`
      // The reading put in is where correcting starts, not an answer: the doubt
      // that offered it is still to fix until "Done" (the owner, 2026-12-11: it
      // was "marked as handled with second reading and complete, instead of some
      // pending correction status"). Part of the take: one undo takes both back.
      this.quietly(from.doubt, "wrong");
      if (d && d.index !== from.doubt && d.state !== "wrong") this.quietly(d.index, "wrong");
    }
    this.correcting = { doubt: d?.index ?? null, bar };
    return true;
  }

  /** Correcting is done: the bar is said to be right as it now stands,
   *  "corrected" where it was changed since the reading, and its doubts with
   *  it.  The host has sent the edits and followed the version they made. */
  async doneCorrecting(): Promise<void> {
    const c = this.correcting;
    this.correcting = null;
    if (!c) return;
    // (what is said is the version's the edits made: its changes and its marks;
    // asked once what was said here before has gone, or the answer is not taken)
    await this.idle();
    await this.refresh().catch(() => {});
    const said: BarsSaid = this.edited(c.bar) ? "corrected" : "right";
    this.bar = c.bar;
    if (this.barsState(c.bar) !== said) this.sayBars(said);
    // (a doubt said wrong, or whose other reading was taken to correct from, is settled too)
    for (const d of doubtsOn(this.order, c.bar.part, c.bar.measure, c.bar.upTo)) {
      if (d.state === "wrong" || d.state === "suggestion" || d.state === "taken") this.answer(d, said, false);
    }
    if (c.doubt !== null) void this.advance(c.doubt);
  }

  /** A state set as part of something else (no entry of its own to undo). */
  private quietly(index: number, state: Doubt["state"]): void {
    const at = this.versionId;
    this.unsentStates.set(index, state);
    this.answers.send(async () => {
      await this.api.put(`/api/versions/${at}/doubts/${index}`, { state });
      if (this.unsentStates.get(index) === state) this.unsentStates.delete(index);
    });
    this.setState(index, state);
  }

  /** Correcting stops with nothing said: the bar stays as it was answered. */
  stopCorrecting(): void { this.correcting = null; }

  /** Take what doubt `index` offers, through autosave: after the edits not yet
   *  sent and on top of them.  Settles when the version is made or refused;
   *  offline it waits, listed in `waiting`. */
  async take(index: number, instrument?: string, write?: { part: string; measure: number; text: string }, offer?: string, stay = false): Promise<void> {
    const d = this.version.doubts.find((x) => x.index === index);
    if (!d || this.busy) return;
    this.error = "";
    const numbered = (m: number) => this.feedback?.bars.find((b) => b.part === write?.part)?.numbers[m] || String(m + 1);
    const what = write ? `“${write.text}” written at bar ${numbered(write.measure)}`
      : instrument ? `${percussion(instrument)?.name.toLowerCase() ?? "the instrument"} from here on`
      : OFFERS[offer ?? d.take ?? "second-engine-bar"]?.done ?? "the suggestion was put in the reading";
    const from = this.versionId, before = d.state;
    const mine: Extract<Done, { kind: "take" }> = { kind: "take", version: from, parent: from, doubt: index, where: whereOf(d), what };
    const inPlace = write ? true : staysPut(offer ?? d.take);
    let made: string | null = null;
    this.taking = [...this.taking, d];
    this.done = [...this.done, mine];
    this.waiting = [...this.waiting, index];
    // The choices of every other doubt on this bar are of the bar as it was.
    for (const x of this.version.doubts) if (x.index !== index && sameBar(x, d)) this.looks.delete(x.index);
    this.answers.send(async () => {
      const parent = this.versionId;
      made = await this.autosave.take(index, instrument, write ? { part: write.part, measure: write.measure } : { part: d.part, measure: d.measure }, write, offer);
      this.waiting = this.waiting.filter((i) => i !== index);
      this.taking = this.taking.filter((t) => t !== d);
      if (made === null) {
        // Refused, or dropped for another device's version: open to answer again.
        this.error = this.autosave.note || "That choice could not be made.";
        this.done = this.done.filter((x) => x !== mine);
        this.setState(index, before);
        this.busy = false;
        return;
      }
      // What was chosen after this one is on the version this one made.
      // Places counted now: a choice before this one may have been refused and gone.
      // Changed in place, not copied: a later choice still waiting finds its
      // own entry by identity (copies left its parent at the first version,
      // and its undo went back past every choice before it: press-latency).
      const at = this.done.indexOf(mine);
      this.done.forEach((x, k) => { if (k > at && x.version === parent) x.version = made!; });
      mine.version = made; mine.parent = parent;
      this.done = [...this.done];
      this.versionId = made;
      this.tellHost(made);
      // (set here, not by `follow`: which bars differ from the reading is asked here)
      this.refresh().catch(() => {});
    });
    if (inPlace) {
      this.setState(index, "taken");
      if (!stay) void this.advance(index);
      await this.answers.idle();
      return;
    }
    // The bars after this one move: nothing more is shown until the host has
    // the version the choice made.
    this.busy = true;
    this.looks.clear();
    this.then = () => { this.busy = false; if (!stay) void this.advance(index); };
    await this.answers.idle();
    if (made === null) this.then = null;
    else if (this.busy) this.awaited = made;
  }

  /** Take the last choice back.  An answer returns to what it was; a choice
   *  returns the piece to the version it was made on, where the doubt is open again. */
  async undo(): Promise<void> {
    if (this.busy) return;
    // A choice or an edit waiting to be sent (offline it may wait long) comes
    // first; waiting for it here would hold every answer behind it.
    if (this.waiting.length || this.autosave.unsent) { this.note = UNDO_WAITS; return; }
    this.busy = true;
    await this.answers.idle();
    this.busy = false;
    // Asked again: a press in Check's editing may have been made meanwhile.
    if (this.waiting.length || this.autosave.unsent) { this.note = UNDO_WAITS; return; }
    const top = this.done.at(-1);
    if (!top) return;
    if (!canUndo(top, this.versionId)) {
      this.note = "The last choice was made on another version, so it cannot be undone from here.";
      this.done = [];
      return;
    }
    if (top.kind === "take" && this.autosave.unsent) {
      this.note = "Edits not yet sent were made on top of that choice, so it cannot be undone until they are saved.";
      return;
    }
    this.error = ""; this.busy = true;
    try {
      if (top.kind === "answer") {
        await this.api.put(`/api/versions/${this.versionId}/doubts/${top.doubt}`, { state: top.before });
        this.setState(top.doubt, top.before);
        const back = this.version.doubts.find((d) => d.index === top.doubt);
        if (back) void this.pick(back);
      } else {
        // Refused (409) where another device saved since the version shown
        // here: its version is never put aside unseen (`Autosave.makeCurrent`).
        await this.api.put(`/api/pieces/${this.piece.id}`, { current_version_id: top.parent, previous: this.versionId });
        // A press made during the trip was made on the version left: autosave
        // sends it, and meets the undo as a version saved elsewhere.
        if (!this.autosave.setBack(top.parent)) { this.busy = false; return; }
        this.looks.clear();
        this.versionId = top.parent;
        // Which bars differ from the reading is the parent's again: the host
        // does not `follow` a version set here, and the bar went on counting
        // as corrected, with no "Correct from reading N" (the owner, 2026-12-11).
        this.refresh().catch(() => {});
        // (the version comes back later, through the host: selecting the doubt
        // then must not wipe what the undo said; the doubt shown stays shown
        // where it is on the same bar, as when the take was another doubt's offer)
        const said = `Undone: ${top.where} is as it was.`, shown = this.selected;
        this.then = (v) => {
          const taken = v.doubts.find((d) => d.index === top.doubt), here = v.doubts.find((d) => d.index === shown);
          const back = here && taken && sameBar(here, taken) ? here : taken;
          if (back) { void this.pick(back); this.note = said; }
        };
        this.tellHost(top.parent);
      }
      this.done = this.done.slice(0, -1);
      this.note = `Undone: ${top.where} is as it was.`;
    } catch (e) { this.error = e instanceof ApiError && e.status === 409 ? CURRENT_MOVED : (e as Error).message; }
    this.busy = false;
  }

  private setState(index: number, state: Doubt["state"]): void {
    this.version = { ...this.version, doubts: this.version.doubts.map((d) => (d.index === index ? { ...d, state } : d)) };
  }

  /** Everything answered was sent: where something was refused, the version is
   *  read again, so that what the server would not take is to answer again. */
  private async answered(failed: string): Promise<void> {
    if (!failed || this.closed) return;
    this.error = failed;
    this.unsentStates.clear();
    const asked = this.versionId;
    try {
      const found = await this.api.get<Version>(`/api/versions/${asked}`);
      if (this.versionId !== asked || this.answers.waiting) return;
      this.version = found;
      this.looks.clear();
      this.done = [];
    } catch (e) { this.error ||= (e as Error).message; }
  }

  // ------------------------------------------------------------ proofreading

  /** The screen first, the server behind it. */
  tell(next: PieceFeedback, send: () => Promise<unknown>): void {
    this.error = "";
    this.feedback = next;
    this.said.send(send);
  }

  /** Something printed on the original that the reading lacks, or a note, pinned where it is. */
  say(kind: Remark["kind"], what: string, pin: { page: number; x: number; y: number; text: string }): void {
    if (!this.feedback) return;
    const at = this.versionId, id = newId(), body = { kind, what, text: pin.text, page: pin.page, x: pin.x, y: pin.y };
    this.tell(withRemark(this.feedback, { id, ...body }), async () =>
      isNamed(id, (await this.api.post<{ id: string }>(`/api/versions/${at}/remarks`, body)).id));
  }

  /** The whole piece marked proofread, or the marks taken back. */
  all(state: "proofread" | "not"): void {
    if (!this.feedback) return;
    const at = this.versionId;
    this.tell(withMark(this.feedback, null, null, null, state), () => this.api.post(`/api/versions/${at}/proofread`, { state }));
  }

  /** A remark taken back. */
  withdraw(r: Remark): void {
    if (this.feedback) this.tell(withoutRemark(this.feedback, r.id), () => this.api.del(`/api/remarks/${realId(r.id)}`));
  }

  /** The proofreading, from the server again (sending it to the developers changes it). */
  async refresh(): Promise<void> {
    const found = await this.api.get<PieceFeedback>(`/api/pieces/${this.piece.id}/feedback`);
    if (this.closed || this.said.waiting) return;     // more was said meanwhile
    this.feedback = this.base = found;
  }
}
