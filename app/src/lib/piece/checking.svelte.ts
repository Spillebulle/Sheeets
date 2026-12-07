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
import { doubtsOn, OFFERS, reviewOrder, type Doubt } from "../doubts";
import { withMark, withRemark, withoutRemark, type PieceFeedback, type Remark } from "../feedback";
import { Outbox, isNamed, newId, realId } from "../outbox";
import { percussion } from "../percussion";
import type { Piece, Version } from "../types";
import { CURRENT_MOVED, type Autosave } from "./autosave.svelte";

/** Stored bars of the saved version: `measure` to `upTo` of `part`. */
export type Selected = { part: string; measure: number; upTo: number };

type Deps = {
  api: Pick<Api, "get" | "put" | "post" | "del">; piece: Piece; version: Version;
  autosave: Pick<Autosave, "take" | "setBack" | "unsent" | "note">;
  /** A version was made here (a choice taken or undone): its id, at once. */
  onversion: (versionId: string) => void;
};

export const ALL_ANSWERED = "Every doubt has an answer. Still put the reading beside the original before trusting it.";

export const UNDO_WAITS = "Undo waits until what is not sent yet has been saved.";

const whereOf = (d: Doubt): string => (d.number ? `Bar ${d.number}` : d.page ? `Page ${d.page}` : "The whole piece");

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

  readonly order: Doubt[] = $derived(reviewOrder(this.version.doubts));
  readonly left: number = $derived(this.order.filter(toAnswer).length);

  private api: Deps["api"];
  private piece: Piece;
  private autosave: Deps["autosave"];
  private tellHost: Deps["onversion"];
  private looks = new Map<number, Promise<Look>>();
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

  private selectDoubt(d: Doubt): void {
    this.selected = d.index;
    this.note = "";
    this.look = null;
  }

  private async showLook(d: Doubt): Promise<void> {
    const asked = this.lookOf(d).catch(() => ({ index: d.index, choices: [], scan: null }) as Look);
    const ahead = this.order.slice(this.order.findIndex((x) => x.index === d.index) + 1).filter(toAnswer).slice(0, 3);
    void asked.then(async () => { for (const next of ahead) await this.lookOf(next).catch(() => {}); });
    const found = await asked;
    if (this.selected === d.index && !this.closed) this.look = found;
  }

  private lookOf(d: Doubt): Promise<Look> {
    let found = this.looks.get(d.index);
    if (!found) {
      // A bar just changed is drawn from the version that is being made.
      found = (this.taking.some((t) => sameBar(t, d)) ? this.answers.idle() : Promise.resolve())
        .then(() => this.api.get<Look>(`/api/versions/${this.versionId}/doubts/${d.index}/choices`));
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

  answer(d: Doubt, state: Doubt["state"]): void {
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
    if (state !== "open") void this.advance(d.index);
  }

  /** A card was tapped: the file's bar is "right", another is taken or, where
   *  it cannot be, marks the bar as still to fix. */
  async choose(choice: Choice): Promise<void> {
    const current = this.version.doubts.find((d) => d.index === this.selected);
    if (!current) return;
    const asked = request(choice, current);
    if (asked.kind === "take") await this.take(asked.doubt);
    else this.answer(current, asked.state);
  }

  /** Take what doubt `index` offers, through autosave: after the edits not yet
   *  sent and on top of them.  Settles when the version is made or refused;
   *  offline it waits, listed in `waiting`. */
  async take(index: number, instrument?: string): Promise<void> {
    const d = this.version.doubts.find((x) => x.index === index);
    if (!d || this.busy) return;
    this.error = "";
    const what = instrument ? `${percussion(instrument)?.name.toLowerCase() ?? "the instrument"} from here on`
      : OFFERS[d.take ?? "second-engine-bar"]?.done ?? "the suggestion was put in the reading";
    const from = this.versionId, before = d.state;
    const mine: Extract<Done, { kind: "take" }> = { kind: "take", version: from, parent: from, doubt: index, where: whereOf(d), what };
    const inPlace = staysPut(d.take);
    let made: string | null = null;
    this.taking = [...this.taking, d];
    this.done = [...this.done, mine];
    this.waiting = [...this.waiting, index];
    // The choices of every other doubt on this bar are of the bar as it was.
    for (const x of this.version.doubts) if (x.index !== index && sameBar(x, d)) this.looks.delete(x.index);
    this.answers.send(async () => {
      const parent = this.versionId;
      made = await this.autosave.take(index, instrument, { part: d.part, measure: d.measure });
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
    });
    if (inPlace) {
      this.setState(index, "taken");
      void this.advance(index);
      await this.answers.idle();
      return;
    }
    // The bars after this one move: nothing more is shown until the host has
    // the version the choice made.
    this.busy = true;
    this.looks.clear();
    this.then = () => { this.busy = false; void this.advance(index); };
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
        // (the version comes back later, through the host: selecting the doubt
        // then must not wipe what the undo said)
        const said = `Undone: ${top.where} is as it was.`;
        this.then = (v) => { const back = v.doubts.find((d) => d.index === top.doubt); if (back) { void this.pick(back); this.note = said; } };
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
