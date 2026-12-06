<script lang="ts">
  // The viewer in edit mode: the same page at the same size on the same paper
  // (`components/edit/Sheet.svelte`), with the tools under it.
  //
  // A press becomes operations (`sheeets.edits`), and the page is drawn again
  // with them made, on this device where that can be and else by the server
  // (`lib/desk.ts`).  They are done in the order they were pressed, so typing
  // faster than the page is drawn loses nothing (`queue`).
  import { tick, untrack } from "svelte";
  import { ArrowLeft, ChevronLeft, ChevronRight, ClipboardPaste, Copy, MoreHorizontal, MousePointer2, Pencil, Plus, Redo2, Save, Scissors, Trash2, Undo2, X, ZoomIn, ZoomOut } from "@lucide/svelte";
  import { api, before, desk, go } from "../lib/client.svelte";
  import { ApiError } from "../lib/api";
  import { clipNow, keepClip, type Passage } from "../lib/clip";
  import { stemOf, type Held } from "../lib/drawn";
  import { setFull } from "../lib/fullscreen";
  import { relative } from "../lib/time";
  import { tablet } from "../lib/touch";
  import { barOf, type Doubt } from "../lib/doubts";
  import { beatName, drumAt, headAt, KIT, nextDrum, overBottom, placeName, staffKind } from "../lib/kit";
  import type { Piece, Version } from "../lib/types";
  import { Scans } from "../lib/pages";
  import { inForce, NOTHING, paperWidth, placeOf, printOf, surroundOf, viewOf, type AllPrefs } from "../lib/prefs";
  import { loadPrefs } from "../lib/prefstore";
  import { offer, until } from "../lib/measure.svelte";
  import { loadBookmark, loadSettings, saveBookmark } from "../lib/viewer";
  import {
    add, after, barsRange, cmp, frac, joined, lengthOf, parse, rangeFields, rowOf, rowsOf, settledRange, spanOf, staffAt, str, valueOf, wholeBars, within, writeAt, xOf,
    ZERO, type Frac, type Range, type Row,
  } from "../lib/select";
  import { tabFor, type Asking, type Command } from "../lib/tools";
  import { onScan, type ScanBoxes } from "../lib/feedback";
  import type { Sound } from "../lib/player";
  import Modes from "../components/desk/Modes.svelte";
  import ScanPane from "../components/desk/ScanPane.svelte";
  import BarFeedback from "../components/BarFeedback.svelte";
  import EditorDoubts from "../components/EditorDoubts.svelte";
  import EditorInstruments from "../components/EditorInstruments.svelte";
  import EditorPiece from "../components/EditorPiece.svelte";
  import EditorTexts from "../components/EditorTexts.svelte";
  import Ask, { type Question } from "../components/edit/Ask.svelte";
  import Listen from "../components/edit/Listen.svelte";
  import Palette from "../components/edit/Palette.svelte";
  import Sheet, { type Aimed, type Tap } from "../components/edit/Sheet.svelte";
  import type { Drawn } from "../lib/drawn";
  import {
    between, chordEnd, draftIndex, dropFrom, emptyHistory, findEvent, flagLine, flat, keyAction, keyName, lengthLine, loadDraft, nearest, neighbour,
    noteOps, parseId, pitchOf, placeAt, positionOf, push, redo, saveDraft, shared, TEXT_KINDS, textOp, undo, type Bar, type Ev, type History, type Op, type Preview,
  } from "../lib/editor";

  // `doubt`: where to open: the number of a doubt (from Review), or a bar and
  // which instrument's, "b12.0" (from Proofread).
  let { pieceId, doubt = "", onleave }: {
    pieceId: string; doubt?: string;
    /** Back to Play on the piece screen it is opened over (until Task 12 takes this screen into it). */
    onleave?: () => void;
  } = $props();

  let piece = $state.raw<Piece | null>(null);
  let version = $state.raw<Version | null>(null);
  let preview = $state.raw<Preview | null>(null);
  let history = $state.raw<History>(emptyHistory());
  // Bars seen since the last edit, on this page and on others: a selection
  // may reach over several pages.
  let known = $state.raw(new Map<string, Bar>());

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
  let full = $state(true);                       // a bar stays as long as its time signature says
  // `drum`: the drum a tap on a drum staff writes, whatever the height of the
  // tap (a place over the bottom line, `lib/kit.ts`); null, the drum tapped.
  let palette = $state({ type: "quarter", dots: 0, rest: false, layer: 1, head: "normal", cue: false, drum: null as number | null });
  let question = $state.raw<Question | null>(null);
  let clip = $state.raw(clipNow());
  let error = $state("");
  let note = $state("");
  let busy = $state(false);
  let drawing = $state(false);                   // the page is being drawn again behind the bars told
  let saving = $state(false);
  let menu = $state(false);

  let prefs = $state.raw<AllPrefs>(NOTHING);
  let screenSize = $state.raw({ width: innerWidth, height: innerHeight });
  let stageW = $state(0);
  let zoom = $state(1);
  let sheet: ReturnType<typeof Sheet> | undefined = $state();

  type Side = "scan" | "bar" | "piece" | "doubts" | "changes";
  const SIDES: Record<Side, string> = { scan: "Scan", bar: "Bar", piece: "Piece", doubts: "Doubts", changes: "Changes" };
  let side = $state<Side | null>(null);
  let scanPage = $state(1);
  let scanUrl = $state("");
  let boxes = $state.raw<ScanBoxes>({});          // where each bar of the stored version is on the scan
  let scanPane: ReturnType<typeof ScanPane> | undefined = $state();
  let wide = $state(innerWidth);
  const compact = $derived(tablet || wide < 1100);
  const roomy = $derived(!compact && wide >= 1400);       // for the ways to the other tools in the bar

  const scanCount = $derived(piece?.scan_pages ?? 0);
  const ops = $derived(flat(history));
  const bars = $derived(preview?.bars ?? []);
  const all = $derived([...known.values()]);
  const rows = $derived<Row[]>(rowsOf(all));
  const pickedIds = $derived(range ? within(all, rows, range) : ids);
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
  const flags = $derived(preview?.flags ?? []);

  // ------------------------------------------------------------ the paper

  const values = $derived(inForce(prefs, null, pieceId).values);
  const print = $derived(printOf(values, placeOf(values, screenSize.width, screenSize.height)));
  /** How the server is asked to draw: as the viewer does.  While writing, a
   *  multi-bar rest the viewer makes is the bars it stands for, to write in. */
  const view = $derived.by(() => { const v = viewOf(print); if (write) delete v.rests; return v; });
  const aspect = $derived.by(() => {
    const box = /viewBox="0 0 ([\d.]+) ([\d.]+)"/.exec(preview?.svg ?? "");
    return box ? Number(box[2]) / Number(box[1]) : 1.414;
  });
  const pageW = $derived(paperWidth(values, aspect, screenSize, stageW));
  const doubtBars = $derived(!values.doubts || !version || !preview ? [] : version.doubts
    .filter((d) => d.state === "open" && !d.resolved && typeof d.measure === "number")
    .map((d) => draftIndex(preview!.origins, d.measure)).filter((m): m is number => m !== null));

  // --------------------------------------------------------------- loading

  const remembered = (key: string, otherwise: string) => { try { return localStorage.getItem(key) ?? otherwise; } catch { return otherwise; } };
  const remember = (key: string, value: string) => { try { localStorage.setItem(key, value); } catch { /* this visit only */ } };

  async function load(id: string) {
    error = ""; note = ""; preview = null; clear(); snaps.clear();
    try {
      prefs = await loadPrefs(api).catch(() => NOTHING);
      if (loadSettings().full && tablet) setFull(true);
      const got = await api.get<Piece>(`/api/pieces/${id}`);
      piece = got;
      if (!got.current_version_id) { error = "This piece has not been read yet."; return; }
      version = await api.get<Version>(`/api/versions/${got.current_version_id}`);
      const scanned = (got.scan_pages ?? 0) > 0;
      full = remembered(`sheeets.full.${id}`, scanned ? "0" : "1") === "1";
      zoom = Math.min(4, Math.max(1, Number(remembered("sheeets.editzoom", "1")) || 1));
      history = loadDraft(localStorage, version.id);
      if (history.done.length) note = `${history.done.length} unsaved ${history.done.length === 1 ? "change was" : "changes were"} kept on this device and put back.`;
      scans?.close();
      scans = new Scans(api, id, got.scan_pages ?? 0);
      const left = loadBookmark(id);
      await refresh(left?.surface === "score" && left.bar !== null ? { focus: { part: 0, measure: left.bar } } : { page: 1 });
      if (!compact && scanned) side = "scan";
      if (scanned) {
        await showScan(1);
        const of = version.id;
        api.get<ScanBoxes>(`/api/versions/${of}/bars`).then((found) => { if (version?.id === of) boxes = found; }, () => {});
      }
      const named = /^\d+$/.test(doubt) ? version.doubts.find((d) => d.index === Number(doubt)) : undefined;
      if (named) {
        await pickDoubt(named);
        if (scanned) side = "scan";              // came here to compare this bar with the page
        if (named.page && named.page !== scanPage) await showScan(named.page);
      } else if (/^b\d+\.\d+$/.test(doubt)) {
        const [measure, p] = doubt.slice(1).split(".").map(Number);
        if (!history.done.length) await jump(Math.min(p, Math.max(0, (preview as Preview | null)?.parts.length ?? 1) - 1), measure);
        if (scanned) side = "scan";
      } else if (!scanned && version.provenance.written && !history.done.length) start();
    } catch (e) { error = (e as Error).message; }
  }

  let scans: Scans | null = null;
  $effect(() => { if (pieceId) untrack(() => { load(pieceId); }); return () => { scans?.close(); setFull(false); }; });
  $effect(() => { remember("sheeets.editzoom", String(Math.round(zoom * 100) / 100)); });

  // Turned round, or a window made wider.  A keyboard that comes up takes
  // height only, and moves no music.
  $effect(() => {
    void wide;
    const wait = setTimeout(() => { if (innerWidth !== screenSize.width) screenSize = { width: innerWidth, height: innerHeight }; }, 350);
    return () => clearTimeout(wait);
  });
  // The version is laid out on this device too, behind what is seen of it.
  $effect(() => { const id = version?.id, how = view; if (id && preview) untrack(() => { desk.open(id, how); }); });
  let drawnAs = "";
  $effect(() => {
    const now = JSON.stringify(view);
    if (!preview || now === drawnAs) return;
    untrack(() => { queue(() => refresh({ focus: { part: 0, measure: barAt?.measure ?? bars[0]?.measure ?? 0 } })); });
  });

  // ------------------------------------------------------------- the server

  let waiting: Promise<unknown> = Promise.resolve();
  function queue(work: () => unknown): Promise<unknown> {
    waiting = waiting.then(work).catch((e) => { error = (e as Error).message; });
    return waiting;
  }

  // The pages drawn for the last few states of the history, so that undo and
  // redo show a state seen before at once, on this device, with no trip and
  // no drawing (2026-12-05: undo and redo were 450-500 ms with the processor
  // slowed six times, and showed nothing until then).  A state is named by its
  // last step, which is never the last step of another state: a step undone
  // and replaced by a new one is gone for good.
  const EMPTY: Op[] = [];
  const snaps = new Map<Op[], { preview: Preview; view: string }>();
  const stateOf = (h: History) => h.done[h.done.length - 1] ?? EMPTY;
  function keepSnap(of: History, got: Preview, how: string) {
    const key = stateOf(of);
    snaps.delete(key);
    snaps.set(key, { preview: got, view: how });
    while (snaps.size > 16) snaps.delete(snaps.keys().next().value!);
  }
  /** The state the history is in now, from a page drawn for it before. */
  function fromSnap(): Preview | null {
    const snap = snaps.get(stateOf(history));
    if (!snap || snap.view !== JSON.stringify(view) || !version) return null;
    asked += 1;                                    // a drawing on its way for another state is not shown
    known = new Map(snap.preview.bars.map((b) => [b.id, b] as const));
    preview = snap.preview;
    saveDraft(localStorage, version.id, history);
    return snap.preview;
  }

  type Where = { page?: number; focus?: { part: number; measure: number } };
  // Each page asked for counts one up, so that a drawing behind (`drawSoon`)
  // that comes back after another page was asked for is not shown.
  let asked = 0;
  /** Ask for the version with the edits so far, drawn. */
  async function refresh(where: Where | null, changed = false): Promise<Preview | null> {
    if (!version) return null;
    busy = true; error = "";
    asked += 1;
    try {
      drawnAs = JSON.stringify(view);
      const of = history;
      const got = await desk.post<Preview>(version.id, "preview", { ops: flat(of), view, ...(where ?? {}) });
      keepSnap(of, got, drawnAs);
      known = new Map([...(changed ? [] : known), ...got.bars.map((b) => [b.id, b] as const)]);
      preview = got;
      saveDraft(localStorage, version.id, history);
      return got;
    } catch (e) {
      const refused = e instanceof ApiError && e.status === 409 ? (e.detail as { op?: number } | undefined) : undefined;
      if (refused && typeof refused.op === "number") {
        // It cannot be done: the list goes on without that step.
        history = dropFrom(history, refused.op);
        note = (e as Error).message;
        saveDraft(localStorage, version.id, history);
        if (preview === null) await refresh({ page: 1 });
      } else error = (e as Error).message;
      return null;
    } finally { busy = false; }
  }

  /** The bars a press changed, told by this device before the page is drawn
   *  (`desk.quick`): the page on the screen stays, with what the press wrote
   *  drawn over it, and the page drawn again follows (`drawSoon`).  Null
   *  where the page has to be drawn first; false where the edit cannot be
   *  made. */
  async function quickly(): Promise<Preview | null | false> {
    if (!version || !preview) return null;
    try {
      const got = await desk.quick<Pick<Preview, "bars" | "said" | "select" | "flags" | "measures">>(version.id, flat(history));
      if (!got || !preview) return null;
      const fresh = new Map(got.bars.map((b) => [b.id, b] as const));
      known = new Map([...known, ...fresh]);
      preview = { ...preview, ...got, bars: preview.bars.map((b) => fresh.get(b.id) ?? b) };
      saveDraft(localStorage, version.id, history);
      return preview;
    } catch (e) {
      const refused = e instanceof ApiError && e.status === 409 ? (e.detail as { op?: number } | undefined) : undefined;
      if (!refused || typeof refused.op !== "number") return null;
      history = dropFrom(history, refused.op);
      note = (e as Error).message;
      saveDraft(localStorage, version.id, history);
      return false;
    }
  }
  /** Draw the page again behind what the screen shows, once for all the
   *  presses made while it was being drawn. */
  let pressedAgain = false;
  function drawSoon() {
    if (drawing) { pressedAgain = true; return; }
    drawing = true;
    void (async () => {
      try {
        do {
          pressedAgain = false;
          const now = history, at = asked, id = version?.id, how = JSON.stringify(view);
          if (!id) break;
          const got = await desk.post<Preview>(id, "preview", { ops: flat(now), view });
          if (id === version?.id) keepSnap(now, got, how);
          // Pressed again meanwhile, or another page asked for: not this one.
          if (pressedAgain || now !== history || at !== asked || id !== version?.id) continue;
          known = new Map([...known, ...got.bars.map((b) => [b.id, b] as const)]);
          preview = got;
        } while (pressedAgain);
      } catch (e) { if (!(e instanceof ApiError && e.status === 409)) error = (e as Error).message; }
      finally { drawing = false; }
    })();
  }

  /** After the next frame is on the screen (or 50 ms, where none comes). */
  const painted = () => new Promise<void>((done) => {
    const t = setTimeout(done, 50);
    requestAnimationFrame(() => setTimeout(() => { clearTimeout(t); done(); }, 0));
  });
  /** Do a step, and select: what it wrote, or (`keep`) what was selected. */
  async function act(step: Op[], how: { keep?: boolean; then?: (got: Preview) => void } = {}): Promise<boolean> {
    if (!step.length) return false;
    note = "";
    history = push(history, step);
    const undone = sheet?.foretell(step);
    // What is drawn ahead is put on the screen before anything else is done:
    // the answer to a press coming back first, and worked through, held its
    // frame back to 100-150 ms with the processor slowed six times.
    await painted();
    // The page is drawn by the other worker at the same time as the bars are
    // told; where the page has to come first it is asked for again, and is
    // then drawn already (`desk.Desk.drawn` keeps it).
    if (version && desk.ready(version.id)) drawSoon();
    const quick = await quickly();
    const got = quick === false ? null : quick ?? await refresh(null, true);
    if (!got) { undone?.(); return false; }
    if (how.then) how.then(got);
    else if (!how.keep) {
      range = null; sign = null;
      ids = got.select; anchor = ids[0] ?? null;
    } else sign = null;
    if (!range) ids = ids.filter((id) => findEvent(all, id));
    await settle();
    return true;
  }
  async function settle() { await tick(); if (barAt) sheet?.show(barAt.measure); }

  async function stepBack() {
    if (!history.done.length) return;
    history = undo(history); note = "";
    if (fromSnap()) { mend(); return; }
    const at = barAt;
    await refresh(at ? { focus: { part: at.p, measure: at.measure } } : { page: preview?.page ?? 1 }, true);
    mend();
  }
  async function stepAgain() {
    if (!history.undone.length) return;
    history = redo(history); note = "";
    const got = fromSnap() ?? await refresh(null, true);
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

  async function save() {
    if (!version || !piece || !ops.length || saving) return;
    saving = true; error = "";
    try {
      const made = await api.post<{ version: string; flags: unknown[]; bars: number }>(`/api/versions/${version.id}/edits`, { ops });
      saveDraft(localStorage, version.id, emptyHistory());
      await desk.saved(version.id, ops, made.version);
      const keep = preview?.page ?? 1;
      history = emptyHistory();
      snaps.clear();
      version = await api.get<Version>(`/api/versions/${made.version}`);
      piece = { ...piece, current_version_id: made.version };
      if (back) { leave(); return; }             // came to put this right, and it is
      await refresh({ page: keep }, true);
      mend();
      if (scanCount) boxes = await api.get<ScanBoxes>(`/api/versions/${made.version}/bars`).catch(() => ({}));
      note = `Saved. The version before is kept.${made.flags.length ? ` ${made.flags.length} edited ${made.flags.length === 1 ? "bar does" : "bars do"} not add up and ${made.flags.length === 1 ? "is" : "are"} listed as doubts.` : ""}`;
    } catch (e) { error = (e as Error).message; }
    finally { saving = false; }
  }

  async function turnTo(page: number) {
    if (!preview || page < 1 || page > preview.pages || page === preview.page) return;
    await refresh({ page });
  }
  // Opened from a doubt or while proofreading: back to that.
  const back = /^(review|proof)\//.test(before()) ? before() : null;
  /** Back to the page as it is played from, at the same place. */
  function leave() {
    if (preview && bars.length) {
      saveBookmark(pieceId, { surface: "score", page: preview.page, bar: barAt?.measure ?? Math.min(...bars.map((b) => b.measure)), hidden: loadBookmark(pieceId)?.hidden ?? [] });
    }
    if (back) go(back); else if (onleave) onleave(); else go(`piece/${pieceId}/play`);
  }

  /** The bars of a selection that have not been seen since the last edit. */
  async function ensure(of: Range | null) {
    if (!of || !version) return;
    for (let m = of.measure; m <= of.last; m++) {
      if (all.some((b) => b.measure === m)) continue;
      const got = await desk.post<Preview>(version.id, "preview", { ops: flat(history), view, focus: { part: 0, measure: m } });
      known = new Map([...known, ...got.bars.map((b) => [b.id, b] as const)]);
    }
  }

  async function showScan(page: number) {
    if (!piece || page < 1 || page > scanCount) return;
    try {
      scanPage = page;
      const url = await scans?.page(page);
      if (url && scanPage === page) scanUrl = url;
    } catch (e) { note = (e as Error).message; }
  }
  // The scan follows the bar being worked on.
  const there = $derived(bar && bar.was !== null ? onScan(boxes, bar.part, bar.was) : null);
  const scanMark = $derived(there && there.page === scanPage ? there.box : null);
  $effect(() => {
    const page = there?.page ?? (barAt && preview ? preview.scan_pages[barAt.measure] : null), marked = !!there;
    // Only when the bar changes: turning the scan's pages by hand must stick.
    if (page) untrack(async () => { if (page !== scanPage) await showScan(page); if (marked) { await tick(); scanPane?.showMark(); } });
  });

  // ------------------------------------------------------------- listening

  let listen: ReturnType<typeof Listen> | undefined = $state();
  let heard = $state<number | null>(null);       // the bar that sounds now
  let ahead: { measure: number; got: Promise<Preview> } | null = null;

  /** The page goes along with the music; the next one is drawn before it is needed. */
  function playing(measure: number | null) {
    heard = measure;
    if (measure === null || !preview || !version) { ahead = null; return; }
    if (bars.some((b) => b.measure === measure)) {
      tick().then(() => sheet?.show(measure));
      if (measure + 1 === preview.through && measure + 1 < preview.measures && ahead?.measure !== measure + 1) ahead = { measure: measure + 1, got: drawnAt(measure + 1) };
      return;
    }
    const got = ahead?.measure === measure ? ahead.got : drawnAt(measure), of = history;
    ahead = null;
    got.then(async (page) => {
      if (heard === null || history !== of || bars.some((b) => b.measure === heard)) return;
      known = new Map([...known, ...page.bars.map((b) => [b.id, b] as const)]);
      preview = page;
      await tick();
      if (heard !== null) sheet?.show(heard);
    }, () => {});
  }
  const drawnAt = (measure: number) => {
    const got = desk.post<Preview>(version!.id, "preview", { ops: flat(history), view, focus: { part: 0, measure } });
    got.catch(() => {});
    return got;
  };
  // Another bar taken while it plays: on from there.
  $effect(() => { const to = barAt?.measure; if (to !== undefined) untrack(() => listen?.seek(to)); });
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

  function tapped(tap: Tap) {
    menu = false;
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
    if (tap.sign && !tap.note) { ids = []; range = null; sign = tap.sign; return; }
    if (tap.note) {
      const ev = findEvent(all, tap.note)?.ev;
      if (ev?.whole_bar && where) pickRange(barHere());
      else pick([tap.note]);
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
    if (!bars.some((b) => b.measure === measure)) await refresh({ focus: { part: p, measure } });
    const top = row ?? rowOf(rows, p, 1);
    if (write) { clear(); cursor = { row: top, measure, at: ZERO }; } else pickRange(barsRange(top, top, measure, measure));
    await settle();
  }

  async function pickDoubt(d: Doubt) {
    if (!preview) return;
    const at = draftIndex(preview.origins, barOf(d));
    if (d.measure === null) note = "This doubt is about the whole page or piece, not one bar.";
    if (at === null) {
      note = d.measure === null ? note : "The bar this doubt was about has been taken out in these edits.";
      if (d.page) showScan(d.page);
      return;
    }
    if (d.measure !== null) note = "";
    if (compact && side !== "scan") side = null;   // the bar is under the list it was picked from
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
  function put(b: Bar, staff: number, at: Frac, pitch: { step: string; octave: number } | null) {
    const { type, dots, layer, cue } = palette;
    // On a drum staff a cymbal's place gets a cross where no head is chosen.
    const head = pitch ? headAt(b, staff, positionOf(pitch.step, pitch.octave), palette.head) : "normal";
    const what = pitch ? { ...pitch, ...(head === "normal" ? {} : { head }) } : { rest: true };
    return act([{ op: "write", ...beside(b), staff, layer, onset: str(at), type, dots, ...what, ...(cue ? { cue } : {}) }], {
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
    const ops = picked.filter((e) => !e.rest && e.position !== null).flatMap((ev) => {
      const b = findEvent(all, ev.id)!.bar;
      if (staffKind(b, ev.staff) !== "drums") return [];
      const here = overBottom(b, ev.staff, ev.position!), was = KIT.find((k) => k.at === here)?.head ?? "normal", now = KIT.find((k) => k.at === at)!.head;
      return [...(here !== at ? [{ op: "move", ...beside(b), notes: [ev.i], steps: at - here }] : []),
        ...(ev.head === was && now !== ev.head ? [{ op: "head", ...beside(b), notes: [ev.i], head: now }] : [])];
    });
    return ops.length ? act(ops, { keep: true }) : undefined;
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
    });
  }

  /** The other way to write, for a bar that was misread: the note goes in
   *  after the one it is put behind, and the bar is as long as that makes it. */
  function placeBetween(tap: Tap) {
    const { bar: b, staff } = tap.where!, position = drumPlace(b, staff, tap.where!.position), pitch = pitchOf(position);
    const voiceOf = picked.find((e) => findEvent([b], e.id))?.voice ?? b.events.find((e) => e.staff === staff)?.voice ?? "1";
    const heads = b.events.filter((e) => e.staff === staff && e.voice === voiceOf && !e.chord && !e.grace)
      .map((e) => { const r = tap.drawn.heads.get(e.id); return r ? { i: e.i, x: r.x + r.w / 2, w: r.w } : null; }).filter((h) => !!h);
    const spot = placeAt(tap.x, heads, Math.max(9, (heads[0]?.w ?? 12) * 0.75));
    const { type, dots, rest } = palette;
    queue(() => {
      if ("on" in spot) {
        const ev = b.events[spot.on];
        if (ev.whole_bar) return act([{ op: "insert", ...beside(b), after: ev.i, type, dots, rest, ...pitch }]);
        if (ev.rest) return rest ? undefined : act([{ op: "note", ...beside(b), notes: [ev.i], ...pitch }]);
        if (rest) return;
        const same = b.events.slice(ev.i, chordEnd(b, ev.i) + 1).find((e) => e.position === position);
        return same ? pick([same.id]) : act([{ op: "insert", ...beside(b), after: ev.i, chord: true, ...pitch }]);
      }
      return act([{ op: "insert", ...beside(b), after: spot.after < 0 ? -1 : chordEnd(b, spot.after), type, dots, rest, voice: voiceOf, ...pitch }]);
    });
  }

  function letter(step: string, chord: boolean): unknown {
    const last = picked[picked.length - 1], of = last ? findEvent(all, last.id)!.bar : bar;
    const near = last?.position ?? (of ? (of.tops[String(rows[cursor?.row ?? 0]?.staff ?? 1)] ?? 38) - 4 : 34);
    const pitch = nearest(step, near);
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
    if (!find()) await refresh({ focus: { part: rows[row]?.p ?? 0, measure } });
    const b = find();
    if (b) await work(b, rows[row].staff, at);
  }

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
  /** Which bar of a rest to write in: it is opened there, and what is before
   *  and after it stays a rest. */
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
          else { there(); if (!bars.some((b) => b.measure === from)) await refresh({ focus: { part: rows[row]?.p ?? 0, measure: from } }); await settle(); }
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
    const list = pickedIds.map((id) => findEvent(all, id)!).filter((f) => rowOf(rows, f.bar.p, f.ev.staff) === row && !f.ev.chord)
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
    palette = { ...palette, type: type ?? palette.type, dots: dots ?? (full ? 0 : palette.dots) };
    if (!pickedIds.length || (write && full)) return;
    const fields = { ...(type ? { type } : {}), ...(dots !== null ? { dots } : full ? { dots: 0 } : {}) };
    if (!full) return on("duration", fields);
    await ensure(range);
    // From the last to the first, so that what one lets go of is not counted
    // among the next one's notes.
    const list = pickedIds.map((id) => findEvent(all, id)!).filter((f) => !f.ev.chord && !f.ev.grace).reverse();
    const held = stretch, apart = loose, places = list.map(({ bar: b, ev }) => ({ measure: b.measure, p: b.p, ev }));
    return act(list.map(({ bar: b, ev }) => ({ op: "length", ...beside(b), note: ev.i, ...fields })), {
      then: (got) => {
        sign = null;
        if (apart) { range = null; ids = again(got, places); }
        else if (held && list.length > 1) { range = held; ids = []; } else { range = null; ids = got.select; }
      } });
  }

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
    // One note of a chord goes; a note that stood alone leaves a rest.
    const found = ids.map((id) => findEvent(all, id)!);
    const chordOf = (b: Bar, i: number) => { let a = i; while (b.events[a].chord) a -= 1; return b.events.slice(a, chordEnd(b, a) + 1).map((e) => e.id); };
    const alone = found.filter(({ bar: b, ev }) => !ev.grace && !ev.rest && chordOf(b, ev.i).every((id) => ids.includes(id))).map((f) => f.ev.id);
    const part = found.filter(({ ev }) => !ev.rest && !alone.includes(ev.id)).map((f) => f.ev.id);
    const steps = [...noteOps(all, alone, "rest"), ...noteOps(all, part, "delete")];
    if (!steps.length) { note = "It is a rest already. Whole bars are taken out with Remove bars."; return; }
    return act(steps);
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
      const said = held.what === "text" ? b?.texts[held.said.i] : undefined, now = held.what === "sign" ? b?.signs[held.sign.i] : undefined;
      sign = held.what === "text" ? (said ? { ...held, said } : null) : now ? { ...held, sign: now } : null;
    } });
  }

  async function copy(cut = false) {
    if (!version || !stretch || !piece) return;
    const of = stretch, n = of.last - of.measure + 1, apart = loose,
      said = apart ? `${ids.length} note${ids.length === 1 ? "" : "s"}` : wholeBars(of) ? `${n} bar${n === 1 ? "" : "s"}` : "a passage";
    const passage = await desk.post<Passage>(version.id, "copy", { ops: flat(history), range: { ...rangeFields(of, rows), ...(apart ? { only: ids } : {}) } });
    clip = { passage, from: piece.title, said };
    keepClip(clip);
    if (cut && apart) await remove();
    else if (cut) await act([{ op: "clear", ...rangeFields(of, rows) }], { keep: true });
    note = cut ? `Cut ${said}. It can be pasted here or in another piece.` : `Copied ${said}. It can be pasted here or in another piece.`;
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
      const first = at.measure + (as === "after" ? 1 : 0), bottom = Math.min(at.row + held.staves.length - 1, rows.length - 1);
      ids = []; sign = null;
      if (as || (held.whole && at.at[0] === 0)) range = barsRange(at.row, bottom, first, Math.min(first + held.bars.length - 1, got.measures - 1));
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
    menu = false;
    if (!preview) return;
    switch (cmd.do) {
      // these ask the server nothing, and need not wait for it
      case "escape": if (question) question = null; else if (extending || gathering) extending = gathering = false; else if (write) write = false; else clear(); return;
      case "write": gathering = false; if (write) write = false; else start(); return;
      case "extend": extending = !extending; gathering = false; return;
      case "gather": gathering = !gathering; extending = false; write = false; return;
      case "voice": palette = { ...palette, layer: cmd.layer }; if (!write) start(); return;
      case "play": listen?.toggle(); return;
      case "full": full = !full; remember(`sheeets.full.${pieceId}`, full ? "1" : "0"); return;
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
    queue(() => carryOut(cmd));
  }

  async function carryOut(cmd: Command): Promise<unknown> {
    const none = !pickedIds.length, heard = picked.filter((e) => !e.rest);
    switch (cmd.do) {
      case "undo": return stepBack();
      case "redo": return stepAgain();
      case "save": return save();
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
        return pick([to]);
      }
      case "move": {
        if (none) return;
        if (range) return act([{ op: "transpose", ...rangeFields(range, rows), steps: cmd.steps }], { keep: true });
        await ensure(range);
        // Up and down a drum staff go from drum to drum.
        const sounding = picked.filter((e) => !e.rest);
        return sounding.length ? act(moveOps(sounding, cmd.steps), { keep: true }) : undefined;
      }
      case "transpose": return stretch ? act([{ op: "transpose", ...rangeFields(stretch, rows), ...(loose ? { only: ids } : {}), ...(cmd.steps ? { steps: cmd.steps } : { semitones: cmd.semitones }) }], { keep: true }) : undefined;
      case "length": return setLength(cmd.type, null);
      case "dot": return setLength(null, ((none || (write && full) ? palette.dots : (shared(picked, "dots") as number | undefined) ?? 0) + 1) % 3);
      case "rest":
        if (none || (write && full)) { palette = { ...palette, rest: !palette.rest }; return; }
        if (!heard.length) return;
        return range ? act([{ op: "clear", ...rangeFields(range, rows) }], { keep: true }) : on("rest", {}, true);
      case "cue":
        if (none || (write && full)) { palette = { ...palette, cue: !palette.cue }; return; }
        return heard.length ? on("cue", { on: !heard.every((e) => e.cue) }, true) : undefined;
      case "drum": return drumsTo(cmd.at!);
      case "delete": return remove();
      case "tie": return none ? undefined : on("tie", { on: !heard.every((e) => e.tie_start) }, true);
      case "fermata": return none ? undefined : on("fermata", { on: !picked.every((e) => e.fermata) });
      case "roll": {
        const strokes = cmd.strokes ?? (((shared(heard, "tremolo") as number | undefined) ?? 0) + 1) % 4;
        return none ? undefined : on("tremolo", { strokes: cmd.strokes && heard.every((e) => e.tremolo === strokes) ? 0 : strokes }, true);
      }
      case "head": {
        const now = none || (write && full) ? palette.head : shared(heard, "head"), head = now === cmd.head ? "normal" : cmd.head;
        palette = { ...palette, head };
        return none || (write && full) ? undefined : on("head", { head }, true);
      }
      case "accidental": return none ? undefined : on("accidental", { alter: cmd.alter }, true);
      case "tuplet": return tuplet(cmd.actual);
      case "letter": return letter(cmd.step, cmd.chord);
      case "grace": {
        const at = picked.find((e) => !e.grace), of = at && findEvent(all, at.id)!.bar;
        if (!at || !of) return;
        return act([{ op: "grace", ...beside(of), note: at.i, ...pitchOf(at.position ?? (of.tops[String(at.staff)] ?? 38) - 4), type: cmd.slash ? "eighth" : "16th", slash: cmd.slash }]);
      }
      case "mark": return none ? undefined : on("mark", { mark: cmd.mark, on: !heard.every((e) => e.marks.includes(cmd.mark)) }, true);
      case "sticking": return none ? undefined : on("sticking", { text: cmd.text }, true);
      case "curve": {
        const at = await ends();
        if (!at) return;
        const { first, last } = at;
        if (first.ev.id !== last.ev.id) return overNotes("slur", { kind: cmd.kind });
        const has = cmd.kind === "slur" ? first.ev.slur_start || first.ev.slur_stop : first.ev.gliss;
        if (has) return act([{ op: "slur", kind: cmd.kind, ...beside(first.bar), note: first.ev.i, on: false }], { keep: true });
        // One note: to the next one.
        const from = first.bar.events[chordEnd(first.bar, first.ev.i)].id, next = neighbour(all, from, 1), to = findEvent(all, next);
        if (!to || next === from) { note = "There is no note after this one to go to."; return; }
        return act([{ op: "slur", kind: cmd.kind, ...beside(first.bar), note: first.ev.i, to_measure: to.bar.measure, to_note: to.ev.i }], { keep: true });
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
        const first = stretch?.measure ?? bar.measure, last = stretch?.last ?? bar.measure;
        return act([{ op: "simile", part: bar.part, measure: first, ...(last > first ? { to_measure: last } : {}) }], { keep: true });
      }
      case "single-rests": return bar ? act([{ op: "multi-rest", measure: bar.measure, on: false }], { keep: true }) : undefined;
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
        if (!all.some((x) => x.measure === b.measure - 1)) await refresh({ focus: { part: b.p, measure: b.measure - 1 } });
        const last = all.find((x) => x.p === b.p && x.measure === b.measure - 1);
        cursor = { row, measure: b.measure - 1, at: (last && stops(last).pop()) ?? ZERO };
      }
      if (!bars.some((x) => x.measure === cursor!.measure)) await refresh({ focus: { part: b.p, measure: cursor!.measure } });
      await settle();
    });
  }

  function tuplet(actual: number): unknown {
    if (full && write && cursor) {
      // The chosen length at the writing place, divided.
      return atCursor(async (b, staff, at) => {
        if (await act([{ op: "write", ...beside(b), staff, layer: palette.layer, onset: str(at), type: palette.type, dots: palette.dots, rest: true }])) await divide(actual);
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
      const first = got.select[0] ? findEvent(got.bars, got.select[0]) : null;
      range = null; ids = got.select;
      if (!first) return;
      if (first.ev.type) palette = { ...palette, type: first.ev.type, dots: first.ev.dots };
      // On to the first rest in it: a note that was divided is its first.
      const at = parse(first.ev.onset);
      cursor = { row: rowOf(rows, first.bar.p, first.ev.staff), measure: first.bar.measure, at: first.ev.rest ? at : add(at, parse(first.ev.length)) };
      if (write) ids = [];
    } });
  }

  // ------------------------------------------------------------- questions

  const count = (text: string): number | null => (/^\d+$/.test(text.trim()) ? Number(text) : null);
  const ANY_CLEF: [string, string][] = [["G/2/0", "Treble"], ["F/4/0", "Bass"], ["percussion/0/0", "Percussion"], ["C/3/0", "Alto"], ["C/4/0", "Tenor"],
    ["G/2/-1", "Treble, an octave lower"], ["G/2/1", "Treble, an octave higher"], ["F/4/-1", "Bass, an octave lower"]];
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
        if (text.trim()) answer(() => act([{ op: "text", part: score ? preview!.parts[0] : b.part, measure: here, text: text.trim(), kind: what, ...(instrument ? { instrument } : {}), placement: placement ?? "above", ...(lone && !score ? { note: lone.i } : {}) }], { keep: true }));
      },
    };
  }

  function ask(what: Asking): void {
    if (what === "lyric" || what === "chord" || what === "sticking") return askAtNotes(what);
    const b = bar;
    if (!b) { note = "Select a bar first."; return; }
    const here = stretch?.measure ?? b.measure, last = stretch?.last ?? here, keep = { keep: true }, name = barName(here);
    const showing = (first: number, n: number) => { ids = []; sign = null; range = barsRange(stretch?.top ?? 0, stretch?.top ?? 0, first, first + n - 1); };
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
            ...(preview!.parts.length > 1 ? [{ name: "who", label: "Where", value: "all", options: [["all", "Every instrument"], ["one", preview!.names[b.p] || "This instrument"]] as [string, string][] }] : [])],
          go: (v) => answer(() => act([{ op: "key", measure: here, fifths: Number(v.fifths), ...(v.who === "one" ? { part: b.part } : {}) }], keep)) };
        return;
      case "clef": {
        const staff = rows[stretch?.top ?? cursor?.row ?? 0]?.staff ?? 1, now = b.clefs[String(staff)];
        const is = now ? `${now[0]}/${now[0] === "percussion" ? 0 : now[1]}/${now[2]}` : "G/2/0";
        question = { title: "Clef", done: `Write from bar ${name} on`,
          fields: [{ name: "clef", label: "Clef", value: ANY_CLEF.some(([v]) => v === is) ? is : "G/2/0", options: ANY_CLEF },
            { name: "keep", label: "The notes after it", value: full ? "pitches" : "positions", options: [["pitches", "Keep their pitch"], ["positions", "Stay on their lines (the clef was misread)"]] }],
          go: (v) => answer(() => {
            const [sign, line, shift] = v.clef.split("/");
            return act([{ op: "clef", part: b.part, staff, measure: here, sign, ...(Number(line) ? { line: Number(line) } : {}), octave_change: Number(shift), keep: v.keep }], keep);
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
            { name: "where", label: "Where", value: "after", options: [["after", `After bar ${barName(last)}`], ["before", `Before bar ${name}`], ["end", "At the end of the piece"]] }],
          go: (v) => {
            const n = count(v.count), at = v.where === "end" ? preview!.measures - 1 : v.where === "after" ? last : here, where = v.where === "before" ? "before" : "after";
            if (n && n <= 500) answer(() => act(Array.from({ length: n }, () => ({ op: "insert-bar", measure: at, where })), { then: () => showing(where === "before" ? at : at + 1, n) }));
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
        const set = (on: boolean, times = 2) => act([{ op: "barline", measure: last, kind: "repeat-end", on, times }], keep);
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

  function keyed(event: KeyboardEvent) {
    if ((event.target as HTMLElement).closest("input, select, textarea") || !preview) return;
    const cmd = keyAction(event);
    if (!cmd) return;
    event.preventDefault();
    run(cmd);
  }

  // ------------------------------------------------------------ what is on

  const ALTERS: Record<string, string> = { flat: "flat", natural: "natural", sharp: "sharp", "flat-flat": "double-flat", "double-sharp": "double-sharp" };
  const pressed = $derived.by(() => {
    const out = new Set<string>(), heard = picked.filter((e) => !e.rest), showing = picked.length > 0 && !(write && full);
    const type = showing ? shared(picked, "type") : palette.type, dots = showing ? shared(picked, "dots") : palette.dots;
    if (type) out.add(type);
    if (dots) out.add("dot");
    if (showing ? picked.every((e) => e.rest) : palette.rest) out.add("rest");
    if (showing ? heard.length > 0 && heard.every((e) => e.cue) : palette.cue) out.add("cue");
    const head = heard.length && !(write && full) ? shared(heard, "head") : palette.head;
    if (head) out.add(head === "inverted triangle" ? "head-inverted" : `head-${head}`);
    if (write) out.add(`voice-${palette.layer}`);
    if (write) out.add(palette.drum === null ? "drum-any" : `drum-${palette.drum}`);
    if (heard.length) {
      if (heard.every((e) => e.tie_start)) out.add("tie");
      const roll = shared(heard, "tremolo"), alter = shared(heard, "accidental"), stick = shared(heard, "sticking");
      if (roll) out.add(`roll-${roll}`);
      if (alter && ALTERS[alter]) out.add(ALTERS[alter]);
      if (stick) out.add(`stick-${stick}`);
      for (const name of heard[0].marks) if (heard.every((e) => e.marks.includes(name))) out.add(name);
      if (heard.some((e) => e.slur_start || e.slur_stop)) out.add("slur");
    }
    if (picked.length && picked.every((e) => e.fermata)) out.add("fermata");
    const tuple = picked.length ? shared(picked, "tuplet") : null;
    if (tuple) out.add(`tuplet-${tuple[0]}`);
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
    if (write) return full ? "Tap the staff, or type A to G" : "Tap between the notes to put one in";
    if (range) return range.measure === range.last ? `${wholeBars(range) ? "Bar" : "In bar"} ${barName(range.measure)}` : `Bars ${barName(range.measure)} to ${barName(range.last)}`;
    if (picked.length === 1) return `${picked[0].rest ? "A rest" : picked[0].spelled.replace(/^x:/, "Line ")} in bar ${barName(barAt?.measure ?? 0)}`;
    if (picked.length) return `${picked.length} notes`;
    return "Tap a note, a sign or a bar. Drag over the music for more.";
  });
  const surround = $derived(surroundOf(values) ?? "var(--backdrop)");
  /** The tab of tools for what is selected, while selecting. */
  const follow = $derived(write ? null : tabFor({ sign: sign ? { what: sign.what, kind: sign.what === "sign" ? sign.sign.kind : sign.said.kind } : null,
    notes: ids.length, bars: !!range && wholeBars(range), passage: !!range }));
  /** A single note shows no box and no handles: there is nothing to drag
   *  them to (the owner, 2026-12-05). */
  const shownRange = $derived(range ?? (write || loose || ids.length <= 1 ? null : stretch));

  // What the measuring run (`measure.svelte.ts`) may ask of the editor; each
  // resolves once the change is on the screen: a note or an undo when the page
  // drawn for it is shown (`data-drawn` counts them).
  const drawnNow = () => Number(document.querySelector<HTMLElement>(".editor .paper[data-drawn]")?.dataset.drawn ?? 0);
  const viewerShown = () => !!document.querySelector(".piece[data-piece-mode='play'] .spot.seen .page:not([data-drawn='0']), .piece[data-piece-mode='play'] .spot.seen .paper canvas");
  let probed = 0;
  async function landed(change: () => Promise<unknown>, what: string) {
    // Counted once what was queued before it has been drawn.
    let was = 0;
    if ((await queue(() => { was = drawnNow(); return change(); })) === false) throw new Error(`${what} could not be made.`);
    await until(() => drawnNow() !== was, what);
  }
  // Read while the editor is here: a prop read after it has gone is its default.
  const measured = untrack(() => pieceId);
  $effect(() => offer({
    open: async () => { go(`piece/${measured}/edit`); await until(() => drawnNow() > 0, "The editor's page"); },
    write: () => landed(() => {
      const first = bars.filter((b) => b.p === 0);
      return put(first[probed++ % first.length], 1, ZERO, { step: "G", octave: 4 });
    }, "A note"),
    undo: () => landed(stepBack, "An undo"),
    mode: async (to) => { if (to === "play") { if (onleave) onleave(); else go(`piece/${measured}/play`); await until(viewerShown, "The first page"); } },
    noop: async () => {},
  }));
</script>

<svelte:window bind:innerWidth={wide} onkeydown={keyed} onfocus={() => (clip = clipNow())} />

<div class="editor" data-page={preview?.page} data-writing={write} data-busy={busy || drawing}>
  <header class="bar">
    <button class="vbtn" onclick={leave} title="Close: back to the page as it is played. Unsaved changes are kept on this device." aria-label="Close the editor"><ArrowLeft size={22} strokeWidth={1.75} /></button>
    <div class="names">
      <div class="title">{piece?.title ?? ""}</div>
      <div class="sub">
        {#if line?.warn && bar}<span class="warn">Bar {barName(bar.measure)}: {line.text}</span>
        {:else if flags.length}<span class="warn" title={flags.map(flagLine).join("\n")}>{flags.length} {flags.length === 1 ? "bar does" : "bars do"} not add up</span>
        {:else if ops.length}{history.done.length} unsaved {history.done.length === 1 ? "change" : "changes"}
        {:else if version}Version made {relative(version.created)}{/if}
      </div>
    </div>
    <!-- What a tap on the music does: always in sight, one tap either way. -->
    <div class="seg big mode" role="group" aria-label="What a tap on the music does" data-mode-switch>
      <button class:on={!write} aria-pressed={!write} data-mode="select" onclick={() => write && run({ do: "write" })} title="Select: tap a note, a sign or a bar; hold and drag for a stretch of music" aria-label="Select"><MousePointer2 size={18} strokeWidth={1.75} /><span>Select</span></button>
      <button class:on={write} aria-pressed={write} data-mode="write" onclick={() => !write && run({ do: "write" })} title="Write: tap the staff where the note goes (N)" aria-label="Write"><Pencil size={18} strokeWidth={1.75} /><span>Write</span></button>
    </div>
    {#if roomy}<Modes {pieceId} now="edit" scanned={scanCount > 0} /><span class="sep"></span>{/if}
    <button class="vbtn" disabled={!history.done.length} onclick={() => run({ do: "undo" })} title="Undo (Ctrl+Z)" aria-label="Undo"><Undo2 size={21} strokeWidth={1.75} /></button>
    <button class="vbtn" disabled={!history.undone.length} onclick={() => run({ do: "redo" })} title="Redo (Ctrl+Y)" aria-label="Redo"><Redo2 size={21} strokeWidth={1.75} /></button>
    <span class="sep"></span>
    <button class="vbtn spare" disabled={!stretch} onclick={() => run({ do: "copy" })} title="Copy what is selected (Ctrl+C)" aria-label="Copy"><Copy size={20} strokeWidth={1.75} /></button>
    <button class="vbtn roomy" disabled={!stretch} onclick={() => run({ do: "cut" })} title="Cut (Ctrl+X)" aria-label="Cut"><Scissors size={20} strokeWidth={1.75} /></button>
    <button class="vbtn spare" disabled={!can.kept} onclick={() => run({ do: "paste" })} title={clip ? `Paste ${clip.said} from ${clip.from} over the music here (Ctrl+V)` : "Nothing has been copied yet"} aria-label="Paste"><ClipboardPaste size={20} strokeWidth={1.75} /></button>
    <button class="vbtn spare-narrow" disabled={!can.range} onclick={() => run({ do: "delete" })} title="Empty what is selected; a sign is taken out (Delete)" aria-label="Delete"><Trash2 size={20} strokeWidth={1.75} /></button>
    <span class="sep"></span>
    {#if !compact}
      <div class="seg big" role="group" aria-label="Beside the music">
        {#each Object.entries(SIDES) as [which, name] (which)}
          <button class:on={side === which} aria-pressed={side === which} data-side-button={which} onclick={() => (side = side === which ? null : which as Side)}>{name}</button>
        {/each}
      </div>
    {/if}
    {#if !roomy}
      <button class="vbtn" class:on={menu || (compact && !!side)} onclick={() => (menu = !menu)} title="The scan, this bar, the piece, the doubts; playing and proofreading" aria-label="More" data-more><MoreHorizontal size={22} strokeWidth={1.75} /></button>
    {/if}
    <button class="vbtn solid" disabled={!ops.length || saving} onclick={() => run({ do: "save" })} title={`Save these changes as a new version${back ? " and go back" : ""}; the version before is kept (Ctrl+S)`}><Save size={18} strokeWidth={1.75} /><span class="word">{saving ? "Saving…" : "Save"}</span></button>
    {#if menu}
      <div class="menu">
        {#if !roomy}<Modes {pieceId} now="edit" scanned={scanCount > 0} />{/if}
        {#each compact ? Object.entries(SIDES) : [] as [which, name] (which)}
          <button class:on={side === which} data-side-button={which} onclick={() => { side = side === which ? null : which as Side; menu = false; }}>{name}
            {#if which === "doubts" && version?.doubts.length}<span class="figure">{version.doubts.length}</span>{:else if which === "changes" && preview?.said.length}<span class="figure">{preview.said.length}</span>{/if}</button>
        {/each}
      </div>
    {/if}
  </header>

  <div class="middle" class:compact data-side={side ?? ""}>
    {#if side && version && preview}
      <section class="side" class:float={compact && side !== "scan"}>
        {#if side !== "scan" || !scanCount}<div class="side-head">
          <span class="eyebrow">{SIDES[side]}</span>
          <button class="btn ghost shut" onclick={() => (side = null)} title="Close" aria-label={`Close ${SIDES[side]}`}><X size={18} strokeWidth={1.5} /></button>
        </div>{/if}
        {#if side === "scan"}
          {#if scanCount}
            <ScanPane bind:this={scanPane} url={scanUrl} page={scanPage} count={scanCount} onpage={showScan}>
              {#snippet tools()}<button class="btn ghost" onclick={() => (side = null)} title="Close" aria-label="Close Scan"><X size={18} strokeWidth={1.5} /></button>{/snippet}
              {#snippet over()}
                {#if scanMark}<div class="mark" data-mark style:left={`${scanMark[0] * 100}%`} style:top={`${scanMark[1] * 100}%`}
                  style:width={`${(scanMark[2] - scanMark[0]) * 100}%`} style:height={`${(scanMark[3] - scanMark[1]) * 100}%`}></div>{/if}
              {/snippet}
            </ScanPane>
          {:else}<p class="empty">This piece has no scan.</p>{/if}
        {:else if side === "bar"}
          <div class="rows pad">
            {#if bar && line}
              <div class="bar-title">Bar {bar.number ?? bar.measure + 1}<span class="dim"> · {preview.names[bar.p] || bar.part}</span>{#if bar.edited}<span class="badge">Edited</span>{/if}{#if bar.was === null}<span class="badge">New</span>{/if}</div>
              <p class="fact" class:warn={line.warn}>{line.text}</p>
              {#if bar.voices.length > 1}
                <p class="fact dim">{#each bar.voices as v, k}{k ? " · " : ""}voice {v.voice}: {v.length} quarter notes{/each}</p>
              {/if}
              {#if line.warn}<p class="fact dim">It is kept as it is. Nothing is filled in or trimmed for you.</p>{/if}
              {#if scanCount}<BarFeedback versionId={version.id} part={bar.part} measure={bar.was} number={String(bar.number ?? "")} heading={false} />{/if}
              <EditorTexts {bar} measures={preview.measures} note={picked.length === 1 && findEvent([bar], pickedIds[0]) ? picked[0].i : null} onact={textAct} />
              <div class="eyebrow group">Bars</div>
              <div class="tools">
                <button class="btn outline" onclick={() => queue(() => barOp("insert-bar", { where: "before" }))}><Plus size={16} strokeWidth={1.5} />Empty bar before</button>
                <button class="btn outline" onclick={() => queue(() => barOp("insert-bar", { where: "after" }))}><Plus size={16} strokeWidth={1.5} />Empty bar after</button>
                <button class="btn outline" onclick={() => queue(() => barOp("duplicate-bar"))}><Copy size={16} strokeWidth={1.5} />Write this bar again</button>
                <button class="btn danger" onclick={() => run({ do: "bars-out" })}><Trash2 size={16} strokeWidth={1.5} />Take this bar out</button>
              </div>
              <p class="fact dim">A bar goes into, or comes out of, every part at this place. The bars after it are renumbered.</p>
            {:else}
              <p class="empty">Tap a bar in the music to see it here.</p>
            {/if}
          </div>
        {:else if side === "piece"}
          <EditorPiece front={preview.front ?? null} read={version.front_matter} numbers={preview.numbers}
            bar={bar ? { measure: bar.measure, number: bar.number ?? null } : null}
            onact={(step) => queue(() => act(step, { keep: true }))} onjump={(measure) => queue(() => jump(barAt?.p ?? 0, measure))}>
            <EditorInstruments {pieceId} parts={preview.parts} names={preview.names} shorts={preview.shorts} unsaved={ops.length > 0} saved={version.id}
              onact={(step) => queue(() => { clear(); cursor = null; return act(step, { keep: true }); })} />
          </EditorPiece>
        {:else if side === "doubts"}
          <EditorDoubts doubts={version.doubts} origins={preview.origins} onpick={(d) => queue(() => pickDoubt(d))} />
        {:else}
          <div class="rows pad">
            {#each preview.said as said, k}
              <p class="change"><span class="figure">{k + 1}</span>{said[0].toUpperCase()}{said.slice(1)}.</p>
            {:else}
              <p class="empty">Nothing has been changed yet. Every change is listed here and can be undone until you save.</p>
            {/each}
          </div>
        {/if}
      </section>
    {/if}

    <div class="stage" bind:clientWidth={stageW} style:background={surround}>
      {#if preview}
        <Sheet bind:this={sheet} svg={preview.svg} {bars} {rows} through={preview.through} width={pageW} {aspect} paper={values.paper} bind:zoom
          selection={pickedIds} range={shownRange} {sign} caret={write ? cursor : null}
          short={flags.map((f) => f.measure)} doubts={doubtBars} {heard} writing={write} ontap={tapped} onrange={pickRange} {aim} {pitched} {onpitch}
          onturn={(by) => run({ do: "page", by })} />
        <div class="pages">
          <Listen bind:this={listen} from={() => barAt?.measure ?? bars[0]?.measure ?? 0} onbar={playing} onfail={(why) => (note = why)}
            load={async () => { await waiting; return desk.post<Sound>(version!.id, "sound", { ops: flat(history) }); }} />
          <span class="sep"></span>
          <button class="vbtn small" disabled={preview.page <= 1} onclick={() => run({ do: "page", by: -1 })} title="Previous page (Page Up)" aria-label="Previous page"><ChevronLeft size={20} strokeWidth={1.75} /></button>
          <span class="figure" class:busy>{preview.page} of {preview.pages}</span>
          <button class="vbtn small" disabled={preview.page >= preview.pages} onclick={() => run({ do: "page", by: 1 })} title="Next page (Page Down)" aria-label="Next page"><ChevronRight size={20} strokeWidth={1.75} /></button>
          <span class="sep"></span>
          <button class="vbtn small" disabled={zoom <= 1} onclick={() => (zoom = Math.max(1, zoom - 0.25))} title="Smaller; at its smallest it is the size it is played from" aria-label="Page smaller"><ZoomOut size={18} strokeWidth={1.75} /></button>
          <button class="vbtn small" disabled={zoom >= 4} onclick={() => (zoom = Math.min(4, zoom + 0.25))} title="Larger" aria-label="Page larger"><ZoomIn size={18} strokeWidth={1.75} /></button>
        </div>
      {:else if !error}<p class="gate">Opening…</p>{/if}
      {#if error}<p class="pill bad" role="alert">{error}</p>{:else if note}<button class="pill" onclick={() => (note = "")}>{note}</button>{/if}
    </div>
  </div>

  {#if sign}
    <div class="signs">
      <b>{sign.what === "text" ? `“${sign.said.text}”` : sign.sign.text}</b>
      {#if sign.what === "text"}<button class="btn outline" onclick={changeSign}>Change…</button>{/if}
      <button class="btn outline" onclick={() => queue(otherSide)}>{(sign.what === "text" ? sign.said.placement : sign.sign.placement) === "above" ? "Put it below" : "Put it above"}</button>
      <button class="btn danger" onclick={() => run({ do: "delete" })}><Trash2 size={16} strokeWidth={1.5} />Take it out</button>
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
  {#if preview}<Palette {write} {full} on={pressed} {can} {run} {hint} {drums} {follow} />{/if}
</div>

<style>
  .editor { position: fixed; inset: 0; z-index: 40; display: flex; flex-direction: column; background: var(--backdrop); }
  .bar { position: relative; flex: none; z-index: 14; display: flex; align-items: center; gap: 4px; background: var(--chrome); border-bottom: 1px solid var(--line); min-height: 58px;
    padding: calc(5px + var(--hole, 0px)) max(8px, env(safe-area-inset-right)) 5px max(8px, env(safe-area-inset-left)); }
  .names { flex: 1; min-width: 0; padding: 0 6px; }
  .title { color: var(--text-strong); font-size: var(--text-page); font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sub { color: var(--text-dim); font-size: var(--text-small); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .warn { color: var(--caution); }
  .vbtn { flex: none; min-width: 46px; height: 46px; padding: 0 10px; border: 1px solid transparent; border-radius: var(--r-tool); background: transparent; color: var(--text);
    display: inline-flex; align-items: center; justify-content: center; gap: 8px; font: 600 var(--text-body) var(--font-ui); cursor: pointer; }
  .vbtn:hover:not(:disabled) { background: var(--control-hover); }
  .vbtn.on { background: var(--control-active); color: var(--text-strong); border-color: var(--accent-dim); }
  .vbtn.solid, .vbtn.solid:hover:not(:disabled) { background: var(--accent); color: var(--accent-ink); padding: 0 16px; }
  .vbtn.small { min-width: 40px; height: 40px; padding: 0 6px; }
  .vbtn:disabled { opacity: .35; cursor: not-allowed; }
  .sep { width: 1px; height: 26px; background: var(--line); flex: none; margin: 0 3px; }
  .seg.big { flex: none; }
  .seg.big button { height: 38px; padding: 0 12px; font-size: var(--text-control); }
  .seg.mode { margin: 0 4px; }
  .seg.mode button { height: 44px; padding: 0 14px; display: inline-flex; align-items: center; gap: 6px; font-weight: 600; }
  .menu { position: absolute; top: calc(100% + 6px); right: 8px; z-index: 20; display: flex; flex-direction: column; min-width: 200px; padding: 6px;
    background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-modal); box-shadow: var(--shadow-float); }
  .menu button { display: flex; justify-content: space-between; min-height: 46px; align-items: center; padding: 0 12px; border: 0; border-radius: var(--r-ctl);
    background: transparent; color: var(--text); font: var(--text-body) var(--font-ui); cursor: pointer; text-align: left; }
  .menu button:hover { background: var(--control-hover); }
  .menu button.on { background: var(--control-active); color: var(--text-strong); }

  .middle { flex: 1; min-height: 0; display: flex; position: relative; }
  .stage { position: relative; flex: 1; min-width: 0; min-height: 0; }
  .side { flex: 0 0 min(400px, 36%); min-width: 0; display: flex; flex-direction: column; background: var(--chrome); border-right: 1px solid var(--line); min-height: 0; }
  .middle[data-side="scan"] .side { flex-basis: 44%; }
  .middle.compact { flex-direction: column; }
  .middle.compact .side { flex: 0 0 38%; border-right: 0; border-bottom: 1px solid var(--line); }
  .middle.compact .side.float { position: absolute; z-index: 13; top: 8px; right: 8px; width: min(440px, calc(100% - 16px)); max-height: calc(100% - 16px); background: var(--popover);
    border: 1px solid var(--line-popover); border-radius: var(--r-modal); box-shadow: var(--shadow-float); }
  .side-head { flex: none; min-height: 44px; display: flex; align-items: center; gap: var(--s2); padding: 4px var(--s3); border-bottom: 1px solid var(--line); }
  .shut { margin-left: auto; height: 36px; padding: 0 8px; }
  .side :global([data-scan]) { flex: 1; }
  .mark { position: absolute; pointer-events: none; border-radius: 3px; border: 2px solid var(--accent); background: color-mix(in oklab, var(--accent) 14%, transparent); }
  .rows { overflow: auto; flex: 1; }
  .pad { padding: var(--s3); }
  .empty { color: var(--text-dim); padding: var(--s3); margin: 0; }
  .dim { color: var(--text-dim); font-size: var(--text-small); }
  .bar-title { color: var(--text-strong); font-size: var(--text-body); font-weight: 600; display: flex; gap: 6px; align-items: center; }
  .fact { margin: 4px 0 0; font-size: var(--text-small); color: var(--text-muted); }
  .fact.warn { color: var(--caution); }
  .group { margin-top: var(--s4); margin-bottom: var(--s2); }
  .tools { display: flex; flex-wrap: wrap; gap: var(--s2); }
  .change { margin: 0; padding: 6px 0; border-bottom: 1px solid var(--line-soft); font-size: var(--text-small); display: flex; gap: var(--s2); }
  .change .figure { color: var(--text-dim); flex: 0 0 22px; }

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
  @media (max-width: 820px) { .roomy, .bar > .sep { display: none; } .title { font-size: var(--text-body); } .bar .vbtn { min-width: 42px; padding: 0 8px; } }
  @media (max-width: 640px) { .seg.mode span { display: none; } .seg.mode button { padding: 0 11px; } }
  /* (copy and paste are under Selection too) */
  @media (max-width: 520px) { .spare { display: none; } }
  @media (max-width: 430px) { .spare-narrow { display: none; } }
  @media (max-width: 480px) { .bar { gap: 0; } .bar .solid .word { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); } }
</style>
