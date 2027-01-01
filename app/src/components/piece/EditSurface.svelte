<script lang="ts">
  // Edit on the piece screen: the selection, writing, the tools and their
  // questions, acting on the desk's page (`PageStack`'s, a `Page`) through
  // its `edit` props.  Moved from the 0.6.2 editor (`routes/Editor.svelte`),
  // bodies kept.  What changed:
  //
  // - The page is the piece's one live drawing, in Play's print, in Select and
  //   Write alike.  Entering Edit takes the page the drawing has: nothing is
  //   fetched and nothing drawn (`EditSession.seen`).
  // - The history and the presses waiting their turn are the session's, which
  //   outlives this surface; saving is autosave's (no Save button).
  // - The original, the doubts and a bar's feedback are Check's (F15); Edit
  //   keeps Piece and Changes, and Bar on a piece with no original.
  //
  // A press becomes operations (`sheeets.edits`), and the page is drawn again
  // with them made, on this device where that can be and else by the server
  // (`lib/desk.ts`).  They are done in the order they were pressed, so typing
  // faster than the page is drawn loses nothing (`queue`).
  import { paperOf, paperWith, storedIn } from "../../lib/piece/papers";
  import type { Snippet } from "svelte";
  import { flushSync, tick, untrack } from "svelte";
  import { AFTER_PRESS, inSlices } from "../../lib/quiet";
  import { ChevronLeft, ChevronRight, ClipboardPaste, Copy, KeyboardMusic, MousePointer2, PanelRight, Music2, Redo2, Scissors, Trash2, Undo2, ZoomIn, ZoomOut } from "@lucide/svelte";
  import { desk, shell } from "../../lib/client.svelte";
  import { clipNow, keepClip, type Passage } from "../../lib/clip";
  import { stemOf, type Drawn, type Held } from "../../lib/drawn";
  import { besideBar, isHeld, signName, stepped, type Beside } from "../../lib/beside";
  import { askedOn, barOf, type Doubt } from "../../lib/doubts";
  import { beatName, drumAt, headAt, KIT, nextDrum, overBottom, placeName, staffKind } from "../../lib/kit";
  import type { Piece, Version } from "../../lib/types";
  import { inForce, type AllPrefs } from "../../lib/prefs";
  import { offer, until } from "../../lib/measure.svelte";
  import { step as timed } from "../../lib/timing";
  import {
    add, after, barsRange, cmp, frac, joined, lengthOf, num, parse, rangeFields, rowOf, rowsOf, settledRange, spanOf, staffAt, str, valueOf, wholeBars, within, writeAt, xOf,
    ZERO, type Frac, type Range, type Row,
  } from "../../lib/select";
  import { afterFrame } from "../../lib/after.svelte";
  import { TABS, tabFor, type Asking, type Command } from "../../lib/tools";
  import type { Sound } from "../../lib/player";
  import { modeKey } from "../../lib/piece/modes";
  import type { Mode } from "../../lib/piece/route";
  import {
    between, chordEnd, draftIndex, storedBars, emptyHistory, findEvent, inPrinted, keyAction, keyName, lengthLine, nearest, neighbour, stillSelected,
    LENGTHS, noteOps, pitchOf, placeAt, positionOf, shared, TEXT_KINDS, textOp, type Bar, type Ev, type History, type Op, type Preview,
  } from "../../lib/editor";
  import type { Autosave } from "../../lib/piece/autosave.svelte";
  import type { Drawing } from "../../lib/piece/drawing.svelte";
  import type { Ahead, EditSession, Where } from "../../lib/piece/editsession.svelte";
  import { painted } from "../../lib/piece/editing.svelte";
  import { keepOut } from "../../lib/piece/pastlayer";
  import { stateKey } from "../../lib/piece/kept";
  import Ask, { type Question } from "../edit/Ask.svelte";
  import Listen from "../edit/Listen.svelte";
  import RecordStrip, { type Place } from "../edit/Record.svelte";
  import { midi, type Message } from "../../lib/midi";
  import { detect, loadLearnt, roleOf } from "../../lib/controllers";
  import { KNOB_LENGTHS, keyWrites, lengthAt, loadEntry, writtenShift, type Written } from "../../lib/entry";
  import { Kept } from "../../lib/recorder";
  import type { HidAction } from "../../lib/hid/driver";
  import { beatOf, type Pitch } from "../../lib/take";
  import type { Live } from "../../lib/instrument";
  import { GM_DRUMS } from "../../lib/catalogue";
  import Palette from "../edit/Palette.svelte";
  import EditPanels, { type Side } from "./EditPanels.svelte";
  import SaveState from "./SaveState.svelte";
  import type { Aimed, SheetEditProps, Tap } from "./Page.svelte";

  let { session, row = null, autosave, piece, prefs, active, side = $bindable(null), onbar, drawing, sheet, page, doubt = "", hasCheck,
    zoom = $bindable(1), inset = $bindable(null), head, onmode, onsave }: {
    session: EditSession; autosave: Autosave;
    /** The entry's version as it is now: an edit saved makes another than the session began on. */
    row?: Version | null; piece: Piece; prefs: AllPrefs; active: boolean;
    side?: Side | null;
    /** The bar the selection is in, for what shows a bar's facts beside the music (Check's sidebar, Task 14). */
    onbar?: (b: Bar | null) => void;
    /** The entry's live drawing: the page Edit opens on, and the pages turned to, are its. */
    drawing: Drawing;
    /** The desk's page (`PageStack.sheet()`), to foretell an edit on and bring a bar into sight. */
    sheet: () => { foretell(ops: Op[]): () => void; sketch(ops: Op[], ahead: Ahead[], chosen: string[]): boolean; mark(chosen: string[]): boolean;
      turnTo(p: Preview): boolean; landed(): void; takeBack(ops?: Op[]): boolean; beforehand(next: (() => Ahead[] | null)[]): () => void; lay(list: Ahead[], chosen: string[]): () => void; show(measure: number): void } | null;
    /** The page to open on when Edit is entered (`handover.deskPage`). */
    page: number;
    /** Where to open: the number of a doubt, or a bar and which instrument's, "b12.0". */
    doubt?: string;
    /** The piece has an original, so a bar's facts are Check's. */
    hasCheck: boolean;
    /** How many times larger the desk's page is than Play's (`PageStack.deskZoom`). */
    zoom?: number;
    /** How far in from the top and the bottom of the screen the music is: under the bar, over the tools. */
    inset?: { top: number; bottom: number } | null;
    /** The screen's bar, with Edit's tools in it. */
    head: Snippet<[{ tools: Snippet; sub: string }]>;
    onmode: (to: Mode) => void;
    /** Ctrl+S: what is unsent sent now, with a press still on its way to the device (`Editing.flush`). */
    onsave?: () => void;
  } = $props();

  // Mounted resting behind Play, Edit's bar and its palette are made in tasks
  // of their own after the rest (`inSlices`): made with it, the whole was a
  // 170 ms task on the tablet (EditSurface 152, the palette 73, the bar 57),
  // 1.7 s after a piece opened, and a turn could wait behind it (2026-12-11).
  // Entered before they are made, they are made at once.
  // The palette itself is made a group of tools at a time (its drawings were
  // 78 ms of the tablet's main thread in one task, 2026-12-21).
  const ALL = 2 + Math.max(...TABS.map((t) => t.groups.length));
  // Opened straight into Edit there is nothing of it yet: its bar in the first
  // frame, its tools in the next.
  let opening = $state(untrack(() => active));
  let stage = $state(0);
  $effect(() => {
    if (opening) return afterFrame(() => { opening = false; });
    if (active) { stage = ALL; return; }   // (and kept when it rests again)
    if (untrack(() => stage) >= ALL) return;
    const steps = (function* () { while (stage < ALL) { stage += 1; flushSync(); yield; } })();
    const run = inSlices(steps, { quiet: AFTER_PRESS });
    return () => run.stop();
  });

  const NO_HISTORY: History = emptyHistory();
  const shownPage = $derived(session.preview?.page ?? page);
  const pageCount = $derived(session.preview?.pages ?? Math.max(1, drawing.pages));
  const version = $derived(session.base);
  const preview = $derived<Preview | null>(session.preview);
  const history = $derived<History>(session.history ?? NO_HISTORY);
  // Bars seen since the last edit, on this page and on others: a selection
  // may reach over several pages.
  const known = $derived(session.known);

  // What is selected: single notes, a stretch of music, or one sign.
  let ids = $state.raw<string[]>([]);
  let range = $state.raw<Range | null>(null);
  let sign = $state.raw<Held | null>(null);
  let anchor = $state<string | null>(null);      // where a run of notes starts
  let extending = $state(false);
  let gathering = $state(false);                 // a tap adds a note to the picked ones, as with Ctrl held
  // Where the next note goes, while writing.
  let cursor = $state.raw<{ row: number; measure: number; at: Frac } | null>(null);

  let write = $state(false);
  // A bar stays as long as its time signature says.
  let full = $state(remembered(`sheeets.full.${untrack(() => piece.id)}`, (untrack(() => piece.scan_pages) ?? 0) > 0 ? "0" : "1") === "1");
  // `drum`: the drum a tap on a drum staff writes, whatever the height of the
  // tap (a place over the bottom line, `lib/kit.ts`); null, the drum tapped.
  let palette = $state({ type: "quarter", dots: 0, rest: false, layer: 1, head: "normal", cue: false, drum: null as number | null });
  let question = $state.raw<Question | null>(null);
  let clip = $state.raw(clipNow());
  let error = $state("");
  let note = $state("");
  // What the session and autosave say too: a step refused, the server not reached, a change kept on top of another device's.
  const fault = $derived(error || session.error || "");
  const said = $derived(note || session.note || autosave.note || "");

  const ops = $derived(history.done.flat());
  const bars = $derived(preview?.bars ?? []);
  /** Of several printed parts, each on pages of its own, the one on the page: nothing here reaches over to another. */
  const paperOn = $derived(paperOf(preview, preview?.page ?? 1));
  const own = $derived(preview?.sheets?.[paperOn] ?? null);
  let heardPaper = 0;           // the one playback plays
  const all = $derived(own ? [...known.values()].filter((b) => own.parts.includes(b.part)) : [...known.values()]);
  const rows = $derived<Row[]>(rowsOf(all));
  const pickedIds = $derived(range ? within(all, rows, range) : ids);
  /** These notes, those of them that are there: a page changes under the selection (an undo, another page) before it is mended. */
  const foundOf = (list: string[]) => list.map((id) => findEvent(all, id)).filter((f) => !!f);
  const picked = $derived(pickedIds.map((id) => findEvent(all, id)?.ev).filter((e): e is Ev => !!e));
  /** What is selected as a stretch of music. */
  const stretch = $derived<Range | null>(range ?? (ids.length ? spanOf(all, rows, ids) : null));
  /** Notes picked one by one, with others between them that are not. */
  const loose = $derived(!range && ids.length > 0 && !!stretch && (within(all, rows, stretch).some((id) => !ids.includes(id))
    || Array.from({ length: stretch.last - stretch.measure + 1 }, (_, k) => stretch!.measure + k).some((m) => !all.some((b) => b.measure === m))));
  const barAt = $derived(sign ? { p: sign.p, measure: sign.measure } : stretch ? { p: rows[stretch.top]?.p ?? 0, measure: stretch.measure }
    : cursor ? { p: rows[cursor.row]?.p ?? 0, measure: cursor.measure } : null);
  const bar = $derived(barAt ? all.find((b) => b.p === barAt.p && b.measure === barAt.measure) ?? null : null);
  const line = $derived(bar ? lengthLine(bar) : null);
  // What is written over and under the bar selected, to choose from.  A text
  // chosen from the list keeps the list it was chosen from (the end of a line
  // in bar 187 chooses its text in bar 184).
  let listFor = $state.raw<{ p: number; measure: number } | null>(null);
  const knownBar = (p: number, m: number) => all.find((b) => b.p === p && b.measure === m);
  const oneBar = $derived(!!sign || (!!stretch && stretch.measure === stretch.last));
  const listed = $derived.by(() => {
    if (!oneBar) return { at: null, items: [] as Beside[] };
    const from = sign && listFor ? knownBar(listFor.p, listFor.measure) : undefined;
    const there = from ? besideBar(from, knownBar, (m) => barName(m)) : [];
    // (back to the text's own bar where the list it was chosen from no longer holds it)
    if (from && there.some((item) => isHeld(item, sign))) return { at: from, items: there };
    return { at: bar, items: bar ? besideBar(bar, knownBar, (m) => barName(m)) : [] };
  });
  const listBar = $derived(listed.at);
  const items = $derived(listed.items);
  /** The line after the text selected, where it has one: the bar it ends in. */
  const lineOf = $derived.by(() => {
    if (sign?.what !== "text") return null;
    const held = sign, there = all.find((b) => b.p === held.p && b.measure === held.measure);
    return there?.dashed?.find((d) => d.from === held.measure && d.i === held.said.i) ?? null;
  });
  /** Whether a part is on the page (one not named is the first printed part's). */
  const onSheet = (part: string | null | undefined) => !own || own.parts.includes(part ?? preview!.sheets![0].parts[0]);
  const flags = $derived(preview?.flags ?? []);
  $effect(() => { const b = bar; untrack(() => onbar?.(b)); });

  const values = $derived(inForce(prefs, null, piece.id).values);
  /** The doubts shown are the version's the edits have made by now, once its row is here. */
  const doubted = $derived(row && (preview?.is === row.id || preview?.of === row.id) ? row : version);
  const doubtBars = $derived(!values.doubts || !doubted || !preview ? [] : doubted.doubts
    .filter((d) => d.state === "open" && !d.resolved && typeof d.measure === "number" && onSheet(d.part))
    .flatMap((d) => askedOn(d).map((b) => draftIndex(storedBars(preview!, doubted.id), b))).filter((m): m is number => m !== null));

  function remembered(key: string, otherwise: string) { try { return localStorage.getItem(key) ?? otherwise; } catch { return otherwise; } }
  const remember = (key: string, value: string) => { try { localStorage.setItem(key, value); } catch { /* this visit only */ } };

  // ------------------------------------------------------------- entering

  // Entered (every time, not only the first): the page the drawing has for
  // the place Play handed over, with no trip.  The first time, the doubt or
  // bar it was opened for, or writing where a piece written here is empty.
  let first = true;
  /** Settles once the page of the last entry is shown: a doubt is opened after it. */
  let entered: Promise<unknown> = Promise.resolve();
  $effect(() => {
    if (!active) return;
    const at = page;
    untrack(() => {
      error = ""; note = "";
      session.view = drawing.view;
      const was = first;
      first = false;
      entered = enter(at, was);
      void entered.then(() => session.warm());
    });
  });
  async function enter(at: number, firstTime: boolean) {
    const now = drawing.isFresh(at) ? drawing.now(at) : null;
    if (!(now && session.seen(now)) && !session.standing(at)) await queue(() => showPage(at));
    // (a doubt or bar asked for is the host's, `toDoubt`, on every entry)
    if (firstTime && !doubt && !piece.scan_pages && version.provenance.written && !history.done.length) start();
  }
  /** To the doubt or bar a link names (`doubt`: a doubt's number, or "b12.0"),
   *  once the entry under way has shown its page.  Every time one is asked
   *  for, not only on the first entry (review, Task 12 fix round 1). */
  export function toDoubt(which: string): Promise<unknown> {
    return tick().then(() => entered).then(() => {
      const named = /^\d+$/.test(which) ? doubted.doubts.find((d) => d.index === Number(which)) : undefined;
      if (named) return queue(() => pickDoubt(named));
      // (a bar's number from before the edits here means another bar after them)
      if (!/^b\d+\.\d+$/.test(which) || history.done.length) return;
      const [measure, p] = which.slice(1).split(".").map(Number);
      return queue(() => jump(Math.min(p, Math.max(0, (preview as Preview | null)?.parts.length ?? 1) - 1), measure));
    });
  }

  // Another print (the screen turned round, a setting): the session draws in
  // the drawing's, and the page shown is drawn again in it.
  $effect(() => {
    void drawing.printed;
    untrack(() => {
      session.view = drawing.view;
      if (active && session.preview && JSON.stringify(session.view) !== session.drawnAs) queue(() => showPage(session.preview!.page));
    });
  });

  /** Before Play: a question closed, the queue left to run, and the bar the
   *  selection is in (drawn, from 0) and its part, for Play to show. */
  export function leave(): { measure: number | null; part: string | null } {
    question = null; extending = false; gathering = false;
    listen?.stop();
    return { measure: barAt?.measure ?? bars[0]?.measure ?? null, part: preview?.parts[barAt?.p ?? 0] ?? null };
  }
  /** To a bar of an instrument, selected (or the writing place there). */
  export function jumpTo(p: number, measure: number): Promise<unknown> { return queue(() => jump(p, measure)); }
  /** The selection, the writing place and the page's overlays, for the desk's page. */
  export function editing(): SheetEditProps { return editProps; }

  // ------------------------------------------------------------- the session

  // The press queue, the snapshots that let undo and redo show a state seen
  // before with no trip, the bars told before the page is drawn and the page
  // drawn behind them are the session's (`lib/piece/editsession.svelte.ts`).
  //   A press that names notes by their number waits for the desk to have
  // told the bars worked out here (`session.ahead`); one that names a place
  // in time does not (`byPlace`), so that notes typed fast are each drawn in
  // their own press's frame.
  const queue = (work: () => unknown, byPlace = false): Promise<unknown> =>
    session.queue(!byPlace || choosing ? async () => { while (choosing) await choosing; if (!byPlace && session.unsettled) await session.settled(); return work(); } : work);
  /** A note tapped whose selection waits for the tap's frame (`choose1`). */
  let choosing: Promise<void> | null = null;
  const refresh = async (where: Where | null, changed = false): Promise<Preview | null> => session.refresh(where, changed);
  const quickly = async (after?: Promise<unknown>): Promise<Preview | null | false> => session.quickly(after);
  /** What a page is drawn from now: a version, and the edits on it. */
  const target = () => session.target();
  /** The drawing is of the history as it is now: its pages can be shown as they are. */
  const drawnNow = () => { const t = target(); return drawing.state === stateKey(t.version, t.ops); };

  /** A page shown: the drawing's where it is drawn for the history as it is
   *  (ready pages need no trip), else asked for. */
  async function showPage(p: number): Promise<Preview | null> {
    if (drawnNow()) {
      const got = await drawing.want(p).catch(() => null);
      if (got && session.seen(got)) return got;
    }
    return refresh({ page: p });
  }
  /** The page a bar is on, shown. */
  async function showBar(part: number, measure: number): Promise<Preview | null> {
    if (drawnNow() && drawing.starts.length) return showPage(drawing.pageOf(measure, paperWith(preview, part)));
    return refresh({ focus: { part, measure } });
  }

  /** What is in the selection's colour once a press has made these bars. */
  function chosenAfter(ahead: Ahead[], keep: boolean): string[] {
    const stays = keep && pickedIds.some((id) => { const b = ahead.find((a) => id.startsWith(`n-${a.was.id.slice(2)}-`)); return !b || !!findEvent([b.now.bar], id); });
    return stays ? pickedIds : ahead[0].now.select;
  }
  /** The parts a step of bars is for: of a stretch, each it reaches into, else the one selected. */
  function partsChosen(step: Op[]): string[] {
    const over = stretch && step.some((o) => "to_measure" in o || o.op === "delete-bars") ? rows.slice(stretch.top, stretch.bottom + 1).map((r) => r.p) : [barAt?.p ?? 0];
    return over.flatMap((p) => preview?.parts[p] ?? []);
  }
  /** Do a step, and select: what it wrote, or (`keep`) what was selected. */
  async function act(step: Op[], how: { keep?: boolean; then?: (got: Preview) => void } = {}): Promise<boolean> {
    if (!step.length) return false;
    step = inPrinted(step, preview?.printed, () => partsChosen(step), !!own);
    timed("edit: asked");
    note = ""; session.note = "";
    const no = session.refusal(step);
    if (no) { note = no; return false; }
    // Worked out here, the bar is drawn into the page and nothing else is done
    // until it is on the screen: a frame is 22 ms on the owner's tablet in
    // battery saver, and the toolbar, the history and the questions to the
    // desk were as much work as the bar (2026-12-22).
    const ahead = session.foreseen(step);
    if (ahead && sheet()?.sketch(step, ahead, chosenAfter(ahead, !!how.keep))) {
      await session.held(painted());
      sheet()?.landed();
      session.push(step);
      return taken(goOn(ahead), how);
    }
    session.push(step);
    const undone = sheet()?.foretell(step);
    // What is shown ahead is put on the screen before anything else is done:
    // the answer to a press coming back first, and worked through, held its
    // frame back to 100-150 ms with the processor slowed six times.  So the
    // answers are taken only after that frame (`shown`), but the questions
    // are put now: the workers answer while the frame is made, which they
    // sat idle through until Task 21 (posted at 60-90 ms at x6).
    const shown = painted();
    if (ahead) return taken(goOn(ahead, shown), how);
    // The page is drawn by the other worker at the same time as the bars are
    // told; where the page has to come first it is asked for again, and is
    // then drawn already (`desk.Desk.drawn` keeps it).
    if (desk.ready(target().version)) session.drawSoon(shown);
    const quick = await quickly(shown);
    timed(quick ? "edit: answered quickly" : "edit: no quick answer");
    const got = quick === false ? null : quick ?? await refresh(null, true);
    timed("edit: answer taken");
    if (!got) { undone?.(); return false; }
    return taken(got, how);
  }
  /** A press worked out here is in the history: the editor goes on with it, the
   *  page is drawn behind, and the desk's answer is checked against it.  Where
   *  the desk is not up yet (it is started once Edit is entered), it is the
   *  server's page that is waited for, behind too. */
  function goOn(ahead: Ahead[], shown?: Promise<unknown>): Preview {
    const ready = desk.ready(target().version);
    if (ready) session.drawSoon(shown);
    const got = session.ahead(ahead);
    check(shown, ready);
    return got;
  }
  /** What is selected after a step, and its bar in sight. */
  async function taken(got: Preview, how: { keep?: boolean; then?: (got: Preview) => void }): Promise<true> {
    if (how.then) how.then(got);
    else if (!how.keep) {
      range = null; sign = null;
      ids = got.select; anchor = ids[0] ?? null;
    } else sign = null;
    if (!range && ids.length) ids = stillSelected(ids, got.select, all);
    await settle();
    return true;
  }
  /** What was worked out here held against the desk's own answer, behind. */
  function check(shown?: Promise<unknown>, drawing = true) { void session.told(shown, drawing).then((made) => { if (!made) void session.queue(putBack); }); }
  /** A press drawn ahead that cannot be made after all: the page as the history has it. */
  async function putBack() {
    sheet()?.takeBack();
    await refresh({ page: preview?.page ?? 1 }, true);
    mend();
  }
  async function settle() { await tick(); if (barAt) sheet()?.show(barAt.measure); }

  async function stepBack() {
    if (!history.done.length) return;
    note = "";
    const at = barAt;
    timed("undo: asked");
    // (on the screen first, as a press is: `act`)
    const off = !!sheet()?.takeBack(history.done[history.done.length - 1]), back = off ? null : session.snapBeside(-1);
    if (off || (back && sheet()?.turnTo(back))) { await session.held(painted()); sheet()?.landed(); }
    await session.stepBack(at ? { focus: { part: at.p, measure: at.measure } } : null, off);
    if (off) check();
    mend();
  }
  async function stepAgain() {
    if (!history.undone.length) return;
    note = "";
    const on = session.snapBeside(1), step = history.undone[history.undone.length - 1], ahead = on ? null : session.foreseen(step);
    if (ahead && sheet()?.sketch(step, ahead, ahead[0].now.select)) {
      await session.held(painted());
      sheet()?.landed();
      session.again();
      await taken(goOn(ahead), {});
      return;
    }
    if (on && sheet()?.turnTo(on)) { await session.held(painted()); sheet()?.landed(); }
    const got = await session.stepAgain();
    if (got?.select.length) { range = null; sign = null; ids = got.select; }
    mend();
  }
  /** Nothing selected that is not there any more. */
  function mend() {
    const most = (preview?.measures ?? 1) - 1;
    sign = null;
    ids = ids.filter((id) => findEvent(all, id));
    if (range && range.last > most) range = null;
    if (cursor && cursor.measure > most) cursor = { ...cursor, measure: most, at: ZERO };
  }

  async function turnTo(p: number) {
    if (!preview || p < 1 || p > preview.pages || p === preview.page) return;
    await showPage(p);
  }

  /** The bars of a selection that have not been seen since the last edit. */
  async function ensure(of: Range | null) {
    if (!of) return;
    for (let m = of.measure; m <= of.last; m++) {
      if (all.some((b) => b.measure === m)) continue;
      const { version: from, ops: edits } = target();
      const got = await desk.post<Preview>(from, "preview", { ops: edits, view: session.view, focus: { part: bars[0]?.p ?? 0, measure: m } });
      session.known = new Map([...session.known, ...got.bars.map((b) => [b.id, b] as const)]);
    }
  }

  // ------------------------------------------------------------- listening

  let listen: ReturnType<typeof Listen> | undefined = $state();
  let heard = $state<number | null>(null);       // the bar that sounds now

  /** The page goes along with the music. */
  function playing(measure: number | null) {
    heard = heardPaper === paperOn ? measure : null;
    if (heard === null || measure === null || !preview) return;       // (another printed part's page is looked at meanwhile)
    if (bars.some((b) => b.measure === measure)) { tick().then(() => sheet()?.show(measure)); return; }
    const of = history;
    void showBar(bars[0]?.p ?? 0, measure).then(async () => {
      if (heard === null || history !== of) return;
      await tick();
      if (heard !== null) sheet()?.show(heard);
    });
  }
  // Another bar taken while it plays: on from there.
  // (by the bar's number, not the bar: a page turned to while it plays makes
  // the selection anew, and seeking on that sent it back to the bar it was
  // on, over and over at the foot of a page — Task 12, score-walk)
  const takenBar = $derived(barAt?.measure);
  $effect(() => { const to = takenBar, paper = paperOn; if (to !== undefined) untrack(() => {
    if (!listening || heardPaper === paper) listen?.seek(to);
    else { listen?.stop(); void listen?.toggle(); }         // a bar of another printed part: that one plays
  }); });
  // What sounds is the file as it was when it began: an edit ends it.
  $effect(() => { void history; void version?.id; untrack(() => listen?.stop()); });

  // ------------------------------------------------------------- selecting

  function clear() { ids = []; range = null; sign = null; anchor = null; extending = false; }
  /** A note more among the picked ones, or one less. */
  function toggle(id: string) { const now = pickedIds; pick(now.includes(id) ? now.filter((one) => one !== id) : [...now, id], id); }
  function pick(list: string[], from: string | null = list[0] ?? null) {
    ids = list; anchor = from; range = null; sign = null;
    const one = list.length === 1 ? findEvent(all, list[0]) : null;
    if (one) {
      if (one.ev.type) palette = { ...palette, type: one.ev.type, dots: one.ev.dots, layer: one.ev.layer };
      cursor = { row: rowOf(rows, one.bar.p, one.ev.staff), measure: one.bar.measure, at: parse(one.ev.onset) };
    }
  }
  function pickRange(to: Range) {
    range = settledRange(to, all, rows); ids = []; sign = null;
    cursor = { row: range.top, measure: range.measure, at: range.at };
  }

  /** One note chosen by a tap: in the selection's colour in the tap's own
   *  frame, and the tools for it in the next.  A key pressed at once after it
   *  is for this note (`queue`). */
  function choose1(id: string) {
    if (!sheet()?.mark([id])) { pick([id]); return; }
    const mine = choosing = painted().then(() => { if (choosing === mine) choosing = null; if (findEvent(all, id)) pick([id]); });
  }

  function tapped(tap: Tap) {
    const { where } = tap;
    if (tap.ctrl || gathering) {
      const ev = tap.note ? findEvent(all, tap.note)?.ev : undefined;
      if (ev && !ev.whole_bar) queue(async () => { await ensure(range); toggle(ev.id); });
      return;
    }
    if (write && where && !tap.onHead && !tap.shift && !extending) { place(tap); return; }
    const barHere = () => barsRange(where!.box.row, where!.box.row, where!.box.measure, where!.box.upTo - 1);
    if ((tap.shift || extending) && stretch) {
      const one = tap.note ? spanOf(all, rows, [tap.note]) : where ? barHere() : null;
      if (one) pickRange(joined(stretch, one));
      extending = false;
      return;
    }
    if (tap.sign && !tap.note) { ids = []; range = null; sign = tap.sign; listFor = null; return; }
    if (tap.note) {
      const ev = findEvent(all, tap.note)?.ev;
      if (ev?.whole_bar && where) pickRange(barHere());
      else choose1(tap.note);
      return;
    }
    if (where) pickRange(barHere());
    else clear();
  }

  function goBar(by: 1 | -1, extend = false) {
    if (!preview) return;
    const most = preview.measures - 1, row = stretch?.top ?? cursor?.row ?? 0;
    if (extend && stretch) {
      const to = Math.min(Math.max((by > 0 ? stretch.last : stretch.measure) + by, 0), most);
      return pickRange(joined(stretch, barsRange(row, row, to, to)));
    }
    const from = by > 0 ? stretch?.last ?? cursor?.measure : stretch?.measure ?? cursor?.measure;
    return jump(rows[row]?.p ?? 0, from === undefined ? bars[0]?.measure ?? 0 : Math.min(Math.max(from + by, 0), most), row);
  }
  async function jump(p: number, measure: number, row?: number) {
    if (!bars.some((b) => b.measure === measure && (!own || b.p === p))) await showBar(p, measure);
    const top = row ?? rowOf(rows, p, 1);
    if (write) { clear(); cursor = { row: top, measure, at: ZERO }; } else pickRange(barsRange(top, top, measure, measure));
    await settle();
  }

  async function pickDoubt(d: Doubt) {
    if (!preview) return;
    const at = draftIndex(storedIn(preview, doubted.id, paperWith(preview, d.part)), barOf(d));
    if (d.measure === null) note = "This doubt is about the whole page or piece, not one bar.";
    if (at === null) {
      note = d.measure === null ? note : "The bar this doubt was about has been taken out in these edits.";
      return;
    }
    if (d.measure !== null) note = "";
    await jump(Math.max(0, preview.parts.indexOf(d.part ?? "")), at);
  }

  // --------------------------------------------------------------- writing

  const chosen = $derived(valueOf(palette.type, palette.dots));
  const beside = (b: Pick<Bar, "part" | "measure">) => ({ part: b.part, measure: b.measure });

  /** Start writing where the selection is, or at the first bar shown. */
  function start() {
    write = true;
    if (stretch) cursor = { row: stretch.top, measure: stretch.measure, at: stretch.at };
    else cursor ??= { row: 0, measure: bars[0]?.measure ?? 0, at: ZERO };
    if (range) clear();
  }

  /** Write the chosen note or rest over what is at a place, and go on. */
  type Pitched = { step: string; octave: number; alter?: number; head?: string } | null;
  function putOps(b: Bar, staff: number, at: Frac, pitch: Pitched): Op[] {
    const { type, dots, layer, cue } = palette;
    // On a drum staff a cymbal's place gets a cross where no head is chosen.
    const head = pitch ? pitch.head ?? headAt(b, staff, positionOf(pitch.step, pitch.octave), palette.head) : "normal";
    const what = pitch ? { step: pitch.step, octave: pitch.octave, ...(pitch.alter === undefined ? {} : { alter: pitch.alter }), ...(head === "normal" ? {} : { head }) } : { rest: true };
    return [{ op: "write", ...beside(b), staff, layer, onset: str(at), type, dots, ...what, ...(cue ? { cue } : {}) }];
  }
  function put(b: Bar, staff: number, at: Frac, pitch: Pitched) {
    const { type, dots } = palette;
    return act(putOps(b, staff, at, pitch), {
      then: (got) => {
        const made = got.select[0] ? findEvent(got.bars, got.select[0]) : null;
        range = null; sign = null; ids = got.select; anchor = ids[0] ?? null;
        const ratio = made?.ev.tuplet, long = valueOf(type, dots);
        const place = made?.bar ?? b;
        const next = after(place, made ? parse(made.ev.onset) : at, ratio ? frac(long[0] * ratio[1], long[1] * ratio[0]) : long, got.measures);
        cursor = { row: rowOf(rows, b.p, staff), ...next };
      },
    });
  }

  /** The drums of a drum kit, top to bottom, where the piece has a drum
   *  staff: each one chooses what a tap on a drum staff writes. */
  const drums = $derived.by(() => {
    const kit = rows.some((row) => { const b = all.find((x) => x.p === row.p); return !!b && staffKind(b, row.staff) === "drums"; });
    return kit ? [...KIT].reverse() : null;
  });
  /** The place a tap on a drum staff writes at: the drum chosen, or the one tapped. */
  const drumPlace = (b: Bar, staff: number, position: number) =>
    palette.drum !== null && !palette.rest && staffKind(b, staff) === "drums" ? (b.tops[String(staff)] ?? 38) - 8 + palette.drum : position;

  /** What a tap at a point would write, shown before it is made: the note
   *  where it goes, the name of its place and where in the bar it falls. */
  function aim(x: number, y: number, at: Drawn): Aimed | null {
    if (!write) return null;
    const where = staffAt(at, bars, rows, x, y);
    if (!where) return null;
    const { bar: b, staff, box } = where, position = drumPlace(b, staff, where.position);
    if (restAt(b.measure, b.p)?.joined) return { x, y: box.ys[0], filled: true, rest: false, head: "none", space: at.space, label: "Write inside the rest" };
    const when = full ? writeAt(at, bars, b, box, staff, palette.layer, x, chosen) : null;
    const pitch = pitchOf(position), head = headAt(b, staff, position, palette.head);
    const name = palette.rest ? "Rest" : placeName(b, staff, position, head, preview?.names[b.p] ?? "");
    const high = palette.rest ? box.ys[Math.floor(box.ys.length / 2)] : box.ys[0] + ((b.tops[String(staff)] ?? 38) - positionOf(pitch.step, pitch.octave)) * (at.space / 2);
    return {
      x: when ? xOf(at, bars, box, when) : x, y: high,
      filled: !["half", "whole", "breve"].includes(palette.type), rest: palette.rest, head, space: at.space, stem: palette.rest ? 0 : stemOf(high, box.ys, palette.type),
      label: when ? `${name} · ${beatName(b, when)}` : name,
    };
  }
  /** A selected note pulled `by` steps: on a drum staff to the drum nearest
   *  that place, elsewhere a step at a time. */
  function pitched(id: string, by: number): { steps: number; label: string } | null {
    const found = findEvent(all, id);
    if (!found || found.ev.position === null) return null;
    const { bar: b, ev } = found, from = ev.position!;
    if (staffKind(b, ev.staff) === "drums") {
      const here = overBottom(b, ev.staff, from), want = here + by;
      const near = KIT.reduce((best, k) => (Math.abs(k.at - want) < Math.abs(best.at - want) ? k : best));
      const steps = near.at - here, head = ev.head === (KIT.find((k) => k.at === here)?.head ?? "normal") ? near.head : ev.head;
      return { steps, label: drumAt(near.at, head) };
    }
    return { steps: by, label: placeName(b, ev.staff, from + by, ev.head, preview?.names[b.p] ?? "") };
  }
  /** The edits that move notes `by` places, drum by drum on a drum staff,
   *  where a note with its place's own head takes the head of the next. */
  function moveOps(list: Ev[], by: number): Op[] {
    const drum = (ev: Ev) => Math.abs(by) === 1 && ev.position !== null && staffKind(findEvent(all, ev.id)!.bar, ev.staff) === "drums";
    const plain = list.filter((ev) => !drum(ev)).map((ev) => ev.id);
    return [...(plain.length ? noteOps(all, plain, "move", { steps: by }) : []), ...list.filter(drum).flatMap((ev) => {
      const b = findEvent(all, ev.id)!.bar;
      const here = overBottom(b, ev.staff, ev.position!), to = nextDrum(here, by as 1 | -1);
      if (to === null) return [];
      const was = KIT.find((k) => k.at === here)?.head ?? "normal", now = KIT.find((k) => k.at === to)!.head;
      return [{ op: "move", ...beside(b), notes: [ev.i], steps: to - here },
        ...(ev.head === was && now !== was ? [{ op: "head", ...beside(b), notes: [ev.i], head: now }] : [])];
    })];
  }
  /** The selected notes of a drum staff made one drum, with its head where
   *  they had their own drum's. */
  function drumsTo(at: number) {
    const steps = picked.filter((e) => !e.rest && e.position !== null).flatMap((ev) => {
      const b = findEvent(all, ev.id)!.bar;
      if (staffKind(b, ev.staff) !== "drums") return [];
      const here = overBottom(b, ev.staff, ev.position!), was = KIT.find((k) => k.at === here)?.head ?? "normal", now = KIT.find((k) => k.at === at)!.head;
      return [...(here !== at ? [{ op: "move", ...beside(b), notes: [ev.i], steps: at - here }] : []),
        ...(ev.head === was && now !== ev.head ? [{ op: "head", ...beside(b), notes: [ev.i], head: now }] : [])];
    });
    return steps.length ? act(steps, { keep: true }) : undefined;
  }
  function onpitch(id: string, steps: number) {
    const found = findEvent(all, id);
    if (!found) return;
    const { bar: b, ev } = found;
    const was = staffKind(b, ev.staff) === "drums" && ev.position !== null ? KIT.find((k) => k.at === overBottom(b, ev.staff, ev.position!)) : undefined;
    const to = was ? KIT.find((k) => k.at === was.at + steps) : undefined;
    queue(() => act([{ op: "move", ...beside(b), notes: [ev.i], steps },
      ...(was && to && ev.head === was.head && to.head !== was.head ? [{ op: "head", ...beside(b), notes: [ev.i], head: to.head }] : [])], { keep: true }));
  }

  function place(tap: Tap) {
    const { bar: b, staff, box } = tap.where!, position = drumPlace(b, staff, tap.where!.position), pitch = pitchOf(position);
    const rest = restAt(b.measure, b.p);
    if (rest?.joined) { askOpen(rest, rest.first + Math.min(rest.count - 1, Math.max(0, Math.floor(((tap.x - box.left) / (box.right - box.left)) * rest.count))), box.row); return; }
    if (!full) return placeBetween(tap);
    const at = writeAt(tap.drawn, bars, b, box, staff, palette.layer, tap.x, chosen);
    const there = b.events.filter((e) => e.staff === staff && e.layer === palette.layer && !e.grace && !e.rest && cmp(parse(e.onset), at) === 0);
    queue(() => {
      if (!there.length || palette.rest) return put(b, staff, at, palette.rest ? null : pitch);
      const same = there.find((e) => e.position === position);
      return same ? pick([same.id]) : act([{ op: "insert", ...beside(b), after: chordEnd(b, there[0].i), chord: true, ...pitch }]);
    }, !there.length || palette.rest);
  }

  /** The other way to write, for a bar that was misread: the note goes in
   *  after the one it is put behind, and the bar is as long as that makes it. */
  function placeBetween(tap: Tap) {
    const { ops, same } = betweenOps(tap);
    if (ops || same) queue(() => (ops ? act(ops) : pick([same!])));
  }
  /** What a tap writes between the notes, or the note there already that it chooses. */
  function betweenOps(tap: Tap): { ops?: Op[]; same?: string } {
    const { bar: b, staff } = tap.where!, position = drumPlace(b, staff, tap.where!.position), pitch = pitchOf(position);
    const voiceOf = picked.find((e) => findEvent([b], e.id))?.voice ?? b.events.find((e) => e.staff === staff)?.voice ?? "1";
    const heads = b.events.filter((e) => e.staff === staff && e.voice === voiceOf && !e.chord && !e.grace)
      .map((e) => { const r = tap.drawn.heads.get(e.id); return r ? { i: e.i, x: r.x + r.w / 2, w: r.w } : null; }).filter((h) => !!h);
    const spot = placeAt(tap.x, heads, Math.max(9, (heads[0]?.w ?? 12) * 0.75));
    const { type, dots, rest } = palette;
    if ("on" in spot) {
      const ev = b.events[spot.on];
      if (ev.whole_bar) return { ops: [{ op: "insert", ...beside(b), after: ev.i, type, dots, rest, ...pitch }] };
      if (ev.rest) return rest ? {} : { ops: [{ op: "note", ...beside(b), notes: [ev.i], ...pitch }] };
      if (rest) return {};
      const same = b.events.slice(ev.i, chordEnd(b, ev.i) + 1).find((e) => e.position === position);
      return same ? { same: same.id } : { ops: [{ op: "insert", ...beside(b), after: ev.i, chord: true, ...pitch }] };
    }
    return { ops: [{ op: "insert", ...beside(b), after: spot.after < 0 ? -1 : chordEnd(b, spot.after), type, dots, rest, voice: voiceOf, ...pitch }] };
  }

  /** The pitch a letter means here: the nearest to the note selected. */
  function pitchFor(step: string) {
    const last = picked[picked.length - 1], of = last ? findEvent(all, last.id)!.bar : bar;
    return nearest(step, last?.position ?? (of ? (of.tops[String(rows[cursor?.row ?? 0]?.staff ?? 1)] ?? 38) - 4 : 34));
  }
  function letter(step: string, chord: boolean): unknown {
    const last = picked[picked.length - 1], of = last ? findEvent(all, last.id)!.bar : bar;
    const pitch = pitchFor(step);
    if (chord && last && !last.rest) return act([{ op: "insert", ...beside(of!), after: last.i, chord: true, ...pitch }]);
    if (write && full) return atCursor((b, staff, at) => put(b, staff, at, pitch));
    if (write && of) {
      return act([{ op: "insert", ...beside(of), after: last ? chordEnd(of, last.i) : of.events.length - 1, type: palette.type, dots: palette.dots, ...pitch }]);
    }
    return pickedIds.length ? on("pitch", pitch) : undefined;
  }
  async function atCursor(work: (b: Bar, staff: number, at: Frac) => unknown) {
    if (!cursor) start();
    const { row, measure, at } = cursor!, find = () => all.find((b) => b.p === rows[row]?.p && b.measure === measure);
    if (!find()) await showBar(rows[row]?.p ?? 0, measure);
    const b = find();
    if (b) await work(b, rows[row].staff, at);
  }

  // ------------------------------------------------------------- a keyboard

  // Step entry from a MIDI keyboard: with a length chosen, a key writes its
  // note at the writing place and goes on, as a typed letter does (`put`, one
  // press one step to undo); keys held together are a chord (MuseScore's
  // rule: a key pressed while another is held joins its chord).  What a key
  // writes is `entry.keyWrites`: spelled in the bar's key, a transposing
  // instrument's written note, a drum at its kit place.  The pedal writes a
  // rest, a knob given "Note length" chooses the length.  While a take is
  // recorded (`Record`) the keys are its.  The last minutes of playing are
  // kept for "Keep what I played".
  const entry = loadEntry();
  const kept = new Kept();
  const held = new Set<number>();
  let recordOpen = $state(false);
  let recording = $state(false);
  let midiTick = $state(0);
  const keyboard = $derived((void midiTick, midi.status === "ready" && midi.ports.some((p) => p.kind === "input" && p.connected)));
  $effect(() => {
    if (!active) return;
    const a = midi.hear(heardKey), b = midi.watch(() => (midiTick += 1));
    return () => { a(); b(); held.clear(); };
  });
  // the keyboard asked for before (in Instruments or here): asked again without a press
  $effect(() => { if (active && midi.status === "idle" && loadRecordAsked()) void midi.startAgain(); });
  function loadRecordAsked() { try { return JSON.parse(localStorage.getItem("sheeets.instruments") ?? "{}").midi === true || localStorage.getItem("sheeets.record") !== null; } catch { return false; } }

  function heardKey(m: Message) {
    kept.heard(m);
    if (m.kind === "off") { held.delete(m.a); live?.release(m.a, m.time); return; }
    if (m.kind === "cc") { control(m); return; }
    if (m.kind !== "on" || recording || question || !preview) return;
    const chord = held.size > 0;
    held.add(m.a);
    sound(m.a, m.b, m.time);
    queue(() => fromKey(m.a, chord), full && !chord);
  }

  function control(m: Message) {
    if (recording) return;
    const name = midi.nameOf(m.port), profile = detect(name, midi.identities.get(m.port) ?? null), role = roleOf(m, profile, loadLearnt(name));
    if (hid?.m32KnobTwice(profile, m)) return;   // the M32's knobs came over USB already
    if (role === "length") palette = { ...palette, type: lengthAt(m.b), dots: 0 };
    else if (role === "sustain" && m.b >= 64 && entry.pedalRest && write && full) queue(() => atCursor((b, staff, at) => put(b, staff, at, null)), true);
  }

  /** What a key writes at the writing place's staff, or why nothing. */
  function keyAt(b: Bar, staff: number, key: number): Written | { refused: string } {
    return keyWrites(b, staff, key, preview?.names[b.p] ?? "", entry, palette.head);
  }
  const asPitch = (b: Bar, staff: number, w: Written) => ({ step: w.step, octave: w.octave, ...(staffKind(b, staff) === "pitched" ? { alter: w.alter } : {}), head: w.head });

  function fromKey(key: number, chord: boolean): unknown {
    if (!write) start();
    const last = picked[picked.length - 1], of = last ? findEvent(all, last.id)?.bar : undefined;
    if (chord && last && of && !last.rest) {
      const w = keyAt(of, last.staff, key);
      if ("refused" in w) { note = w.refused; return; }
      const p = asPitch(of, last.staff, w);
      if (of.events.slice(last.i, chordEnd(of, last.i) + 1).some((e) => e.position === w.position)) return;
      return act([{ op: "insert", ...beside(of), after: chordEnd(of, last.i), chord: true, step: p.step, octave: p.octave, ...(p.alter === undefined ? {} : { alter: p.alter }) },
        ...(p.head !== "normal" ? [{ op: "head", ...beside(of), notes: [chordEnd(of, last.i) + 1], head: p.head }] : [])]);
    }
    if (!full && of) {
      const w = keyAt(of, last!.staff, key);
      if ("refused" in w) { note = w.refused; return; }
      const p = asPitch(of, last!.staff, w);
      return act([{ op: "insert", ...beside(of), after: chordEnd(of, last!.i), type: palette.type, dots: palette.dots, step: p.step, octave: p.octave, ...(p.alter === undefined ? {} : { alter: p.alter }) }]);
    }
    return atCursor((b, staff, at) => {
      const w = keyAt(b, staff, key);
      if ("refused" in w) { note = w.refused; return; }
      return put(b, staff, at, asPitch(b, staff, w));
    });
  }

  // Hearing the key: the part's own sound, once the piece's sounds are known
  // (asked for when recording opens, never on a write's way).
  let heardAs: string[] | null = null, heardFrom = 0;       // (of several printed parts the one on the screen: its first part's place)
  // the live voices, loaded with the piece's sounds (not part of the app's start)
  let live: Live | null = null;
  function sound(key: number, velocity: number, stamp: number) {
    const b = all.find((x) => x.p === rows[cursor?.row ?? 0]?.p), staff = rows[cursor?.row ?? 0]?.staff ?? 1;
    if (!heardAs || !b || !live?.awake) return;
    const drums = staffKind(b, staff) !== "pitched", what = drums ? (GM_DRUMS as Record<string, string>)[String(key)] : heardAs[b.p - heardFrom];
    // keys read as written: heard where the instrument sounds, as what they write (`keyWrites`)
    const shift = drums || entry.keys !== "written" ? 0 : writtenShift(preview?.names[b.p] ?? "", b.clefs[String(staff)]);
    if (what) live.press(key, what, drums ? null : key + shift, velocity, stamp);
  }
  async function readySound() {
    if (heardAs && (!own || own.parts.includes(preview!.parts[heardFrom]))) return;
    try {
      const s = await soundNow();
      heardAs = s.parts.map((x) => x.sound); heardFrom = s.at ?? 0;
      const l = live ??= (await import("../../lib/instrument")).live;
      l.wake();
      await l.load([...new Set([...heardAs, ...Object.values(GM_DRUMS as Record<string, string>)])].filter(Boolean));
    } catch { /* heard as nothing: writing goes on */ }
  }
  async function soundNow(): Promise<Sound> { await session.idle(); const { version: from, ops: edits } = target(); return desk.post<Sound>(from, "sound", { ops: edits, ...(own ? { paper: paperOn } : {}) }); }

  $effect(() => { void paperOn; if (recordOpen && own) untrack(() => void readySound()); });

  /** Where a take starts: the bar of the writing place or the selection, from its start. */
  function takePlace(): Place | null {
    const row = rows[stretch?.top ?? cursor?.row ?? 0], measure = stretch?.measure ?? cursor?.measure ?? bars[0]?.measure;
    const b = row && measure !== undefined ? all.find((x) => x.p === row.p && x.measure === measure) : undefined;
    if (!b || !row) return null;
    const metre = (m: number) => {
      const known = all.filter((x) => x.p === row.p && x.measure <= m).sort((x, y) => y.measure - x.measure)[0] ?? b;
      return { quarters: num(parse(known.expected || known.length)) || 4, beat: beatOf(known.time) };
    };
    const drums = staffKind(b, row.staff) === "drums", bottom = (b.tops[String(row.staff)] ?? 38) - 8;
    const write = (key: number): Pitch | null => {
      const w = keyAt(b, row.staff, key);
      return "refused" in w ? null : [w.step, w.octave, staffKind(b, row.staff) === "pitched" ? w.alter : null, w.head === "normal" ? null : w.head];
    };
    const lower = (key: number) => { const w = keyAt(b, row.staff, key); return drums && !("refused" in w) && w.position - bottom <= 1; };
    return { part: b.part, p: b.p, staff: row.staff, measure, name: preview?.names[b.p] ?? "", drums: staffKind(b, row.staff) !== "pitched", metre, write, lower };
  }
  async function took(op: Op, said: string): Promise<boolean> {
    let done = false;
    await queue(async () => { done = await act([op]); });
    if (done) note = said;
    return done;
  }

  // ------------------------------------------ a keyboard's own buttons (M32)

  // The M32's transport, Undo, Quantize, Metro, Loop and 4-D encoder over USB
  // (`lib/hid`): loaded only where it was connected on this device before or
  // the desktop app may open it by itself, so Edit opens as fast without one.  Its lights say
  // what is on, its screen where the editor is and what was pressed.
  let strip: ReturnType<typeof RecordStrip> | undefined = $state();
  let listening = $state(false);
  let hid = $state.raw<typeof import("../../lib/hid/live.svelte") | null>(null);
  let pressed2 = $state("");
  let pressedTimer: ReturnType<typeof setTimeout> | undefined;
  $effect(() => {
    if (!active) return;
    let wanted = false;
    // the desktop app opens it by itself unless Disconnect was pressed; a browser once it was allowed
    try { const on = localStorage.getItem("sheeets.m32.on"); wanted = on === "1" || (on !== "0" && shell && !/Android/.test(navigator.userAgent)); } catch { /* private window */ }
    if (!wanted) return;
    let off = () => {}, gone = false;
    import("../../lib/hid/live.svelte").then((h) => { if (gone) return; hid = h; off = h.onAction(fromButton); });
    return () => {
      gone = true; off();
      hid?.m32State({ playing: false, recording: false, canUndo: undefined, canRedo: undefined, metronome: false });
    };
  });
  function said2(text: string) { pressed2 = text; clearTimeout(pressedTimer); pressedTimer = setTimeout(() => (pressed2 = ""), 2500); }
  /** The Record strip open, for a button that works on it. */
  async function withStrip(): Promise<NonNullable<typeof strip> | undefined> {
    if (!recordOpen) { recordOpen = true; void readySound(); await tick(); }
    return strip;
  }
  // The M32's knobs over USB (while its screen is drawn they do not come as
  // MIDI): the one whose role is Note length steps through the lengths, from
  // a level 0-127 kept here as a MIDI knob's would be.
  let lengthLevel: number | null = null;
  function fromKnob(a: HidAction) {
    const h = hid;
    if (!h || a.touch || recording) return;
    const port = midi.ports.find((p) => p.kind === "input" && detect(p.name, midi.identities.get(p.id) ?? null).id === "ni-kk-m32");
    if (h.m32Knob(a.knob!, 0, port?.name ?? h.M32_MIDI).role !== "length") return;
    const at = KNOB_LENGTHS.indexOf(palette.type as (typeof KNOB_LENGTHS)[number]);
    if (lengthLevel === null || lengthAt(lengthLevel) !== palette.type) lengthLevel = Math.round(((Math.max(0, at) + 0.5) * 128) / KNOB_LENGTHS.length);
    lengthLevel = Math.max(0, Math.min(127, lengthLevel + (a.steps ?? 0)));
    const type = lengthAt(lengthLevel);
    if (type !== palette.type) { palette = { ...palette, type, dots: 0 }; said2(`Length ${type}`); }
  }
  async function fromButton(a: HidAction) {
    if (a.knob) { fromKnob(a); return; }
    if (!a.down || !a.role || !preview || question) return;
    switch (a.role) {
      case "play": run({ do: "play" }); return;
      case "stop": if (!strip?.halt()) listen?.stop(); return;
      case "record": (await withStrip())?.toggle(); return;
      case "undo": run({ do: "undo" }); said2("Undo"); return;
      case "redo": run({ do: "redo" }); said2("Redo"); return;
      case "quantize": { const g = (await withStrip())?.nextGrid(); if (g) said2(`Shortest ${g}`); return; }
      case "metronome": { const s = await withStrip(); if (s) said2(s.nextMode() ? "To a click" : "Following me"); return; }
      case "loop": (await withStrip())?.keepPlayed(); return;
      case "navTurn": for (let k = 0; k < Math.min(8, Math.abs(a.steps ?? 0)); k++) run({ do: "select", by: a.steps! > 0 ? 1 : -1, extend: false }); return;
      case "navLeft": run({ do: "select", by: -1, extend: false }); return;
      case "navRight": run({ do: "select", by: 1, extend: false }); return;
      case "navUp": run({ do: "bar", by: -1, extend: false }); return;
      case "navDown": run({ do: "bar", by: 1, extend: false }); return;
      case "navPush": run({ do: "write" }); said2(write ? "Select" : "Write"); return;
      case "instrumentPrevious": run({ do: "page", by: -1 }); return;
      case "instrumentNext": run({ do: "page", by: 1 }); return;
      case "panic": live?.panic(); return;
    }
  }
  $effect(() => {
    const h = hid;
    if (!h || !active) return;
    h.m32State({ playing: listening, recording, canUndo: history.done.length > 0, canRedo: history.undone.length > 0, metronome: recordOpen && !!strip?.toClick() });
  });
  $effect(() => {
    const h = hid;
    if (!h || !active) return;
    const at = barAt?.measure;
    h.m32Show({ title: recording ? "Recording" : write ? "Write" : "Edit", icon: recording ? "record" : listening ? "play" : "keys",
      line: pressed2 || (at !== undefined ? `Bar ${barName(at)}` : piece.title) });
  });

  // ------------------------------------------------- inside a multi-bar rest

  /** A rest of several bars: in the file as one (`joined`), or empty bars. */
  type Rest = { first: number; count: number; joined: boolean };
  function restAt(measure: number, p: number): Rest | null {
    const b = all.find((x) => x.p === p && x.multi_rest > 1 && x.measure <= measure && measure < x.measure + x.multi_rest);
    return b ? { first: b.measure, count: b.multi_rest, joined: true } : null;
  }
  /** What is selected, where that is a rest of several bars and nothing else. */
  const resting = $derived.by<Rest | null>(() => {
    if (!range || !wholeBars(range) || range.last < range.measure) return null;
    const one = restAt(range.measure, rows[range.top]?.p ?? 0);
    if (one) return range.last < one.first + one.count ? one : null;
    if (range.last === range.measure) return null;
    const inside = all.filter((b) => b.measure >= range!.measure && b.measure <= range!.last);
    return inside.length && inside.every((b) => b.events.every((e) => e.rest)) ? { first: range.measure, count: range.last - range.measure + 1, joined: false } : null;
  });
  /** Which bar of a rest to write in: it is opened there (the `multi-rest`
   *  `open` operation, never a change of the view), and what is before and
   *  after it stays a rest. */
  function askOpen(rest: Rest, at = rest.first + Math.floor(rest.count / 2), row = stretch?.top ?? cursor?.row ?? 0) {
    const last = rest.first + rest.count - 1;
    question = { title: "Write inside the rest", done: "Open it there",
      fields: [{ name: "bar", label: `Bar, ${barName(rest.first)} to ${barName(last)}`, value: barName(at), kind: "number", short: true },
        { name: "many", label: "How many bars", value: "1", kind: "number", short: true }],
      hint: "The bars before and after stay a rest.",
      go: (v) => {
        let from = -1;
        for (let m = rest.first; m <= last; m++) if (barName(m) === v.bar.trim()) { from = m; break; }
        const many = count(v.many);
        if (from < 0 || !many) { note = `The rest is bars ${barName(rest.first)} to ${barName(last)}.`; return; }
        const there = () => { write = true; clear(); cursor = { row, measure: from, at: ZERO }; };
        answer(async () => {
          if (rest.joined) await act([{ op: "multi-rest", measure: from, open: Math.min(many, last - from + 1) }], { then: there });
          else { there(); if (!bars.some((b) => b.measure === from)) await showBar(rows[row]?.p ?? 0, from); await settle(); }
        });
      } };
  }

  // ------------------------------------------------------------- the tools

  /** An edit of the selected notes: one operation for each bar. */
  async function on(op: string, fields: Record<string, unknown> = {}, sounding = false) {
    await ensure(range);
    const list = sounding ? picked.filter((e) => !e.rest).map((e) => e.id) : pickedIds;
    if (!list.length) { note = "There is no note in what is selected."; return false; }
    return act(noteOps(all, list, op, fields), { keep: true });
  }
  type Found = { bar: Bar; ev: Ev };
  /** The first and the last note selected, on the highest staff. */
  async function ends(): Promise<{ first: Found; last: Found } | null> {
    await ensure(range);
    const row = stretch?.top ?? 0;
    const list = foundOf(pickedIds).filter((f) => rowOf(rows, f.bar.p, f.ev.staff) === row && !f.ev.chord)
      .sort((a, b) => a.bar.measure - b.bar.measure || cmp(parse(a.ev.onset), parse(b.ev.onset)));
    return list.length ? { first: list[0], last: list[list.length - 1] } : null;
  }
  async function overNotes(op: string, fields: Record<string, unknown>) {
    const at = await ends();
    if (!at) { note = "Select the notes first."; return false; }
    return act([{ op, ...beside(at.first.bar), note: at.first.ev.i, to_measure: at.last.bar.measure, to_note: at.last.ev.i, ...fields }], { keep: true });
  }

  async function setLength(type: string | null, dots: number | null) {
    // A new value has no dots; a dot is put on the value there is.
    const next = { ...palette, type: type ?? palette.type, dots: dots ?? (full ? 0 : palette.dots) };
    if (!pickedIds.length || (write && full)) { palette = next; return; }
    // (after the press's frame: the toolbar drawn again before it was more work than the note)
    try { return await lengthen(type, dots); } finally { palette = next; }
  }
  async function lengthen(type: string | null, dots: number | null) {
    const fields = { ...(type ? { type } : {}), ...(dots !== null ? { dots } : full ? { dots: 0 } : {}) };
    if (!full) return on("duration", fields);
    await ensure(range);
    const list = lengthened(), held = stretch, apart = loose, places = list.map(({ bar: b, ev }) => ({ measure: b.measure, p: b.p, ev }));
    return act(lengthOps(fields), {
      then: (got) => {
        sign = null;
        if (apart) { range = null; ids = again(got, places); }
        else if (held && list.length > 1) { range = held; ids = []; } else { range = null; ids = got.select; }
      } });
  }

  /** The notes a length is given, from the last to the first, so that what one
   *  lets go of is not counted among the next one's notes. */
  const lengthened = () => foundOf(pickedIds).filter((f) => !f.ev.chord && !f.ev.grace).reverse();
  const lengthOps = (fields: Record<string, unknown>): Op[] => lengthened().map(({ bar: b, ev }) => ({ op: "length", ...beside(b), note: ev.i, ...fields }));

  /** Notes found again by where they stand, when their numbers have moved. */
  function again(got: Preview, places: { measure: number; p: number; ev: Ev }[]): string[] {
    return places.flatMap(({ measure, p, ev }) => got.bars.find((b) => b.measure === measure && b.p === p)?.events
      .filter((e) => e.onset === ev.onset && e.staff === ev.staff && e.layer === ev.layer && e.position === ev.position && !e.grace).map((e) => e.id).slice(0, 1) ?? []);
  }

  async function remove(): Promise<unknown> {
    if (sign) return takeSign();
    if (range) return act([{ op: "clear", ...rangeFields(range, rows) }], { keep: true });
    if (!ids.length) return;
    if (!full) return on("delete");
    const steps = emptied();
    if (!steps.length) { note = "It is a rest already. Whole bars are taken out with Remove bars."; return; }
    return act(steps);
  }
  function emptied(): Op[] {
    // One note of a chord goes; a note that stood alone leaves a rest.
    const found = foundOf(ids);
    const chordOf = (b: Bar, i: number) => { let a = i; while (b.events[a].chord) a -= 1; return b.events.slice(a, chordEnd(b, a) + 1).map((e) => e.id); };
    const alone = found.filter(({ bar: b, ev }) => !ev.grace && !ev.rest && chordOf(b, ev.i).every((id) => ids.includes(id))).map((f) => f.ev.id);
    const part = found.filter(({ ev }) => !ev.rest && !alone.includes(ev.id)).map((f) => f.ev.id);
    return [...noteOps(all, alone, "rest"), ...noteOps(all, part, "delete")];
  }

  // What will most likely be pressed next for what is selected, as `carryOut`
  // would ask for it: drawn beforehand (`Page.beforehand`).  One that is not
  // what is then pressed is only wasted; the press goes by its own operations.
  const REPEATS = { move: 1, letter: 1, length: 1, dot: 1, accidental: 1, tie: 1, delete: 1 };
  let lastPressed: Command | null = null;
  function stepFor(cmd: Command): Op[] | null {
    const sounding = picked.filter((e) => !e.rest), each = (op: string, fields: Record<string, unknown>, only = true) =>
      noteOps(all, only ? sounding.map((e) => e.id) : pickedIds, op, fields);
    if (cmd.do === "letter" && write && full) {
      const b = cursor && all.find((x) => x.p === rows[cursor!.row]?.p && x.measure === cursor!.measure);
      return b ? putOps(b, rows[cursor!.row].staff, cursor!.at, pitchFor(cmd.step)) : null;
    }
    if (range || !pickedIds.length || (write && full && (cmd.do === "length" || cmd.do === "dot"))) return null;
    const dots = cmd.do === "dot" ? (((shared(picked, "dots") as number | undefined) ?? 0) + 1) % 3 : 0;
    switch (cmd.do) {
      case "move": return moveOps(sounding, cmd.steps);
      case "letter": return each("pitch", pitchFor(cmd.step), false);
      case "length": { const fields = { type: cmd.type, ...(full ? { dots: 0 } : {}) }; return full ? lengthOps(fields) : each("duration", fields, false); }
      case "dot": return full ? lengthOps({ dots }) : each("duration", { dots }, false);
      case "accidental": return each("accidental", { alter: cmd.alter });
      case "tie": return each("tie", { on: !sounding.every((e) => e.tie_start) });
      case "delete": return full ? emptied() : each("delete", {}, false);
    }
    return null;
  }
  // The first press after a start took 11 ms more than the next, for code that
  // had never run: what a press goes through is gone through once, with
  // nothing to do, while nobody presses.
  let warmed = false;
  function warmUp() {
    if (warmed) return;
    warmed = true;
    keyAction(new KeyboardEvent("keydown", { key: "F24" }));
    void act([]);
    sheet()?.mark(pickedIds);
    void session.queue(() => carryOut({ do: "nothing" } as unknown as Command));
  }
  const LONGER: string[] = LENGTHS.map((l) => l.type);
  function likely(): Command[] {
    const signs = [1, -1, 0].map((alter): Command => ({ do: "accidental", alter }));
    if (write && full) return [...[..."ABCDEFG"].map((step): Command => ({ do: "letter", step, chord: false })), ...signs, { do: "move", steps: 1 }, { do: "move", steps: -1 }, { do: "tie" }, { do: "delete" }];
    const type = shared(picked, "type") as string | undefined, at = type ? LONGER.indexOf(type) : -1;
    return [{ do: "move", steps: 1 }, { do: "move", steps: -1 },
      ...[at - 1, at + 1].filter((k) => at >= 0 && LONGER[k]).map((k): Command => ({ do: "length", type: LONGER[k] })),
      { do: "dot" }, { do: "delete" }, ...signs, { do: "tie" }];
  }
  $effect(() => {
    void session.known; void preview?.svg; void cursor; void palette; void write; void full;
    const some = pickedIds.length;
    if (!active || question || some > 24 || !(some || (write && full))) return;
    return untrack(() => {
      const all = likely(), last = lastPressed, list = last && stepFor(last) ? [last, ...all.filter((c) => JSON.stringify(c) !== JSON.stringify(last))] : all;
      return sheet()?.beforehand([() => { warmUp(); return null; }, ...list.map((cmd) => () => {
        const step = stepFor(cmd);
        return step?.length && !session.refusal(step) ? session.foreseen(step) : null;
      })]);
    });
  });
  /** A finger is on something that will do this step: it is laid ready, and
   *  shown as the finger lifts (`Page.lay`). */
  function layReady(step: Op[] | null, keep: boolean) {
    if (!step?.length || question || session.refusal(step)) return;
    const list = session.foreseen(step), off = list && sheet()?.lay(list, chosenAfter(list, keep));
    if (!off) return;
    let wait: ReturnType<typeof setTimeout> | undefined;
    const done = (e: Event) => {
      removeEventListener("pointerup", done, true); removeEventListener("pointercancel", done, true);
      // (the press itself takes it; a finger that slid off the tool does not)
      clearTimeout(wait);
      if (e.type === "pointercancel") off(); else setTimeout(off, 500);
    };
    wait = setTimeout(off, 5000);
    addEventListener("pointerup", done, true);
    addEventListener("pointercancel", done, true);
  }
  function coming(cmd: Command) {
    if (!active) return;
    const sounding = picked.filter((e) => !e.rest), ids = sounding.map((e) => e.id), mine = !range && !!ids.length && !(write && full);
    // (as `carryOut` has them; what is likely next, drawn in quiet moments, is `stepFor`'s alone)
    const step = cmd.do === "rest" ? (mine ? noteOps(all, ids, "rest", {}) : null)
      : cmd.do === "head" ? (mine ? noteOps(all, ids, "head", { head: shared(sounding, "head") === cmd.head ? "normal" : cmd.head }) : null)
      : cmd.do === "fermata" ? (!range && pickedIds.length ? noteOps(all, pickedIds, "fermata", { on: !picked.every((e) => e.fermata) }) : null)
      : cmd.do === "roll" && cmd.strokes ? (ids.length && !range ? noteOps(all, ids, "tremolo", { strokes: sounding.every((e) => e.tremolo === cmd.strokes) ? 0 : cmd.strokes }) : null)
      : stepFor(cmd);
    layReady(step, !(full && (cmd.do === "delete" || cmd.do === "length" || cmd.do === "dot")));
  }
  function onwriting(tap: Tap) {
    if (!active || !write || extending || gathering || !tap.where) return;
    const { bar: b, staff, box } = tap.where, position = drumPlace(b, staff, tap.where.position), pitch = pitchOf(position);
    if (restAt(b.measure, b.p)?.joined) return;
    if (!full) { layReady(betweenOps(tap).ops ?? null, false); return; }
    const at = writeAt(tap.drawn, bars, b, box, staff, palette.layer, tap.x, chosen);
    const there = b.events.filter((e) => e.staff === staff && e.layer === palette.layer && !e.grace && !e.rest && cmp(parse(e.onset), at) === 0);
    if (!there.length || palette.rest) layReady(putOps(b, staff, at, palette.rest ? null : pitch), false);
    else if (!there.some((e) => e.position === position)) layReady([{ op: "insert", ...beside(b), after: chordEnd(b, there[0].i), chord: true, ...pitch }], false);
  }
  async function takeSign() {
    if (!sign) return;
    const held = sign, row = rowOf(rows, held.p, 1);
    const gone = held.what === "text" ? textOp(held, { index: held.said.i, remove: true }) : { op: "sign", ...beside(held), index: held.sign.i, remove: true };
    await act([gone], { then: () => { sign = null; cursor = { row, measure: held.measure, at: ZERO }; } });
  }
  function otherSide() {
    if (!sign) return;
    const held = sign, placement = (held.what === "text" ? held.said.placement : held.sign.placement) === "above" ? "below" : "above";
    const moved = held.what === "text" ? textOp(held, { index: held.said.i, placement }) : { op: "sign", ...beside(held), index: held.sign.i, placement };
    return act([moved], { then: (got) => {
      const b = got.bars.find((x) => x.p === held.p && x.measure === held.measure);
      const text = held.what === "text" ? b?.texts[held.said.i] : undefined, now = held.what === "sign" ? b?.signs[held.sign.i] : undefined;
      sign = held.what === "text" ? (text ? { ...held, said: text } : null) : now ? { ...held, sign: now } : null;
    } });
  }

  async function copy(cut = false) {
    if (!version || !stretch) return;
    const of = stretch, n = of.last - of.measure + 1, apart = loose,
      what = apart ? `${ids.length} note${ids.length === 1 ? "" : "s"}` : wholeBars(of) ? `${n} bar${n === 1 ? "" : "s"}` : "a passage";
    const { version: from, ops: edits } = target();
    const passage = await desk.post<Passage>(from, "copy", { ops: edits, range: { ...rangeFields(of, rows), ...(apart ? { only: ids } : {}) } });
    clip = { passage, from: piece.title, said: what };
    keepClip(clip);
    if (cut && apart) await remove();
    else if (cut) await act([{ op: "clear", ...rangeFields(of, rows) }], { keep: true });
    note = cut ? `Cut ${what}. It can be pasted here or in another piece.` : `Copied ${what}. It can be pasted here or in another piece.`;
  }
  async function paste(as?: "before" | "after") {
    clip = clipNow();
    const from = clip;
    const at = stretch ? { row: stretch.top, measure: as === "after" ? stretch.last : stretch.measure, at: as ? ZERO : stretch.at } : cursor;
    if (!from) { note = "Nothing has been copied yet."; return; }
    if (!at) { note = "Tap the bar it is to go in first."; return; }
    const row = rows[at.row], held = from.passage;
    const done = await act([{ op: "paste", ...row, measure: at.measure, onset: str(at.at), passage: held, ...(as ? { new: as } : {}) }], { then: (got) => {
      // Where it went is selected, so that it can be moved or taken out again.
      const firstBar = at.measure + (as === "after" ? 1 : 0), bottom = Math.min(at.row + held.staves.length - 1, rows.length - 1);
      ids = []; sign = null;
      if (as || (held.whole && at.at[0] === 0)) range = barsRange(at.row, bottom, firstBar, Math.min(firstBar + held.bars.length - 1, got.measures - 1));
      else { range = null; ids = got.select; }
    } });
    if (done) note = `Pasted ${from.said} from ${from.from}.`;
  }

  function barOp(op: string, fields: Record<string, unknown> = {}) {
    if (bar) return act([{ op, measure: bar.measure, ...fields }]);
  }
  /** A text edit; a text that was moved is followed to its bar. */
  function textAct(step: Op[], to?: number) {
    queue(async () => {
      const b = bar;
      if (await act(step, { keep: true }) && to !== undefined && b) pickRange(barsRange(rowOf(rows, b.p, 1), rowOf(rows, b.p, 1), to, to));
    });
  }

  function run(cmd: Command) {
    if (!preview) return;
    switch (cmd.do) {
      // these ask the server nothing, and need not wait for it
      case "escape": if (question) question = null; else if (extending || gathering) extending = gathering = false; else if (write) write = false; else clear(); return;
      case "write": gathering = false; if (write) write = false; else start(); return;
      case "extend": extending = !extending; gathering = false; return;
      case "gather": gathering = !gathering; extending = false; write = false; return;
      case "sign": if (!write) stepSign(cmd.by); return;
      case "voice": palette = { ...palette, layer: cmd.layer }; if (!write) start(); return;
      case "play": listen?.toggle(); return;
      case "full": full = !full; remember(`sheeets.full.${piece.id}`, full ? "1" : "0"); return;
      case "save": if (onsave) onsave(); else void autosave.flush(); return;   // Ctrl+S: what is unsent goes now
      case "drum": {
        // Notes on a drum staff selected: they become that drum.  Otherwise
        // the drum is what a tap on a drum staff writes next, and a tap is
        // where it goes (the owner, 2026-12-05: pick the length and the drum,
        // tap the place).  The drum chosen again, or "By height": the drum tapped.
        const onDrums = !write && cmd.at !== null && picked.some((e) => !e.rest && e.position !== null && staffKind(findEvent(all, e.id)!.bar, e.staff) === "drums");
        if (onDrums) break;
        palette = { ...palette, rest: false, drum: cmd.at === null || palette.drum === cmd.at ? null : cmd.at };
        if (!write && palette.drum !== null) start();
        return;
      }
      case "ask": ask(cmd.what); return;
    }
    queue(() => carryOut(cmd), cmd.do === "undo" || cmd.do === "redo" || (write && full && ((cmd.do === "letter" && !cmd.chord) || cmd.do === "length" || cmd.do === "dot")));
  }

  async function carryOut(cmd: Command): Promise<unknown> {
    if (cmd.do in REPEATS) lastPressed = cmd;
    const none = !pickedIds.length, sounding = picked.filter((e) => !e.rest);
    switch (cmd.do) {
      case "undo": return stepBack();
      case "redo": return stepAgain();
      case "page": return turnTo((preview?.page ?? 1) + cmd.by);
      case "bar": return goBar(cmd.by, cmd.extend);
      case "all": return pickRange(barsRange(0, rows.length - 1, 0, preview!.measures - 1));
      case "select": {
        if (write && full && !cmd.extend) return stepOn(cmd.by);
        const from = pickedIds[cmd.by > 0 ? pickedIds.length - 1 : 0] ?? bar?.events[0]?.id;
        if (!from) return goBar(cmd.by);
        const to = none ? from : neighbour(all, from, cmd.by);
        if (to === from && !none) return cmd.extend ? undefined : goBar(cmd.by);
        if (cmd.extend && anchor) return pick(between(all, anchor, neighbour(all, ids[0] === anchor ? ids[ids.length - 1] : ids[0], cmd.by)), anchor);
        if (sheet()?.mark([to])) await painted();
        return pick([to]);
      }
      case "move": {
        if (none) return;
        if (range) return act([{ op: "transpose", ...rangeFields(range, rows), steps: cmd.steps }], { keep: true });
        await ensure(range);
        // Up and down a drum staff go from drum to drum.
        return sounding.length ? act(moveOps(sounding, cmd.steps), { keep: true }) : undefined;
      }
      case "transpose": return stretch ? act([{ op: "transpose", ...rangeFields(stretch, rows), ...(loose ? { only: ids } : {}), ...(cmd.steps ? { steps: cmd.steps } : { semitones: cmd.semitones }) }], { keep: true }) : undefined;
      case "length": return setLength(cmd.type, null);
      case "dot": return setLength(null, ((none || (write && full) ? palette.dots : (shared(picked, "dots") as number | undefined) ?? 0) + 1) % 3);
      case "rest":
        if (none || (write && full)) { palette = { ...palette, rest: !palette.rest }; return; }
        if (!sounding.length) return;
        return range ? act([{ op: "clear", ...rangeFields(range, rows) }], { keep: true }) : on("rest", {}, true);
      case "cue":
        if (none || (write && full)) { palette = { ...palette, cue: !palette.cue }; return; }
        return sounding.length ? on("cue", { on: !sounding.every((e) => e.cue) }, true) : undefined;
      case "drum": return drumsTo(cmd.at!);
      case "delete": return remove();
      case "tie": return none ? undefined : on("tie", { on: !sounding.every((e) => e.tie_start) }, true);
      case "fermata": return none ? undefined : on("fermata", { on: !picked.every((e) => e.fermata) });
      case "roll": {
        const strokes = cmd.strokes ?? (((shared(sounding, "tremolo") as number | undefined) ?? 0) + 1) % 4;
        return none ? undefined : on("tremolo", { strokes: cmd.strokes && sounding.every((e) => e.tremolo === strokes) ? 0 : strokes }, true);
      }
      case "head": {
        const now = none || (write && full) ? palette.head : shared(sounding, "head"), head = now === cmd.head ? "normal" : cmd.head;
        if (none || (write && full)) { palette = { ...palette, head }; return; }
        try { return await on("head", { head }, true); } finally { palette = { ...palette, head }; }
      }
      case "accidental": return none ? undefined : on("accidental", { alter: cmd.alter }, true);
      case "tuplet": return tuplet(cmd.actual);
      case "beam": return none ? undefined : on("beam", { on: cmd.on });
      case "bracket": return none ? undefined : on("bracket", { on: cmd.on });
      case "letter": return letter(cmd.step, cmd.chord);
      case "grace": {
        const at = picked.find((e) => !e.grace), of = at && findEvent(all, at.id)!.bar;
        if (!at || !of) return;
        return act([{ op: "grace", ...beside(of), note: at.i, ...pitchOf(at.position ?? (of.tops[String(at.staff)] ?? 38) - 4), type: cmd.slash ? "eighth" : "16th", slash: cmd.slash }]);
      }
      case "mark": return none ? undefined : on("mark", { mark: cmd.mark, on: !sounding.every((e) => e.marks.includes(cmd.mark)) }, true);
      case "sticking": return none ? undefined : on("sticking", { text: cmd.text }, true);
      case "curve": {
        const at = await ends();
        if (!at) return;
        const { first: one, last } = at;
        if (one.ev.id !== last.ev.id) return overNotes("slur", { kind: cmd.kind });
        const has = cmd.kind === "slur" ? one.ev.slur_start || one.ev.slur_stop : one.ev.gliss;
        if (has) return act([{ op: "slur", kind: cmd.kind, ...beside(one.bar), note: one.ev.i, on: false }], { keep: true });
        // One note: to the next one.
        const from = one.bar.events[chordEnd(one.bar, one.ev.i)].id, next = neighbour(all, from, 1), to = findEvent(all, next);
        if (!to || next === from) { note = "There is no note after this one to go to."; return; }
        return act([{ op: "slur", kind: cmd.kind, ...beside(one.bar), note: one.ev.i, to_measure: to.bar.measure, to_note: to.ev.i }], { keep: true });
      }
      case "trill-line": return overNotes("trill-line", {});
      case "line": return overNotes("line", { kind: cmd.kind });
      case "dynamic": {
        const at = await ends(), b = at?.first.bar ?? bar;
        if (!b) return;
        const here = b.signs.some((s) => s.kind === "dynamic" && s.text === cmd.value && cmp(parse(s.at), at ? parse(at.first.ev.onset) : ZERO) === 0);
        return act([{ op: "dynamic", ...beside(b), ...(at ? { note: at.first.ev.i } : { staff: rows[cursor?.row ?? 0]?.staff ?? 1 }), value: here ? null : cmd.value }], { keep: true });
      }
      case "barline": {
        if (!bar) return;
        const measure = cmd.kind === "repeat-start" ? stretch?.measure ?? bar.measure : stretch?.last ?? bar.measure;
        await ensure(barsRange(0, 0, measure, measure));
        const lines = all.find((b) => b.measure === measure)?.barlines;
        return act([{ op: "barline", measure, kind: cmd.kind, ...(cmd.kind === "repeat-start" ? { on: !lines?.repeat_start } : {}) }], { keep: true });
      }
      case "ending": return bar ? act([{ op: "ending", measure: stretch?.measure ?? bar.measure, to_measure: stretch?.last ?? bar.measure, number: bar.barlines.ending === cmd.number ? "" : cmd.number }], { keep: true }) : undefined;
      case "jump": return bar ? act([{ op: "jump", measure: cmd.kind === "segno" || cmd.kind === "coda" ? stretch?.measure ?? bar.measure : stretch?.last ?? bar.measure, kind: cmd.kind }], { keep: true }) : undefined;
      case "joined-rest":
        // Several bars that are not one rest yet are joined; otherwise: how long?
        if (stretch && stretch.last > stretch.measure && stretch.last - stretch.measure + 1 !== bar?.multi_rest) {
          return act([{ op: "multi-rest", measure: stretch.measure, to_measure: stretch.last }], { keep: true });
        }
        return ask("rest");
      case "simile": {
        if (!bar) return;
        const firstBar = stretch?.measure ?? bar.measure, last = stretch?.last ?? bar.measure;
        return act([{ op: "simile", part: bar.part, measure: firstBar, ...(last > firstBar ? { to_measure: last } : {}) }], { keep: true });
      }
      case "simile-bars": {
        // One sign over every bar selected: they repeat as many bars before them.
        if (!bar) return;
        const firstBar = stretch?.measure ?? bar.measure, last = stretch?.last ?? bar.measure;
        return act([{ op: "simile", part: bar.part, measure: firstBar, to_measure: last, many: Math.max(2, last - firstBar + 1) }], { keep: true });
      }
      case "single-rests": return bar ? act([{ op: "multi-rest", measure: bar.measure, on: false }], { keep: true }) : undefined;
      case "break": {
        // A line or a page begins at the first bar selected; bars kept on the
        // line before are all those selected.  The same again takes it out.
        if (!bar) return;
        const first = stretch?.measure ?? bar.measure, last = stretch?.last ?? bar.measure;
        return act([{ op: "break", measure: first, kind: cmd.kind, ...(cmd.kind === "keep" && last > first ? { to_measure: last } : {}) }], { keep: true });
      }
      case "relayout": return act([{ op: "relayout" }], { keep: true });
      case "copy": return copy();
      case "cut": return copy(true);
      case "paste": return paste(cmd.new);
      case "repeat": {
        if (!stretch) return;
        const of = stretch, n = of.last - of.measure + 1;
        return act([{ op: "repeat", ...rangeFields(of, rows), ...(loose ? { only: ids } : {}) }], wholeBars(of) && !loose
          ? { then: (got) => { ids = []; sign = null; range = barsRange(of.top, of.bottom, of.last + 1, Math.min(of.last + n, got.measures - 1)); } } : {});
      }
      case "bars-out": {
        if (!bar) return;
        const of = stretch ?? barsRange(0, 0, bar.measure, bar.measure);
        return act([{ op: "delete-bars", measure: of.measure, to_measure: of.last }], { then: (got) => {
          const at = Math.min(of.measure, got.measures - 1);
          ids = []; sign = null; range = barsRange(of.top, of.bottom, at, at); cursor = { row: of.top, measure: at, at: ZERO };
        } });
      }
    }
  }

  /** The writing place, to the one after or before it. */
  function stepOn(by: 1 | -1) {
    return atCursor(async (b, staff, at) => {
      const row = cursor!.row;
      const stops = (of: Bar) => of.events.filter((e) => e.staff === staff && e.layer === palette.layer && !e.grace && !e.chord).map((e) => parse(e.onset)).sort(cmp);
      const next = by > 0 ? stops(b).find((s) => cmp(s, at) > 0) : stops(b).filter((s) => cmp(s, at) < 0).pop();
      clear();
      if (next) cursor = { row, measure: b.measure, at: next };
      else if (by > 0) cursor = b.measure + 1 < preview!.measures ? { row, measure: b.measure + 1, at: ZERO } : { row, measure: b.measure, at: lengthOf(b) };
      else if (b.measure > 0) {
        if (!all.some((x) => x.measure === b.measure - 1)) await showBar(b.p, b.measure - 1);
        const last = all.find((x) => x.p === b.p && x.measure === b.measure - 1);
        cursor = { row, measure: b.measure - 1, at: (last && stops(last).pop()) ?? ZERO };
      }
      if (!bars.some((x) => x.measure === cursor!.measure)) await showBar(b.p, cursor!.measure);
      await settle();
    });
  }

  function tuplet(actual: number): unknown {
    if (full && write && cursor) {
      // The chosen length at the writing place, divided.
      return atCursor(async (b, staff, at) => {
        if (await act([{ op: "write", ...beside(b), staff, layer: palette.layer, onset: str(at), type: palette.type, dots: palette.dots, rest: true }])) { await session.settled(); await divide(actual); }
      });
    }
    if (!pickedIds.length) return;
    if (full && picked.filter((e) => !e.chord && !e.grace).length === 1) return divide(actual);
    return on("tuplet", { actual });
  }
  function divide(actual: number) {
    const found = findEvent(all, pickedIds[0]);
    if (!found) return;
    return act([{ op: "divide", ...beside(found.bar), note: found.ev.i, actual }], { then: (got) => {
      const one = got.select[0] ? findEvent(got.bars, got.select[0]) : null;
      range = null; ids = got.select;
      if (!one) return;
      if (one.ev.type) palette = { ...palette, type: one.ev.type, dots: one.ev.dots };
      // On to the first rest in it: a note that was divided is its first.
      const at = parse(one.ev.onset);
      cursor = { row: rowOf(rows, one.bar.p, one.ev.staff), measure: one.bar.measure, at: one.ev.rest ? at : add(at, parse(one.ev.length)) };
      if (write) ids = [];
    } });
  }

  // ------------------------------------------------------------- questions

  const count = (text: string): number | null => (/^\d+$/.test(text.trim()) ? Number(text) : null);
  // Each with its sign (a Bravura code point), drawn beside its name in the list.
  const ANY_CLEF: [string, string, string][] = [["G/2/0", "Treble", "E050"], ["F/4/0", "Bass", "E062"], ["percussion/0/0", "Percussion", "E069"],
    ["C/3/0", "Alto", "E05C"], ["C/4/0", "Tenor", "E05C"],
    ["G/2/-1", "Treble, an octave lower", "E052"], ["G/2/1", "Treble, an octave higher", "E053"], ["F/4/-1", "Bass, an octave lower", "E064"]];
  const answer = (work: () => unknown) => { question = null; queue(work); };

  /** What is written at one note after another: the question goes along. */
  function askAtNotes(what: "lyric" | "chord" | "sticking") {
    const at = picked.find((e) => !e.grace && (what === "chord" || !e.rest));
    if (!at) { note = "Select the note it belongs to first."; return; }
    const of = findEvent(all, at.id)!.bar;
    const was = what === "lyric" ? at.lyrics["1"] ?? "" : what === "sticking" ? at.sticking
      : of.signs.find((s) => s.kind === "chord" && cmp(parse(s.at), parse(at.onset)) === 0)?.text ?? "";
    question = {
      title: what === "lyric" ? "Lyrics" : what === "chord" ? "Chord symbol" : "Sticking", done: "Write and go on",
      fields: [{ name: "text", label: what === "lyric" ? "The syllable at this note" : "At this note", value: was, like: what === "lyric" ? "glo-" : what === "chord" ? "F#m7/A" : "R" }],
      hint: what === "lyric" ? "A hyphen at the end joins it to the next syllable. Empty takes it away." : "Empty takes it away.",
      go: ({ text }) => answer(async () => {
        if (text.trim() !== was && !(await act([{ op: what === "chord" ? "chord-symbol" : what, ...beside(of), ...(what === "sticking" ? { notes: [at.i] } : { note: at.i }), text: text.trim() }], { keep: true }))) return;
        for (let id = at.id; ;) {
          const next = neighbour(all, id, 1);
          if (next === id) return;
          id = next;
          const ev = findEvent(all, id)!.ev;
          if (ev.rest || ev.chord || ev.grace || ev.staff !== at.staff) continue;
          pick([id]);
          await settle();
          return ask(what);
        }
      }),
    };
  }

  // Which one a change of instrument means: it is played back with that from there.
  const WHICH = (value: string) => ({ name: "instrument", label: "Find the instrument", value, kind: "instrument" as const, fills: "text" });
  function askText(b: Bar, here: number, what: "tempo" | "expression" | "instrument" | "rehearsal") {
    const kind = TEXT_KINDS.find((k) => k.kind === what)!, lone = picked.find((e) => !e.grace);
    const score = what === "tempo" || what === "rehearsal";      // for everybody, so over the first instrument
    const before = all.flatMap((x) => x.texts.filter((t) => t.kind === "rehearsal" && x.measure < here).map((t) => ({ m: x.measure, text: t.text }))).sort((x, y) => y.m - x.m)[0]?.text ?? "";
    question = {
      title: kind.label, done: "Write", hint: what === "tempo" ? "A metronome mark is typed as 1/4 = 120, 1/8 = 60 or 1/4. = 72, and a new beat as long as the old as 1/2. = 1/4, alone or after the words." : undefined,
      fields: [...(what === "instrument" ? [WHICH("")] : []), { name: "text", label: lone && !score ? "At the selected note" : `At bar ${b.number ?? b.measure + 1}`, like: kind.like,
          value: what === "rehearsal" && /^[A-Y]$/.test(before) ? String.fromCharCode(before.charCodeAt(0) + 1) : "" },
        ...(score ? [] : [{ name: "placement", label: "Where", value: what === "expression" ? "below" : "above", options: [["above", "Above"], ["below", "Below"]] as [string, string][], short: true }])],
      go: ({ text, placement, instrument }) => {
        if (text.trim()) answer(() => act([{ op: "text", part: score ? own?.parts[0] ?? preview!.parts[0] : b.part, measure: here, text: text.trim(), kind: what, ...(instrument ? { instrument } : {}), placement: placement ?? "above", ...(lone && !score ? { note: lone.i } : {}) }], { keep: true }));
      },
    };
  }

  function ask(what: Asking): void {
    if (what === "lyric" || what === "chord" || what === "sticking") return askAtNotes(what);
    const b = bar;
    if (!b) { note = "Select a bar first."; return; }
    const here = stretch?.measure ?? b.measure, last = stretch?.last ?? here, keep = { keep: true }, name = barName(here);
    const showing = (from: number, n: number) => { ids = []; sign = null; range = barsRange(stretch?.top ?? 0, stretch?.top ?? 0, from, from + n - 1); };
    switch (what) {
      case "tempo": case "expression": case "instrument": case "rehearsal": return askText(b, here, what);
      case "time":
        question = { title: "Time signature", done: `Write from bar ${name} on`, hint: "It changes no note: bars that no longer fit are marked, not altered.",
          fields: [{ name: "beats", label: "Beats", value: String(b.time?.[0] ?? 4), options: Array.from({ length: 24 }, (_, k) => [String(k + 1), String(k + 1)]), short: true },
            { name: "type", label: "Beat value", value: String(b.time?.[1] ?? 4), options: ["1", "2", "4", "8", "16", "32"].map((n) => [n, n]), short: true }],
          go: (v) => answer(() => act([{ op: "time", measure: here, beats: Number(v.beats), beat_type: Number(v.type) }], keep)) };
        return;
      case "key":
        question = { title: "Key signature", done: `Write from bar ${name} on`, hint: "Notes with no accidental of their own follow the new signature.",
          fields: [{ name: "fifths", label: "Key", value: String(b.keys["1"] ?? 0), options: Array.from({ length: 15 }, (_, k) => [String(k - 7), keyName(k - 7)]) },
            ...((own ?? preview!).parts.length > 1 ? [{ name: "who", label: "Where", value: "all", options: [["all", "Every instrument"], ["one", preview!.names[b.p] || "This instrument"]] as [string, string][] }] : [])],
          go: (v) => answer(() => act([{ op: "key", measure: here, fifths: Number(v.fifths), ...(v.who === "one" ? { part: b.part } : {}) }], keep)) };
        return;
      case "clef": {
        const staff = rows[stretch?.top ?? cursor?.row ?? 0]?.staff ?? 1, now = b.clefs[String(staff)];
        const is = now ? `${now[0]}/${now[0] === "percussion" ? 0 : now[1]}/${now[2]}` : "G/2/0";
        question = { title: "Clef", done: `Write from bar ${name} on`,
          fields: [{ name: "clef", label: "Clef", value: ANY_CLEF.some(([v]) => v === is) ? is : "G/2/0", options: ANY_CLEF },
            { name: "keep", label: "The notes after it", value: full ? "pitches" : "positions", options: [["pitches", "Keep their pitch"], ["positions", "Stay on their lines (the clef was misread)"]] }],
          go: (v) => answer(() => {
            const [s, at, shift] = v.clef.split("/");
            return act([{ op: "clef", part: b.part, staff, measure: here, sign: s, ...(Number(at) ? { line: Number(at) } : {}), octave_change: Number(shift), keep: v.keep }], keep);
          }) };
        return;
      }
      case "open": if (resting) askOpen(resting); return;
      case "rest":
        question = { title: "Multi-bar rest", done: "Write", fields: [{ name: "count", label: "Bars", value: String(b.multi_rest > 1 ? b.multi_rest : 8), kind: "number", short: true }],
          hint: "The rest at this bar is made that many bars long: bars are put in after it or taken out of it. To join empty bars that are there, select them first.",
          go: (v) => { const n = count(v.count); if (n) answer(() => act([{ op: "multi-rest", measure: here, count: n }], { then: () => showing(here, n) })); } };
        return;
      case "bars":
        question = { title: "Empty bars", done: "Put them in", fields: [{ name: "count", label: "How many", value: "1", kind: "number", short: true },
            { name: "where", label: "Where", value: "after", options: [["after", `After bar ${barName(last)}`], ["before", `Before bar ${name}`], ["end", own ? "At the end of this part" : "At the end of the piece"]] }],
          go: (v) => {
            const n = count(v.count), at = v.where === "end" ? preview!.measures - 1 : v.where === "after" ? last : here, where = v.where === "before" ? "before" : "after";
            if (n && n <= 500) answer(() => act(Array.from({ length: n }, () => ({ op: "insert-bar", measure: at, where })), v.where === "end" && !own && preview!.printed?.length ? {} : { then: () => showing(where === "before" ? at : at + 1, n) }));
          } };
        return;
      case "pickup":
        question = { title: "Pickup bar", done: "Make it a pickup", hint: "For the first bar of the piece or of a movement.", more: b.pickup ? [["A whole bar again", { n: "" }]] : [],
          fields: [{ name: "n", label: "How many", value: "1", kind: "number", short: true }, { name: "of", label: "Of", value: "4", options: [["2", "Half notes"], ["4", "Quarter notes"], ["8", "Eighth notes"], ["16", "Sixteenth notes"]] }],
          go: (v) => { const n = count(v.n); answer(() => act([{ op: "pickup", measure: here, length: n ? str(frac(n * 4, Number(v.of))) : null }], keep)); } };
        return;
      case "ending":
        question = { title: "Ending", done: "Write", fields: [{ name: "number", label: "Times", value: b.barlines.ending || "3", like: "1, 2", short: true }], more: [["No ending here", { number: "" }]],
          hint: "Over the selected bars. 1, 2 is one bracket for the first and the second time.",
          go: (v) => answer(() => act([{ op: "ending", measure: here, to_measure: last, number: v.number }], keep)) };
        return;
      case "repeat-end": {
        const now = all.find((x) => x.measure === last)?.barlines.repeat_end ?? 0;
        const set = (onIt: boolean, times = 2) => act([{ op: "barline", measure: last, kind: "repeat-end", on: onIt, times }], keep);
        if (!now) { queue(() => set(true)); return; }
        question = { title: "Repeat", done: "Write", fields: [{ name: "times", label: "Played how many times", value: String(now), kind: "number" }], more: [["No repeat here", { times: "0" }]],
          go: (v) => { const n = count(v.times); if (n !== null) answer(() => set(n > 0, Math.max(2, n))); } };
        return;
      }
      case "transpose":
        question = { title: "Transpose", done: "Move it", hint: "Every note selected, spelled as the key signature spells it.",
          fields: [{ name: "by", label: "Half tones", value: "2", options: Array.from({ length: 24 }, (_, k) => { const n = k < 12 ? 12 - k : 11 - k; return [String(n), `${n > 0 ? "Up" : "Down"} ${Math.abs(n)}`]; }) }],
          go: (v) => answer(() => carryOut({ do: "transpose", semitones: Number(v.by) })) };
    }
  }
  function changeSign() {
    if (sign?.what !== "text") return;
    const held = sign;
    question = { title: TEXT_KINDS.find((k) => k.kind === held.said.kind)?.label ?? "Text", done: "Write", fields: [...(held.said.kind === "instrument" ? [WHICH(held.said.instrument ?? "")] : []), { name: "text", label: "Says", value: held.said.text }],
      go: ({ text, instrument }) => {
        const means = instrument !== undefined && instrument !== (held.said.instrument ?? "") ? { instrument } : {};
        if (text.trim()) answer(() => act([textOp(held, { index: held.said.i, text: text.trim(), ...means })], { keep: true }));
      } };
  }

  /** A text or sign chosen from the bar's list: selected, as a tap on it selects it. */
  function chooseItem(item: Beside) {
    if (!listBar) return;
    listFor = { p: listBar.p, measure: listBar.measure };
    ids = []; range = null; sign = item.held;
    if (!bars.some((b) => b.measure === item.held.measure)) sheet()?.show(item.held.measure);
  }
  function stepSign(by: 1 | -1) {
    const next = stepped(items, sign, by);
    if (next) chooseItem(next);
    else note = bar ? `Nothing is written over or under bar ${barName(bar.measure)}.` : "Select a bar first.";
  }
  /** Where the dashed line after the text selected ends, or that it has none. */
  function askLine() {
    if (sign?.what !== "text" || !preview) return;
    const held = sign, now = lineOf, most = preview.measures;
    question = { title: `The line after “${held.said.text}”`, done: "Write",
      hint: now ? "Leave it empty to take the line out. The words stay." : "A dashed line from the words to the end of the bar given.",
      fields: [{ name: "to", label: "To the end of bar", value: now?.to != null ? barName(now.to) : "", like: barName(Math.min(held.measure + 2, most - 1)) }],
      go: ({ to }) => {
        const typed = to.trim();
        if (!typed && !now) return;
        let end: number | null = null;
        if (typed) {
          for (let k = held.measure; k < most; k++) if (barName(k) === typed) { end = k; break; }
          if (end === null) { note = `There is no bar ${typed} from the text's bar on.`; return; }
        }
        // (the text stays selected, to see where its line goes now)
        answer(() => act([textOp(held, { index: held.said.i, line: end })], { then: (got) => {
          const text = got.bars.find((b) => b.p === held.p && b.measure === held.measure)?.texts[held.said.i];
          ids = []; range = null; sign = text ? { ...held, said: text } : null;
        } }));
      } };
  }

  function keyed(event: KeyboardEvent) {
    // Alt+number is a tuplet here; Alt+Shift+1 to 3 change the mode (`modes.modeKey`).
    if (!active || modeKey(event, true) || (event.target as HTMLElement).closest("input, select, textarea") || !preview) return;
    // Enter on a focused button presses it; it is a new line only over the music.
    if (event.key === "Enter" && (event.target as HTMLElement).closest("button, a, [role=tab], dialog")) return;
    const cmd = keyAction(event);
    if (!cmd) return;
    event.preventDefault();
    run(cmd);
  }

  // ------------------------------------------------------------ what is on

  const ALTERS: Record<string, string> = { flat: "flat", natural: "natural", sharp: "sharp", "flat-flat": "double-flat", "double-sharp": "double-sharp" };
  const pressed = $derived.by(() => {
    const out = new Set<string>(), heardNotes = picked.filter((e) => !e.rest), showing = picked.length > 0 && !(write && full);
    const type = showing ? shared(picked, "type") : palette.type, dots = showing ? shared(picked, "dots") : palette.dots;
    if (type) out.add(type);
    if (dots) out.add("dot");
    if (showing ? picked.every((e) => e.rest) : palette.rest) out.add("rest");
    if (showing ? heardNotes.length > 0 && heardNotes.every((e) => e.cue) : palette.cue) out.add("cue");
    const head = heardNotes.length && !(write && full) ? shared(heardNotes, "head") : palette.head;
    if (head) out.add(head === "inverted triangle" ? "head-inverted" : `head-${head}`);
    if (write) out.add(`voice-${palette.layer}`);
    if (write) out.add(palette.drum === null ? "drum-any" : `drum-${palette.drum}`);
    if (heardNotes.length) {
      if (heardNotes.every((e) => e.tie_start)) out.add("tie");
      const roll = shared(heardNotes, "tremolo"), alter = shared(heardNotes, "accidental"), stick = shared(heardNotes, "sticking");
      if (roll) out.add(`roll-${roll}`);
      if (alter && ALTERS[alter]) out.add(ALTERS[alter]);
      if (stick) out.add(`stick-${stick}`);
      for (const name of heardNotes[0].marks) if (heardNotes.every((e) => e.marks.includes(name))) out.add(name);
      if (heardNotes.some((e) => e.slur_start || e.slur_stop)) out.add("slur");
    }
    if (picked.length && picked.every((e) => e.fermata)) out.add("fermata");
    const tuple = picked.length ? shared(picked, "tuplet") : null;
    if (tuple) out.add(`tuplet-${tuple[0]}`);
    // One beam over every note selected; no beam over any of them.
    const beams = new Set(picked.map((e) => e.beam ?? null));
    if (picked.length > 1 && beams.size === 1 && !beams.has(null)) out.add("beam");
    if (heardNotes.length && heardNotes.every((e) => !e.beam)) out.add("no-beam");
    const inTuplets = picked.filter((e) => e.bracket !== undefined && e.bracket !== null);
    if (inTuplets.length && inTuplets.every((e) => e.bracket)) out.add("bracket");
    if (inTuplets.length && inTuplets.every((e) => !e.bracket)) out.add("no-bracket");
    if (extending) out.add("extend");
    if (gathering) out.add("gather");
    if (bar) {
      const at = picked.length ? parse(picked[0].onset) : ZERO;
      for (const s of bar.signs) if (s.kind === "dynamic" && cmp(parse(s.at), at) === 0) out.add(`dyn-${s.text}`);
      const last = all.find((b) => b.p === bar.p && b.measure === (stretch?.last ?? bar.measure)) ?? bar;
      if (bar.barlines.repeat_start) out.add("repeat-start");
      if (last.barlines.repeat_end) out.add("repeat-end"); else if (last.barlines.right !== "normal") out.add(`bar-${last.barlines.right}`);
      if (bar.barlines.ending) out.add(`ending-${bar.barlines.ending}`);
      if (bar.multi_rest > 1) out.add("multi-rest");
      if (bar.pickup) out.add("pickup");
      if (bar.break) out.add(`break-${bar.break}`);
    }
    return out;
  });
  const can = $derived({ notes: picked.length > 0, writing: picked.length > 0 || write, bar: !!bar, range: !!stretch || !!sign, kept: !!clip && !!(stretch || cursor) });
  const barName = (m: number) => preview?.numbers[m] ?? String(m + 1);
  const hint = $derived.by(() => {
    if (extending) return "Tap where the selection is to end";
    if (gathering) return `${picked.length ? `${picked.length} picked. ` : ""}Tap notes to pick them, and again to leave them out`;
    if (sign) return "A sign is selected";
    if (write && palette.drum !== null) return `Tap the beat the ${(KIT.find((k) => k.at === palette.drum)?.name ?? "drum").toLowerCase()} goes on`;
    if (write) return full ? (keyboard ? "Play a key, tap the staff, or type A to G" : "Tap the staff, or type A to G") : "Tap between the notes to put one in";
    if (range) return range.measure === range.last ? `${wholeBars(range) ? "Bar" : "In bar"} ${barName(range.measure)}` : `Bars ${barName(range.measure)} to ${barName(range.last)}`;
    if (picked.length === 1) return `${picked[0].rest ? "A rest" : picked[0].spelled.replace(/^x:/, "Line ")} in bar ${barName(barAt?.measure ?? 0)}`;
    if (picked.length) return `${picked.length} notes`;
    return "Tap a note, a sign or a bar. Drag over the music for more.";
  });
  /** The tab of tools for what is selected, while selecting. */
  const follow = $derived(write ? null : tabFor({ sign: sign ? { what: sign.what, kind: sign.what === "sign" ? sign.sign.kind : sign.said.kind } : null,
    notes: ids.length, bars: !!range && wholeBars(range), passage: !!range }));
  /** A single note shows no box and no handles: there is nothing to drag
   *  them to (the owner, 2026-12-05). */
  const shownRange = $derived(range ?? (write || loose || ids.length <= 1 ? null : stretch));

  const editProps = $derived<SheetEditProps>({
    selection: pickedIds, range: shownRange, sign, caret: write ? cursor : null, short: flags.filter((f) => onSheet(f.part)).map((f) => f.measure), doubts: doubtBars, heard,
    writing: write, ontap: tapped, onwriting, onrange: pickRange, aim, pitched, onpitch, onturn: (by) => run({ do: "page", by }),
  });

  // Beside the music: Piece and Changes, and Bar where there is no Check to show a bar's facts in (F15).
  const SIDES: Record<Side, string> = { piece: "Piece", changes: "Changes", bar: "Bar" };
  const sides = $derived<Side[]>(hasCheck ? ["piece", "changes"] : ["piece", "changes", "bar"]);
  /** Narrow (the tablet held upright): what is beside the music is chosen from one button. */
  let sidesMenu = $state(false);
  const choose = (which: Side) => { side = side === which ? null : which; sidesMenu = false; };

  /** The line under the title: a bar that does not add up. */
  const sub = $derived(line?.warn && bar ? `Bar ${barName(bar.measure)}: ${line.text}`
    : flags.length ? `${flags.length} ${flags.length === 1 ? "bar does" : "bars do"} not add up` : "");

  // The music's room: under the bar and over the tools (`PageStack.inset`).
  let top: HTMLElement | undefined = $state(), foot: HTMLElement | undefined = $state();
  $effect(() => {
    if (!top || !foot || !active) return;
    const watch = new ResizeObserver(() => {
      const next = { top: top!.offsetHeight, bottom: foot!.offsetHeight };
      if (next.top !== inset?.top || next.bottom !== inset?.bottom) inset = next;
    });
    watch.observe(top); watch.observe(foot);
    return () => watch.disconnect();
  });

  // What the measuring run (`measure.svelte.ts`) may ask of Edit; each
  // resolves once the change is on the screen: a note or an undo when the page
  // drawn for it is shown (`data-drawn` counts them).
  const drawnCount = () => Number(document.querySelector<HTMLElement>(".piece .spot.desk-row .page")?.dataset.drawn ?? 0);
  const standShown = () => !!document.querySelector(".piece[data-piece-mode='play'] .spot.seen .page:not([data-drawn='0']), .piece[data-piece-mode='play'] .spot.seen .paper canvas");
  const deskShown = () => !!document.querySelector(".piece[data-piece-mode='edit'] .spot.desk-row .page:not([data-drawn='0'])");
  let probed = 0;
  async function landed(change: () => Promise<unknown>, what: string) {
    // Counted once what was queued before it has been drawn.
    let was = 0;
    if ((await queue(() => { was = drawnCount(); return change(); })) === false) throw new Error(`${what} could not be made.`);
    await until(() => drawnCount() !== was, what);
  }
  $effect(() => offer({
    write: () => landed(() => {
      const one = bars.filter((b) => b.p === 0);
      return put(one[probed++ % one.length], 1, ZERO, { step: "G", octave: 4 });
    }, "A note"),
    undo: () => landed(stepBack, "An undo"),
    mode: async (to) => { onmode(to); await until(to === "edit" ? deskShown : to === "play" ? standShown : () => true, "The mode change"); },
    noop: async () => {},
  }));
</script>

<svelte:window onkeydown={keyed} onfocus={() => (clip = clipNow())} />

{#snippet tools()}
  <!-- What a tap on the music does: always in sight, one tap either way. -->
  <div class="seg big mode" role="group" aria-label="What a tap on the music does" data-mode-switch>
    <button class:on={!write} aria-pressed={!write} data-mode="select" onclick={() => write && run({ do: "write" })} title="Select: tap a note, a sign or a bar; hold and drag for a stretch of music" aria-label="Select"><MousePointer2 size={18} strokeWidth={1.75} /><span>Select</span></button>
    <button class:on={write} aria-pressed={write} data-mode="write" onclick={() => !write && run({ do: "write" })} title="Write: tap the staff where the note goes (N)" aria-label="Write"><Music2 size={18} strokeWidth={1.75} /><span>Write</span></button>
  </div>
  <button class="vbtn" class:on={recordOpen} aria-pressed={recordOpen} onclick={() => { recordOpen = !recordOpen; if (recordOpen) void readySound(); }}
    title="Record from a MIDI keyboard: a take to a click or following you, or what was just played" aria-label="Record from a MIDI keyboard" data-record-button><KeyboardMusic size={21} strokeWidth={1.75} /></button>
  <button class="vbtn" disabled={!history.done.length} onclick={() => run({ do: "undo" })} title="Undo (Ctrl+Z)" aria-label="Undo"><Undo2 size={21} strokeWidth={1.75} /></button>
  <button class="vbtn" disabled={!history.undone.length} onclick={() => run({ do: "redo" })} title="Redo (Ctrl+Y)" aria-label="Redo"><Redo2 size={21} strokeWidth={1.75} /></button>
  <span class="sep"></span>
  <button class="vbtn spare" disabled={!stretch} onclick={() => run({ do: "copy" })} title="Copy what is selected (Ctrl+C)" aria-label="Copy"><Copy size={20} strokeWidth={1.75} /></button>
  <button class="vbtn roomy" disabled={!stretch} onclick={() => run({ do: "cut" })} title="Cut (Ctrl+X)" aria-label="Cut"><Scissors size={20} strokeWidth={1.75} /></button>
  <button class="vbtn spare" disabled={!can.kept} onclick={() => run({ do: "paste" })} title={clip ? `Paste ${clip.said} from ${clip.from} over the music here (Ctrl+V)` : "Nothing has been copied yet"} aria-label="Paste"><ClipboardPaste size={20} strokeWidth={1.75} /></button>
  <button class="vbtn spare-narrow" disabled={!can.range} onclick={() => run({ do: "delete" })} title="Empty what is selected; a sign is taken out (Delete)" aria-label="Delete"><Trash2 size={20} strokeWidth={1.75} /></button>
  <span class="sep"></span>
  <div class="seg big sides" role="group" aria-label="Beside the music">
    {#each sides as which (which)}
      <button class:on={side === which} aria-pressed={side === which} data-side-button={which} onclick={() => choose(which)}>{SIDES[which]}</button>
    {/each}
  </div>
  <button class="vbtn sides-one" class:on={sidesMenu || !!side} onclick={() => (sidesMenu = !sidesMenu)} aria-expanded={sidesMenu}
    title="Beside the music: the piece, the changes made{hasCheck ? '' : ', the bar'}" aria-label="Beside the music" data-sides-menu><PanelRight size={21} strokeWidth={1.75} /></button>
  <SaveState line={autosave.line} changes={autosave.changes} />
{/snippet}

<div class="editor" class:resting={!active} aria-hidden={!active} onfocusin={(e) => { if (!active) keepOut(e, e.currentTarget); }} data-desk-page={preview?.page} data-bar={barAt ? `${barAt.p}.${barAt.measure}` : ""} data-writing={write} data-busy={session.busy || session.redrawing}>
  <div class="top" bind:this={top}>{#if active || stage >= 1}{@render head({ tools, sub })}{/if}</div>

  <div class="hole">
    {#if sidesMenu}
      <div class="sides-list" role="group" aria-label="Beside the music">
        {#each sides as which (which)}
          <button class="btn ghost" class:on={side === which} aria-pressed={side === which} data-side-button={which} onclick={() => choose(which)}>{SIDES[which]}</button>
        {/each}
      </div>
    {/if}
    {#if side && preview}
      <EditPanels {session} {piece} {side} {hasCheck} {bar} {line} note={picked.length === 1 && bar && findEvent([bar], pickedIds[0]) ? picked[0].i : null}
        onclose={() => (side = null)} onact={(step) => queue(() => act(step, { keep: true }))}
        oninstruments={(step) => queue(() => { clear(); cursor = null; return act(step, { keep: true }); })}
        ontext={textAct} onjump={(measure) => queue(() => jump(barAt?.p ?? 0, measure))} onbarop={(op, fields) => queue(() => barOp(op, fields))} onbarsout={() => run({ do: "bars-out" })} />
    {/if}
    <!-- (there while resting too, so that entering Edit mounts nothing) -->
    <div class="pages">
        <Listen bind:this={listen} from={() => barAt?.measure ?? bars[0]?.measure ?? 0} onbar={playing} onfail={(why) => (note = why)} onplaying={(on) => (listening = on)}
          load={async () => { heardPaper = paperOn; return soundNow(); }} />
        <span class="sep"></span>
        <button class="vbtn small" disabled={shownPage <= 1} onclick={() => run({ do: "page", by: -1 })} title="Previous page (Page Up)" aria-label="Previous page"><ChevronLeft size={20} strokeWidth={1.75} /></button>
        <span class="figure" class:busy={session.busy}>{shownPage} of {pageCount}</span>
        <button class="vbtn small" disabled={shownPage >= pageCount} onclick={() => run({ do: "page", by: 1 })} title="Next page (Page Down)" aria-label="Next page"><ChevronRight size={20} strokeWidth={1.75} /></button>
        <span class="sep"></span>
        <button class="vbtn small" disabled={zoom <= 1} onclick={() => (zoom = Math.max(1, zoom - 0.25))} title="Smaller; at its smallest it is the size it is played from" aria-label="Page smaller"><ZoomOut size={18} strokeWidth={1.75} /></button>
        <button class="vbtn small" disabled={zoom >= 4} onclick={() => (zoom = Math.min(4, zoom + 0.25))} title="Larger" aria-label="Page larger"><ZoomIn size={18} strokeWidth={1.75} /></button>
      </div>
    {#if active && !preview && !fault}<p class="gate">Opening…</p>{/if}
    {#if fault}<p class="pill bad" role="alert">{fault}</p>{:else if said}<button class="pill" onclick={() => { note = ""; session.note = ""; autosave.note = ""; }}>{said}</button>{/if}
  </div>

  <div class="foot" bind:this={foot}>
    {#if sign}
      <div class="signs">
        <b>{sign.what === "text" ? `“${sign.said.text}”` : signName(sign.sign)}</b>
        {#if sign.what === "text"}<button class="btn outline" onclick={changeSign} title="Say it differently">Change…</button>{/if}
        {#if sign.what === "text" && sign.said.kind !== "rehearsal"}
          <button class="btn outline" onclick={askLine} title={lineOf ? "End its dashed line with another bar, or take the line out" : "Draw a dashed line after it, to the end of a bar"}>{lineOf ? "Line…" : "Add a line…"}</button>
        {/if}
        <button class="btn outline" onclick={() => queue(otherSide)} title="Put it on the other side of the staff">{(sign.what === "text" ? sign.said.placement : sign.sign.placement) === "above" ? "Put it below" : "Put it above"}</button>
        <button class="btn danger" onclick={() => run({ do: "delete" })} title={lineOf ? "Take it out with its line (Delete)" : "Take it out (Delete)"}><Trash2 size={16} strokeWidth={1.5} />Take it out</button>
      </div>
    {/if}
    {#if items.length && !question && !write && listBar}
      <div class="beside" role="group" aria-label={`Written over or under bar ${barName(listBar.measure)}`} data-beside>
        <span class="beside-head">Bar {barName(listBar.measure)}</span>
        {#each items as item (item.key)}
          <button class="chip" class:on={isHeld(item, sign)} aria-pressed={isHeld(item, sign)} title={`${item.title} (W steps through them)`}
            onclick={() => chooseItem(item)}>{item.label}</button>
        {/each}
      </div>
    {/if}
    {#if resting && !question && !write}
      <div class="signs" data-resting>
        <b>{resting.joined ? `A rest of ${resting.count} bars` : `${resting.count} empty bars`}, {barName(resting.first)} to {barName(resting.first + resting.count - 1)}</b>
        <button class="btn primary" onclick={() => run({ do: "ask", what: "open" })} title="Open the rest at one bar; what is before and after stays a rest">Write inside it…</button>
        {#if resting.joined}
          <button class="btn outline" onclick={() => run({ do: "ask", what: "rest" })}>Make it longer or shorter…</button>
          <button class="btn outline" onclick={() => run({ do: "single-rests" })}>Single bars</button>
        {:else}<button class="btn outline" onclick={() => run({ do: "joined-rest" })}>Join them</button>{/if}
      </div>
    {/if}
    {#if question}<Ask {question} onclose={() => (question = null)} />{/if}
    {#if recordOpen && active}<RecordStrip bind:this={strip} place={takePlace} sound={soundNow} ontake={took} onclose={() => (recordOpen = false)} bind:recording {kept} />{/if}
    {#if (active && !opening) || stage >= 2}<Palette {write} {full} on={pressed} {can} {run} {coming} {hint} {drums} {follow} groups={active ? ALL : stage - 2} />{/if}
  </div>
</div>

<style>
  /* Over the desk, which is the piece screen's: the bar on top, the tools at
     the foot, and nothing in between that a press on the music could hit. */
  .editor { position: absolute; inset: 0; z-index: 20; display: flex; flex-direction: column; pointer-events: none; }
  /* Mounted and laid out ahead, while Play shows: entering Edit only shows it
     (mounting it at the change was 270 ms of a frame at x6, Task 12).  Moved
     aside, not hidden: visibility is inherited, and showing it restyled all
     of it (as with the pages in Task 9). */
  .editor.resting { translate: 0 -110vh; }    /* (just off the screen: `ahead.ts`) */
  .top, .foot { flex: none; pointer-events: auto; }
  .foot { display: flex; flex-direction: column; }
  .hole { position: relative; flex: 1; min-height: 0; }
  /* (a component's root as well: the panels are EditPanels') */
  .hole > :global(*) { pointer-events: auto; }
  .gate { pointer-events: none !important; }
  .sep { width: 1px; height: 26px; background: var(--line); flex: none; margin: 0 3px; }
  .seg.big { flex: none; }
  .seg.big button { height: 38px; padding: 0 12px; font-size: var(--text-control); }
  .seg.mode { margin: 0 4px; }
  .seg.mode button { height: 44px; padding: 0 14px; display: inline-flex; align-items: center; gap: 6px; font-weight: 600; }
  .pages { position: absolute; right: 14px; bottom: 12px; z-index: 9; display: flex; align-items: center; gap: 2px; padding: 3px 5px; border-radius: 999px;
    background: var(--popover); border: 1px solid var(--line-popover); box-shadow: var(--shadow-float); color: var(--text-muted); }
  .pages .busy { opacity: .55; }
  .gate { position: absolute; inset: 0; margin: 0; display: grid; place-content: center; color: var(--text-muted); }
  .pill { position: absolute; left: 14px; bottom: 14px; z-index: 12; margin: 0; max-width: calc(100% - 290px); padding: 9px 16px; border-radius: 999px;
    border: 1px solid var(--line-popover); background: var(--popover); color: var(--text); font: var(--text-control) var(--font-ui); box-shadow: var(--shadow-float); cursor: pointer; text-align: center; }
  .pill.bad { color: var(--critical); border-color: var(--critical); cursor: default; }
  .signs { flex: none; display: flex; align-items: center; gap: var(--s2); padding: 8px 12px; background: var(--popover); border-top: 1px solid var(--line-popover); flex-wrap: wrap; }
  .signs b { margin-right: var(--s2); color: var(--text-strong); font-weight: 600; max-width: 40vw; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .signs .btn { height: 42px; }
  /* What is written over and under the bar: one row, scrolled sideways where it is long. */
  .beside { flex: none; display: flex; align-items: center; gap: 6px; padding: 6px 12px; background: var(--popover); border-top: 1px solid var(--line-popover);
    overflow-x: auto; scrollbar-width: thin; }
  .beside-head { flex: none; color: var(--text-dim); font-size: var(--text-small); margin-right: 4px; }
  .chip { flex: none; min-height: 36px; max-width: 60vw; padding: 0 12px; border: 1px solid var(--line); border-radius: 999px; background: transparent; color: var(--text-muted);
    font: var(--text-control) var(--font-ui); cursor: pointer; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  :global(:where(html:not(.tablet))) .chip:hover { background: var(--control-hover); }
  .chip.on { background: var(--popover-selected); border-color: transparent; color: var(--text-strong); }
  @media (max-width: 820px) { .roomy, .top :global(.sep) { display: none; } }
  /* Held upright the bar has no room for the three names: one button, and a list under it. */
  .sides-one { display: none; }
  .sides-list { position: absolute; top: 8px; right: 8px; z-index: 14; display: flex; flex-direction: column; min-width: 180px; padding: 6px;
    background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-modal); box-shadow: var(--shadow-float); }
  .sides-list .btn { justify-content: flex-start; height: 44px; }
  .sides-list .btn.on { background: var(--popover-selected); color: var(--text-strong); }
  @media (max-width: 1100px) { .sides { display: none; } .sides-one { display: inline-flex; } }
  @media (max-width: 640px) { .seg.mode span { display: none; } .seg.mode button { padding: 0 11px; } }
  /* (copy and paste are under Selection too) */
  @media (max-width: 520px) { .spare { display: none; } }
  @media (max-width: 430px) { .spare-narrow { display: none; } }
</style>
