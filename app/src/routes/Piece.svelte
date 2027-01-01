<script lang="ts">
  // One screen for a piece, or for a set list, with three modes: Play, Edit
  // and Check (the one-screen plan).  It holds the piece (`Entries`), the one
  // set of pages (`PageStack`), the stand (`Stand`), which stays mounted in
  // every mode so that Play comes back where it was, and Edit (`EditSurface`,
  // on the desk's page), kept once it is opened, and Check (`CheckLayout`
  // round the stand's pages, `Checking` for what it does), made ready while
  // Play shows.  Changing mode replaces the address and mounts nothing of the
  // page: no fetch, no redraw.  The desk's page is drawn and laid out,
  // hidden, while Play shows the stand, so that Edit only shows it.
  //
  // Check shows the stand's own pages, flat pictures, one a screen, in the
  // room between the original and the sidebar.  A bar said to be wrong is
  // corrected there: Edit's tools in that room, on the desk's page, the
  // original and the sidebar kept, until "Done" says the bar matches the
  // original (the owner, 2026-12-10, who also had the "Correct" switch in the
  // bar taken away: correcting begins at "Reading is wrong").
  import { afterFrame, following } from "../lib/after.svelte";
  import { Ahead } from "../lib/piece/ahead";
  import { flushSync, tick, untrack } from "svelte";
  import { ChevronLeft, ChevronRight } from "@lucide/svelte";
  import { api, before, desk as engine, go, replaceRoute } from "../lib/client.svelte";
  import { offer, until } from "../lib/measure.svelte";
  import { step as timed } from "../lib/timing";
  import { relative } from "../lib/time";
  import { AFTER_PRESS, whenQuiet } from "../lib/quiet";
  import { describe as describeJob, type Job } from "../lib/progress";
  import { canRescan } from "../lib/pieces";
  import { loadBookmark, saveBookmark } from "../lib/viewer";
  import { toAnswer, marksOn, type Choice } from "../lib/choices";
  import { askedOn, barsOf, type Doubt } from "../lib/doubts";
  import { draftIndex, storedBars, type Bar } from "../lib/editor";
  import { columnState, onScan, partOfStaff, type ScanBoxes } from "../lib/feedback";
  import { paperOf, paperWith, storedIn } from "../lib/piece/papers";
  import { pageOfBar, sameOf } from "../lib/piece/printed";
  import { Scans } from "../lib/pages";
  import { Checking } from "../lib/piece/checking.svelte";
  import { Editing } from "../lib/piece/editing.svelte";
  import type { Entry } from "../lib/piece/entries.svelte";
  import { forgetPictures } from "../lib/piece/pictures";
  import { forgetMarks } from "../lib/markpics";
  import { letPicturesGo, warmPictures } from "../lib/piece/flatpic";
  import { BarBoxes } from "../lib/piece/barboxes.svelte";
  import { forgetBoxes, keepBoxesFor, spannedOf, spanRect, svgBoxes, type Span, type Tone } from "../lib/piece/stack";
  import type { Piece as PieceRow, Version } from "../lib/types";
  import type { EditSession } from "../lib/piece/editsession.svelte";
  import { Entries } from "../lib/piece/entries.svelte";
  import { centreOf, deskPage, deskZoomOf, scrollFor, storedOf, type PlayPlace } from "../lib/piece/handover";
  import { modeKey, modesFor, settledMode } from "../lib/piece/modes";
  import { keepZoomForThePiece } from "../lib/pc";
  import { drawingsOf } from "../lib/piece/shared";
  import { addressOf, backToCurrent, setlistAddress, type Mode, type PieceRoute } from "../lib/piece/route";
  import Ask from "../components/edit/Ask.svelte";
  import CheckLayout, { type Hole } from "../components/piece/CheckLayout.svelte";
  import CheckSidebar from "../components/piece/CheckSidebar.svelte";
  import SaidPanel from "../components/piece/SaidPanel.svelte";
  import HistoryPanel from "../components/piece/HistoryPanel.svelte";
  import OlderVersion from "../components/piece/OlderVersion.svelte";
  import EditSurface from "../components/piece/EditSurface.svelte";
  import type { Side } from "../components/piece/EditPanels.svelte";
  import MoreMenu from "../components/piece/MoreMenu.svelte";
  import PageStack from "../components/piece/PageStack.svelte";
  import PieceBar from "../components/piece/PieceBar.svelte";
  import Stand from "../components/piece/Stand.svelte";

  let { route }: { route: PieceRoute } = $props();

  // The screen is keyed by the piece or the set list (App.svelte): what is
  // opened is fixed for its life, the mode is not.
  const opened = untrack(() => route);
  // Always the current version: an older one is played over it, on its own (`OlderVersion`).
  const entries = new Entries(api, opened.kind === "piece" ? { pieceId: opened.pieceId } : { setlistId: opened.setlistId, entry: opened.entry });
  // One edit session for each piece edited and one autosave for each piece (`editing.svelte.ts`).
  const editing = new Editing(api, entries, opened.kind === "piece" ? opened.pieceId : "");

  let stand: ReturnType<typeof Stand> | undefined = $state();
  let stack: ReturnType<typeof PageStack> | undefined = $state();
  let surface: ReturnType<typeof EditSurface> | undefined = $state();
  let deskZoom = $state(1);
  let said = $state("");
  let side = $state<Side | null>(null);
  let inset = $state<{ top: number; bottom: number } | null>(null);
  /** The page of the reading the desk shows, or will when Edit is entered. */
  let deskAt = $state(1);
  let session = $state.raw<EditSession | null>(null);
  // Check's editing switch, the music's room Check leaves, and the bar the
  // selection is in while editing there (the sidebar shows its facts).
  let checkEditing = $state(false);
  let hole = $state<Hole | null>(null);
  let editedBar = $state.raw<Bar | null>(null);

  const place = $derived<PlayPlace | null>(stand?.place() ?? null);
  // The entry on the stand, as its own state, written only when it changes.
  // Derived from `place`, every turn marked all that hangs off the entry, the
  // doubt list's rows among it, once for each path from the stand's position
  // to it (Svelte marks a derived again for every path that reaches it): on
  // the owner's piece, 605 rows, 22,931 marks a turn (counted 2026-12-08).
  let at = $state(untrack(() => place?.entry ?? 0));
  $effect.pre(() => {
    const now = place?.entry ?? 0;
    if (now !== untrack(() => at)) at = now;
  });
  const entry = $derived(entries.list[at] ?? null);
  // A piece's own row is asked for when the screen is made, so that Edit and
  // Check opened from a link mount at once, not after Play's open (Task 9 fix round 1).
  const piece = $derived(entry?.piece ?? (opened.kind === "piece" ? entries.row : null));
  // On a set list, what is on the stand: the entry's piece, or the card before it, which is only played.
  const onStand = $derived(place?.card ? { card: true as const } : piece);
  const modes = $derived<Mode[]>(onStand ? modesFor(onStand) : ["play"]);
  // The mode shown: the one asked for, or Play where the piece does not offer
  // it.  A piece's mode is taken as asked until its row says otherwise; a set
  // list's entry is Play until it is here.
  const mode = $derived<Mode>(onStand ? settledMode(route.mode, onStand) : opened.kind === "piece" ? route.mode : "play");
  // The entry Edit is made ready for: its page on the desk, its session, its
  // Edit.  It follows the stand in idle time once Play stands still, or at
  // once when Edit is entered, never on a turn: a set list's turn to another
  // piece mounts and lays out nothing (Task 15).  -1: the stand's, until then.
  let editedAt = $state(-1);
  const edited = $derived(entries.list[editedAt < 0 ? at : editedAt] ?? null);
  const editedSave = $derived(edited ? editing.saves.get(edited.pieceId) ?? null : null);
  const pieceId = $derived(piece?.id ?? (opened.kind === "piece" ? opened.pieceId : ""));
  const editingInCheck = $derived(mode === "check" && checkEditing);
  // The stand is told it is in Check through state set by an effect, not by
  // `mode` itself: its pages depend on it, the entry shown on its pages, and
  // `mode` on the entry, so a derived would be a cycle (the stack overflowed).
  let standCheck = $state(false);
  $effect.pre(() => { const on = mode === "check"; if (on !== untrack(() => standCheck)) standCheck = on; });
  const autosave = $derived(entry ? editing.saves.get(entry.pieceId) ?? null : null);
  // The pictures' worker started with the screen, before the first page asks it (`flatpic.ts`).
  warmPictures();
  $effect(() => () => {
    editing.close(); entries.close();
    for (const c of checks.values()) { c.checking.close(); c.scans.close(); }
    // (the stand's pictures kept for a turn back, about 54 MB: carried from Task 12)
    forgetPictures(); forgetMarks(); letPicturesGo(); forgetBoxes();
  });
  const doubt = $derived(route.kind === "piece" ? route.doubt : "");

  // The history (More, Check's sidebar), and an older version a row of it
  // opens (`piece/<id>/play/v/<version>`, in a set list
  // `play/<list>/<entry>/v/<version>`, both this screen's own addresses),
  // played over the stand, which rests under it untouched: its drawings,
  // sessions and place are there when it is left.  Opened straight from a
  // piece's link, the stand opens the current version only once the older one
  // is left (a set list's must open to know its pieces).
  let historyOpen = $state(false);
  // Opened from the library's History button (`piece/<id>/play/history`):
  // shown at once, and the address made the plain one, so a reload or a
  // change of mode does not open it again.
  $effect(() => {
    if (route.kind === "piece" && route.history) untrack(() => { historyOpen = true; replaceRoute(`piece/${route.pieceId}/play`); });
  });
  const routeVersion = $derived(route.version ?? "");
  /** The entry an older version is of: the address's in a set list, else the stand's. */
  const olderOf = $derived(entries.list[route.kind === "setlist" && routeVersion ? route.entry : at] ?? null);
  const olderPiece = $derived(olderOf?.pieceId ?? (opened.kind === "piece" ? opened.pieceId : ""));
  const current = $derived(olderOf?.versionId ?? (opened.kind === "piece" ? entries.row?.current_version_id : null) ?? null);
  const older = $derived(routeVersion && olderPiece && routeVersion !== current ? routeVersion : "");
  /** The version the history's piece shows as current (the stand's entry's). */
  const shownCurrent = $derived(entry?.versionId ?? (opened.kind === "piece" ? entries.row?.current_version_id : null) ?? null);
  let standOpens = $state(untrack(() => !(opened.kind === "piece" && opened.version)));
  $effect(() => { if (!older && !standOpens) standOpens = true; });
  let making = $state(false);
  let olderSaid = $state("");
  function openVersion(v: string) {
    historyOpen = false;
    if (v === older || v === shownCurrent || !pieceId) return;
    go(route.kind === "setlist" ? addressOf({ kind: "setlist", setlistId: route.setlistId, entry: at, mode: "play", version: v }) : `piece/${pieceId}/play/v/${v}`);
  }
  /** Back where the history was opened (this screen, in its mode and on its entry), or this screen in Play. */
  function leaveOlder() {
    olderSaid = "";
    const to = route.kind === "piece"
      ? backToCurrent(before(), `piece/${route.pieceId}`, `piece/${route.pieceId}/play`)
      : opened.kind === "setlist" ? backToCurrent(before(), `play/${route.setlistId}`, setlistAddress({ address: openedAddress, route: opened }, route.entry, "play")) : null;
    if (to === null) history.back(); else replaceRoute(to);
  }
  async function makeCurrent() {
    const v = older, pid = olderPiece, known = current;
    if (!v || !pid || !known || making) return;
    making = true; olderSaid = "";
    const why = await editing.makeCurrent(pid, known, v);
    making = false;
    if (why) { olderSaid = why; return; }
    said = "This version is the current one now.";
    leaveOlder();
  }

  // The original read again (More): followed as the old Review followed it,
  // said in the bar ("Reading again · …"), and the new reading shown when it
  // is done (review M8).  A reading already going when the piece opens is
  // followed too.
  let reading = $state<Job | null>(null);
  let readingOf = "";
  let stopReading: (() => void) | null = null;
  const readingLine = $derived(reading ? `Reading again · ${describeJob(reading).label}` : "");
  function followJob(job: Job) {
    stopReading?.();
    const pid = job.piece_id;
    reading = job; readingOf = pid;
    // (the piece's row says it is being read, so More offers no second reading)
    const i = entries.list.findIndex((e) => e.pieceId === pid), row = entries.list[i]?.piece;
    if (row && row.job?.id !== job.id) entries.patch(i, { piece: { ...row, job } });
    stopReading = api.follow<Job>(`/api/jobs/${job.id}/events`, (_name, data) => {
      if (readingOf !== pid) return;
      if (data.state === "done") { stopReading = null; reading = null; void readingDone(pid, data.version_id); }
      else if (data.state === "failed") { stopReading = null; reading = null; said = describeJob(data).label; }
      else reading = data;
    });
  }
  async function readingDone(pid: string, versionId: string | null) {
    try {
      const row = await api.get<PieceRow>(`/api/pieces/${pid}`);
      const now = versionId ?? row.current_version_id, i = entries.list.findIndex((e) => e.pieceId === pid);
      if (i < 0) return;
      entries.patch(i, { piece: row });
      if (now && now !== entries.list[i].versionId) await entries.versionMade(i, now);
      said = "The original was read again: this is the new reading.";
    } catch (e) { said = (e as Error).message; }
  }
  $effect(() => {
    const p = piece;
    if (p?.job && !canRescan(p) && readingOf !== p.id) untrack(() => followJob(p.job!));
    // (another piece of a set list shown: the last one's reading is not said over it)
    else if (p && readingOf && readingOf !== p.id) untrack(() => { stopReading?.(); stopReading = null; reading = null; readingOf = ""; });
  });
  $effect(() => () => { stopReading?.(); stopReading = null; readingOf = ""; });

  // A set list's address names its entry in Edit and Check, and is as it was opened in Play.
  const openedAddress = untrack(() => location.hash.replace(/^#\/?/, ""));
  const addressFor = (to: Mode): string => (route.kind === "piece"
    ? addressOf({ ...route, mode: to, doubt: to === route.mode ? route.doubt : "", version: to === "play" ? route.version : "", history: false })
    : opened.kind === "setlist" ? setlistAddress({ address: openedAddress, route: opened }, at, to) : "");

  // A mode asked for that the piece does not offer: the address says Play.
  // (A set list's `play/s1` stays as it is: only a change of mode is replaced.)
  $effect(() => {
    if (onStand && mode !== route.mode) untrack(() => replaceRoute(addressFor(mode)));
  });

  /** The bar last seen on the reading, as the drawing numbers its bars, and of which printed part. */
  function bookmarkBar(): [number | null, number] {
    const last = pieceId ? loadBookmark(pieceId) : null, stored = last?.bar ?? null, d = entry?.drawing, paper = last?.paper ?? 0;
    if (stored === null || !d) return [null, paper];
    const first = [...d.shown.values()][0], k = first ? storedIn(first, entry?.versionId, paper).indexOf(stored) : -1;
    return [k < 0 ? stored : k, paper];
  }
  // The desk's page follows Play's, so that entering Edit only shows it.
  // In Play it is made ready once the bar is shown, which is where Edit is
  // pressed: until 2026-12-22 it followed every turn a second after it, a
  // whole page of music put into the document each time, two thirds of what a
  // turn cost, for an Edit hardly ever entered from there.  In Check it waits
  // for a quiet moment (STILL_MS, no finger down).  Edit entered sooner than
  // that draws its page in the change instead.  On the original, it is the
  // page of the bar last seen.
  const STILL_MS = 1000;
  /** After the bar's own frames. */
  const BAR_SEEN_MS = 80;
  const barUp = $derived(mode === "play" && !!stand?.topBar().shown);
  let down = 0;
  $effect(() => {
    const press = () => { down++; }, lift = () => { down = Math.max(0, down - 1); };
    const all = (e: PointerEvent) => { if (!e.buttons) down = 0; };
    addEventListener("pointerdown", press, true);
    addEventListener("pointerup", lift, true);
    addEventListener("pointercancel", lift, true);
    addEventListener("pointerover", all, true);
    return () => {
      removeEventListener("pointerdown", press, true); removeEventListener("pointerup", lift, true);
      removeEventListener("pointercancel", lift, true); removeEventListener("pointerover", all, true);
    };
  });
  $effect(() => {
    const p = place, d = entry?.drawing;
    // (a set list's card: nothing to edit there; the piece before it stays ready)
    if (!p || !d || p.card || ((mode === "edit" || editingInCheck) && session) || (mode === "play" && !barUp)) return;
    void d.starts; void d.pages;
    let cancel = () => {};
    const ready = () => untrack(() => {
      const to = Math.min(Math.max(1, deskPage(p, d, ...bookmarkBar())), Math.max(1, d.pages));
      // as large as Play's, already: a page laid out again at another width at the change was most of it
      const zoom = mode === "play" ? deskZoomOf(p.surface === "score" ? p.zoom : { z: 1, x: 0, y: 0 }) : deskZoom;
      if (to === deskAt && zoom === deskZoom && editedAt === p.entry) return;
      editedAt = p.entry; deskAt = to; deskZoom = zoom;
      performance.mark?.("sheeets-desk-made-ready");
    });
    // (on a timer once quiet, not in an idle callback, which the tablet's
    // WebView runs almost only on its timeout; and after the stand's own
    // pictures: `whenQuiet`.  The page itself goes in in slices: `Page.build`.)
    const quiet = barUp ? BAR_SEEN_MS : AFTER_PRESS;
    const after = (ms: number) => { cancel = whenQuiet(() => { if (down) after(barUp ? 30 : 250); else ready(); }, ms, quiet); };
    after(barUp ? BAR_SEEN_MS : STILL_MS);
    return () => cancel();
  });
  // Edit's session, and Edit itself mounted, resting: at once when Edit is
  // wanted, otherwise once Play has shown its page and the device is idle, so
  // that entering Edit later only shows it.  Another piece of a set list has
  // its own, on its own drawing (`Editing.sessionOf`), once it is the one
  // Edit is ready for (`edited`).
  $effect(() => {
    const e = edited;
    untrack(() => { if (e && session && session !== editing.session(e.pieceId)) session = editing.session(e.pieceId); });
  });
  $effect(() => {
    const e = edited;
    if (!e?.drawing || !e.version || !e.piece || session || !modesFor(e.piece).includes("edit")) return;
    if (mode === "edit") { untrack(() => { session = editing.sessionOf(e); }); return; }
    // Making it is one long task (45-51 ms on the tablet): once the page has
    // stood a second untouched, not in idle time, which falls inside presses.
    return whenQuiet(() => untrack(() => { if (!session && edited === e) session = editing.sessionOf(e); }), 1500, 1000);
  });

  // Changing mode hands the place on.  Into Edit: the stand let go, the desk
  // on the page Play showed, as large, with the same music in the middle.
  // Out of Edit: the queue left to run, and Play on the bar Edit left where
  // its page is not on the stand already.  Every change sends what is unsent.
  let was: Mode = "play";
  $effect(() => {
    const now = mode;
    untrack(() => {
      if (now === was) return;
      timed("mode: handing over");
      if (was === "play") stand?.leave();
      // (Check's editing into Edit: already on the desk, at the page edited)
      if (now === "edit" && !(was === "check" && checkEditing)) toDesk();
      if (was === "edit") fromDesk(now);
      if (was === "check") { checkEditing = false; pin = null; listOpen = false; checking?.stopCorrecting(); }
      if (pieceId) void editing.flush(pieceId);
      timed("mode: handed over");
      was = now;
    });
  });

  // A doubt or bar a link names opens Edit there, every time one is asked
  // for: Check's "Correct this bar" after Edit was entered before too (F14;
  // review, Task 12 fix round 1).  Once for each link: leaving Edit forgets it.
  let doubtOpened = "";
  $effect(() => {
    const d = doubt, s = surface, inEdit = mode === "edit";
    if (!inEdit) { doubtOpened = ""; return; }
    if (!s || !d || d === doubtOpened) return;
    untrack(() => { doubtOpened = d; void s.toDoubt(d); });
  });

  function toDesk() {
    const p = stand?.place(), box = stack?.scrollBox(), rect = stack?.standRect();
    if (!p) return;
    // Edit on the entry on the stand, with its own session, now if it was not made ready for it.
    const e = entries.list[p.entry] ?? null, d = e?.drawing;
    if (editedAt !== p.entry) editedAt = p.entry;
    if (e) session = (d && e.version ? editing.sessionOf(e) : null) ?? editing.session(e.pieceId);
    if (d) deskAt = Math.min(Math.max(1, deskPage(p, d, ...bookmarkBar())), Math.max(1, d.pages || 1));
    const middle = p.surface === "score" && box && rect ? centreOf(p.zoom, { width: box.clientWidth, height: box.clientHeight }, rect) : { fx: 0, fy: 0 };
    deskZoom = deskZoomOf(p.surface === "score" ? p.zoom : { z: 1, x: 0, y: 0 });
    // The page drawn and laid out for this is the one shown, in this frame:
    // Edit's own page from last time would be drawn again first.
    if (session && d) {
      session.view = d.view;
      const ready = d.isFresh(deskAt) ? d.now(deskAt) : null;
      if (ready) session.seen(ready);
    }
    tick().then(() => {
      const scroller = stack?.scrollBox(), page = stack?.pageEl();
      if (!scroller || !page) return;
      const to = scrollFor(middle, { width: scroller.clientWidth, height: scroller.clientHeight }, { width: page.offsetWidth, height: page.offsetHeight });
      scroller.scrollLeft = to.left; scroller.scrollTop = to.top;
    });
  }

  function fromDesk(now: Mode) {
    const left = surface?.leave() ?? { measure: null, part: null };
    const shownPreview = session?.preview ?? null;
    if (shownPreview) deskAt = shownPreview.page;
    const p = stand?.place();
    if (now === "edit" || left.measure === null || !shownPreview || !p || !entry) return;
    const drawn = storedBars(shownPreview, entry.versionId), stored = storedOf(drawn, left.measure) ?? left.measure, paper = paperWith(shownPreview, left.part);
    if (p.surface === "score") {
      const page = entry.drawing?.pageOf(left.measure, paper) ?? shownPreview.page;
      // (a bar of a printed part changed since the save has no place in the version yet: its page is known)
      const known = shownPreview.printed?.length && drawn[left.measure] === null ? page : null;
      if (page !== p.page && !(p.two && page === p.page + 1)) stand?.goToBar(at, stored, known, paper);
    } else {
      if (pieceId) { const b = loadBookmark(pieceId); if (b) saveBookmark(pieceId, { ...b, bar: stored, paper }); }
      const own = stored === null ? null : pageOfBar(entry.version?.printed, left.part, stored);
      if ((own ?? shownPreview.scan_pages[left.measure] ?? p.page) !== p.page) stand?.goToBar(at, stored, own);
    }
  }

  function onmode(to: Mode) {
    if (to === mode || !modes.includes(to) || older) return;
    timed("mode: asked");
    settleMode();
    if (to === mode) return;
    if (!ahead.show(to)) { replaceRoute(addressFor(to)); return; }
    const work = () => { owed = null; replaceRoute(addressFor(to)); flushSync(); ahead.forget(); };
    owed = { off: afterFrame(work), work };
  }
  // A mode made ready is shown before it is changed to (`ahead.ts`): the change
  // is owed until that frame is drawn, or until something asks for it.
  const ahead = new Ahead();
  let owed: { off: () => void; work: () => void } | null = null;
  function settleMode() { const was = owed; if (was) { was.off(); was.work(); } }
  $effect.pre(() => () => { owed?.off(); ahead.forget(); });
  $effect(() => {
    const now = mode, bar = stand?.topBar();
    void surface; void layoutEl; void side; void checking; void modes;
    // (Play's bar not shown: nothing to press a mode on, and it would be made again after every turn)
    if (older || editingInCheck || !bar || !place || (now === "play" && !bar.shown)) return;
    const off = whenQuiet(() => untrack(() => {
      const root = document.querySelector(".piece"), edit = root?.querySelector(".editor"), check = root?.querySelector("[data-check]");
      const top = bar.shown ? [bar.el] : [], of = { play: top, edit: [edit], check: [check] };
      // (only its bar goes at once: the rest stays until the change, or the room it had would stand empty for a frame)
      const bars = { play: top, edit: [edit?.querySelector(":scope > .top")], check: [check?.querySelector(":scope > .head")] };
      const come: Partial<Record<Mode, (Element | null | undefined)[]>> = {};
      for (const m of modes) if (m !== now) come[m] = of[m];
      ahead.ready(bars[now], come);
    }), now === "play" ? 150 : 400, now === "play" ? 100 : 300);
    return () => { off(); if (!owed) ahead.forget(); };
  });
  function onback() {
    settleMode();
    stand?.leave();
    void editing.flushAll();
    go(entries.setlistId ? `setlists/${entries.setlistId}` : "library");
  }
  function onkeydown(e: KeyboardEvent) {
    if (older) return;
    settleMode();
    const to = modeKey(e, mode === "edit" || editingInCheck);
    if (to) { e.preventDefault(); onmode(to); return; }
    // Check's pages turn with the keys a pedal sends; its doubts' keys are the sidebar's.
    // Inside its piece: a set list's next piece is turned to in Play.
    if (mode === "check" && !checkEditing && !e.altKey && !e.ctrlKey && !e.metaKey && (e.key === "PageDown" || e.key === "PageUp")
      && !(e.target as HTMLElement | null)?.closest("input, textarea, select")) {
      e.preventDefault();
      const by = e.key === "PageDown" ? 1 : -1, p = place;
      if (p && (by > 0 ? p.page < (entry?.drawing?.pages || 1) : p.page > 1)) void stand?.turnBy(by);
    }
  }

  /** The stand's pages, given the mode's extras for each leaf. */
  const perPage = (leaf: number) => stand!.perPage(leaf);
  const layout = $derived(stand?.layout());
  // The desk's page: Edit's own while it edits (in Edit, or in Check with
  // editing on), the drawing's otherwise.
  const editNow = $derived(mode === "edit" || editingInCheck);
  // The device's editor is started now where Edit is wanted, and otherwise in
  // a long quiet moment (`Desk.openSoon`).
  $effect.pre(() => { engine.forEdit(editNow); });
  $effect(() => () => engine.forEdit(false));
  // On a computer, Ctrl and the wheel or Ctrl and plus, minus and nought make
  // the piece larger and smaller, never the whole app (the owner, 2026-12-07).
  // The wheel over a page is the stand's (Play), the page stack's (Edit) or
  // Check's original's own; here it is only kept from the browser elsewhere on
  // the screen, and the keys go to the mode in front.
  // In Check they zoom what is shown there, the original or the reading.
  $effect(() => keepZoomForThePiece((dir) => {
    if (older) return;
    if (mode === "check" && layoutEl?.showing() === "original") layoutEl.zoomStep(dir);
    else if (editNow) deskZoom = dir === 0 ? 1 : Math.min(4, Math.max(1, deskZoom + dir * 0.25));
    else if (mode === "check") checkZoom = dir === 0 ? 1 : Math.min(4, Math.max(1, Math.round((checkZoom + dir * 0.25) * 100) / 100));
    else if (mode === "play") stand?.zoomStep(dir);
  }));
  // Not before it has been made ready once (`editedAt`) or Edit is wanted: at
  // the opening it was page 1, laid out whole in the task that showed the
  // stand's first page and ahead of its picture (402 ms at x6 on the PC,
  // 2026-12-11), and then laid out again for the page Play stood on.
  const desk = $derived(edited?.drawing && stand && (editedAt >= 0 || editNow) ? {
    page: editNow && session?.preview ? session.preview.page : deskAt, drawing: edited.drawing,
    preview: editNow ? session?.preview ?? null : null,
    extras: { ...stand.deskSize(), soon: barUp, edit: editNow && surface ? surface.editing() : null },
  } : null);
  const line = $derived(autosave?.line ?? "Saved");
  /** Where the pages stand: under Edit's bar and over its tools; in Check, in the room it leaves the music. */
  const stackInset = $derived(mode === "check" && hole
    ? (checkEditing && inset ? { top: hole.top + inset.top, bottom: hole.bottom + inset.bottom, left: hole.left, right: hole.right } : hole)
    : inset);

  // ------------------------------------------------------------- Check
  //
  // One `Checking` per piece, with the original's pages and where its bars
  // are on them.  Made and loaded (the doubts, the proofreading, the first
  // doubt's choices, where the bars are on the original, its page shown)
  // once Play's first page is on the screen and the device is idle, so that
  // entering Check fetches and draws nothing (F16).
  type CheckOf = { pieceId: string; checking: Checking; scans: Scans; bars: BarBoxes; delivered: string };
  const checks = new Map<string, CheckOf>();
  let shownCheck = $state.raw<CheckOf | null>(null);
  const checking = $derived(shownCheck && entry && shownCheck.pieceId === entry.pieceId ? shownCheck.checking : null);
  let scanPage = $state(1);
  let scanUrl = $state("");
  let pin = $state<{ page: number; x: number; y: number } | null>(null);
  let listOpen = $state(false);
  let layoutEl: ReturnType<typeof CheckLayout> | undefined = $state();
  // How many times larger Check shows the reading (pinch, Ctrl and the wheel,
  // Ctrl and plus or minus, the zoom buttons: Play's and Edit's ways), and how
  // wide its page is shown at the whole page, which the original is fitted to.
  let checkZoom = $state(1);
  let checkWidth = $state(0);
  // Behind Play: once nothing has been pressed for a second (`AFTER_PRESS`)
  // and the stand's pictures are made (`whenQuiet`), not in an idle callback,
  // which the tablet's WebView runs almost only on its timeout (2026-12-11).
  const whenIdle = (work: () => void): (() => void) => whenQuiet(work, 300, AFTER_PRESS);
  $effect(() => {
    const e = entry, p = piece, canCheck = modes.includes("check"), wanted = mode === "check";
    if (!e || !p || !e.version || !e.versionId || !canCheck || entries.loading) return;
    const had = checks.get(e.pieceId);
    if (had) { untrack(() => { if (shownCheck !== had) { shownCheck = had; void showScan(scanPageFor(had)); } }); return; }
    // (opened straight into Check it is wanted now; behind Play, once its first page is drawn and the device is idle)
    if (wanted) { untrack(() => void prepare(e, p)); return; }
    let undo = () => {};
    const later = setTimeout(() => { undo = whenIdle(() => untrack(() => { if (entry === e && !checks.has(e.pieceId)) void prepare(e, p); })); }, 500);
    return () => { clearTimeout(later); undo(); };
  });

  // Where the bars are on the stand's pages (`svgBoxes`, a scan of the page's
  // SVG text, cached by it) is worked out in idle time once Check is made
  // ready, a page at a time: at the first entry into Check it was 36 ms of a
  // 134 ms frame at x6 (PC profile, 2026-12-06).
  $effect(() => {
    const d = entry?.drawing;
    if (!d || !shownCheck || shownCheck.pieceId !== entry?.pieceId) return;
    // (again once what is said is here, or changes: the bars' tones are worked out of it)
    void checking?.feedback; void checking?.version.doubts;
    // (nearest the page shown first, the cache as big as the piece)
    const here = untrack(() => place?.page ?? 1);
    const previews = [...d.shown.values()].sort((a, b) => Math.abs(a.page - here) - Math.abs(b.page - here));
    keepBoxesFor(Math.max(previews.length, previews[0]?.pages ?? 0));
    let undo = () => {};
    // With the boxes, each page's spans and their rectangles, and what is
    // said of their bars: worked out at the first entry, these were most of
    // what made it slower than the next (Task 21, PC profile at x6).
    const next = (k: number) => { if (k < previews.length) undo = whenIdle(() => {
      const pv = previews[k], b = svgBoxes(pv.svg, pv.page);
      if (b) for (const span of spannedOf(b.boxes, pv.through, b.unit).spans) toneOf(span, pv.page);
      next(k + 1);
    }); };
    next(0);
    return () => undo();
  });

  async function prepare(e: Entry, p: PieceRow) {
    const checking = new Checking({ api, piece: p, version: e.version!, autosave: editing.autosaveOf(e.pieceId, e.versionId!),
      // A version a choice makes reaches Edit's session, the drawing and the
      // entry through the autosave's own callback (`Editing.versionMade`),
      // and Checking through the entry (below): handled in one place.
      onversion: () => {} });
    const bars = new BarBoxes((v) => api.get<ScanBoxes>(`/api/versions/${v}/bars`));
    const c: CheckOf = { pieceId: e.pieceId, checking, scans: new Scans(api, e.pieceId, p.scan_pages ?? 0), bars, delivered: e.version!.id };
    checks.set(e.pieceId, c);
    if (entry === e) shownCheck = c;
    await checking.load();
    await bars.want(entry?.pieceId === e.pieceId && entry.versionId ? entry.versionId : checking.versionId);
    if (!openLink(c)) {
      const first = checking.order.find(toAnswer);
      if (first && checking.selected === null) await checking.pick(first);
    }
    if (shownCheck === c) await showScan(scanPageFor(c));
  }

  /** The doubt or bar a link names (`check/12`, `check/b12.0`), once for each link. */
  let checkOpened = "";
  function openLink(c: CheckOf): boolean {
    const d = route.kind === "piece" && route.mode === "check" ? route.doubt : "";
    if (!d || d === checkOpened) return false;
    checkOpened = d;
    const named = /^\d+$/.test(d) ? c.checking.version.doubts.find((x) => x.index === Number(d)) : undefined;
    if (named) { void c.checking.pick(named); return true; }
    const bar = /^b(\d+)\.(\d+)$/.exec(d);
    const part = bar ? c.checking.feedback?.bars[Number(bar[2])]?.part ?? c.checking.feedback?.bars[0]?.part : undefined;
    if (bar && part) { c.checking.pickBar({ part, measure: Number(bar[1]), upTo: Number(bar[1]) }); return true; }
    return false;
  }
  $effect(() => {
    void route;
    const c = shownCheck;
    if (c?.checking.feedback && mode === "check") untrack(() => { openLink(c); });
  });

  // A version made (an edit batch, a choice, a rebase, an undo) reaches the
  // entry by the autosave's callback; Checking follows it, and is handed its
  // row when the entry has it: no fetch of its own.  Where the bars are on
  // the original is asked for whenever the boxes held are of another version
  // than the entry's (`BarBoxes`), whatever Checking is on already.
  $effect(() => {
    const id = entry?.versionId, c = shownCheck;
    if (!c || !id || entry?.pieceId !== c.pieceId) return;
    untrack(() => {
      if (id !== c.checking.versionId) c.checking.follow(id);
      if (c.bars.of !== id) void c.bars.want(id);
    });
  });
  $effect(() => {
    const v = entry?.version, c = shownCheck;
    if (!c || !v || entry?.pieceId !== c.pieceId || v.id === c.delivered) return;
    untrack(() => { c.delivered = v.id; c.checking.setVersion(v); });
  });

  /** Where bars are on the original, as the reading of its pages says. */
  const placeOf = (c: CheckOf, b: { part: string; measure: number; upTo: number }) =>
    onScan(c.bars.boxes, b.part, b.measure, b.upTo, sameOf(c.checking.version.printed, b.part));
  /** The page of the original to show: the selected bar's, else the one shown. */
  function scanPageFor(c: CheckOf): number {
    const b = c.checking.bar;
    return (b ? placeOf(c, b)?.page ?? pageOfBar(c.checking.version.printed, b.part, b.measure) : null) ?? c.checking.look?.scan?.page ?? scanPage;
  }
  let wantedScan = 0;
  async function showScan(page: number) {
    const c = shownCheck;
    if (!c || page < 1) return;
    wantedScan = page;
    try {
      const url = await c.scans.page(page);
      if (wantedScan !== page || shownCheck !== c) return;
      scanUrl = url; scanPage = page;
    } catch (e) { c.checking.error = (e as Error).message; }
  }

  // The bars of the stand's pages are drawn bars; Checking's are the stored
  // version's (`Doubt.measure`, `Selected`): `storedOf` and `draftIndex` go
  // between them, through the drawing's own `origins`.  Those are the whole
  // drawing's, the same on every page, so the array is kept while its
  // contents are: a new one at every turn re-toned every ready page (review I5).
  let originsHeld: (number | null)[] = [];
  const tells = $derived.by(() => { const d = entry?.drawing; return !d ? null : (place ? d.now(place.page) : null) ?? [...d.shown.values()][0]; });
  const origins = $derived.by(() => {
    const now = tells ? storedBars(tells, entry?.versionId) : [];
    const was = originsHeld;
    if (now === was || (now.length === was.length && now.every((o, k) => o === was[k]))) return was;
    return (originsHeld = now);
  });
  /** Those of one of several printed parts; of any other piece, all there are. */
  const originsIn = (paper: number): (number | null)[] => (tells?.sheets?.[paper] ? storedIn(tells, entry?.versionId, paper) : origins);
  // What is said about each stored bar, worked out once per change of what is
  // said rather than once per span per page drawn: a span's tone is its bars'.
  type BarSaid = { state: string | null; critical: boolean; ask: boolean; noted: boolean; edited?: boolean };
  // (of several printed parts each on its own: bar 12 of one is not bar 12 of another.  Any other piece is one)
  const sheets = $derived(entry?.drawing?.sheets);
  const paperIn = (part: string | null | undefined) => paperWith({ sheets }, part);
  const saidOf = (said: Map<number, BarSaid>[], paper: number) => (said[paper] ??= new Map<number, BarSaid>());
  const barsSaid = $derived.by(() => {
    const c = checking, out: Map<number, BarSaid>[] = [];
    if (!c) return out;
    const f = c.feedback;
    const at = (m: number, part: string | null | undefined): BarSaid => {
      const paper = paperIn(part), said = saidOf(out, paper);
      let b = said.get(m);
      if (!b) said.set(m, b = { state: f ? columnState(f, m, sheets?.[paper]?.parts) : null, critical: false, ask: false, noted: false });
      return b;
    };
    for (const d of c.version.doubts) {
      for (const m of askedOn(d)) {
        const b = at(m, d.part);
        if (d.state === "wrong" || d.state === "suggestion") b.critical = true;
        if (toAnswer(d)) b.ask = true;
      }
    }
    if (f) for (const r of f.remarks) if (r.version_id === f.version_id && r.measure !== null && r.measure !== undefined) at(r.measure, r.part).noted = true;
    // (changed since the reading: a right bar among them is one the owner corrected)
    if (f) for (const ch of f.changes ?? []) if (typeof ch.new === "number") at(ch.new, ch.part).edited = true;
    return out;
  });
  // Held behind Play from the time Check is made ready, so that what the idle
  // work above fills in (`toneOf`) is still there at the first entry: a
  // derived nothing reads is worked out again when it is next read.
  $effect(() => { if (checking) void barsSaid; });
  function toneOf(span: Span, page: number): { tone: Tone; noted: boolean; corrected: boolean } {
    const paper = paperOf(entry?.drawing, page), origins = originsIn(paper), c = checking, first = storedOf(origins, span.first);
    if (!c || first === null) return { tone: null, noted: false, corrected: false };
    const last = Math.max(first, storedOf(origins, span.last) ?? first), f = c.feedback, said = saidOf(barsSaid, paper);
    let critical = false, unclear = false, ask = false, noted = false, open = false, any = false, edited = false;
    for (let m = first; m <= last; m++) {
      // (a bar nothing is said of has its column's state worked out once, here)
      let b = said.get(m);
      if (!b && f) said.set(m, b = { state: columnState(f, m, sheets?.[paper]?.parts), critical: false, ask: false, noted: false });
      const state = b ? b.state : null;
      if (state !== null) { any = true; if (state === "wrong") critical = true; else if (state === "unclear") unclear = true; else if (state === "open") open = true; }
      if (b) { critical ||= b.critical; ask ||= b.ask; noted ||= b.noted; edited ||= !!b.edited; }
    }
    const tone: Tone = critical ? "critical" : unclear ? "unclear" : ask ? "doubt" : any && !open ? "good" : null;
    return { tone, noted, corrected: tone === "good" && edited };
  }
  /** A tap on a bar of the reading: that bar, of the part whose staff it fell
   *  on; with Shift (or "Up to…" pressed) the selection up to it; where a
   *  text waits for its bar, written there (`Checking.tapBar`). */
  function tapMusic(span: Span, staff: number, extend = false, page = place?.page ?? 1) {
    const paper = paperOf(entry?.drawing, page), origins = originsIn(paper), c = checking, first = storedOf(origins, span.first);
    if (!c || first === null) return;
    const part = (c.feedback ? partOfStaff(c.feedback.bars, (sheets?.[paper]?.staff ?? 0) + staff) : null) ?? c.version.doubts.find((d) => d.part)?.part ?? "P1";
    pin = null;
    c.tapBar({ part, measure: first, upTo: Math.max(first, storedOf(origins, span.last) ?? first) }, extend);
  }
  const chosenPaper = $derived(paperIn(checking?.bar?.part));
  const chosenDrawn = $derived(checking?.bar ? draftIndex(originsIn(chosenPaper), checking.bar.measure) : null);
  // (several bars selected together are all outlined; a multi-bar rest is one drawn bar already)
  const chosenTo = $derived(checking?.bar?.wide ? draftIndex(originsIn(chosenPaper), checking.bar.upTo) : null);
  // The bars' colours come a frame after Check is entered: a rectangle for every
  // bar was the largest part of the press's own frame (36 of 52 ms of script on
  // the PC at x6, 2026-12-22).  Left, they go at once (`Stand.perPage` asks for Check).
  const toned = following(() => mode === "check");
  const checkMarks = $derived(checking && toned.now ? { tones: { look: toneOf, chosen: chosenDrawn, chosenTo, ...(chosenPaper ? { paper: chosenPaper } : {}) }, ontapbar: tapMusic } : null);

  // Where the bars are on the original, as rows CheckLayout taps through:
  // a part's staves counted from the top, as the reading's.
  const scanRows = $derived.by(() => {
    const c = shownCheck, bars = checking?.feedback?.bars ?? [];
    if (!c) return null;
    const out: [number, number, number, number, number, number, number][] = [];
    let staff = 0;
    for (const b of bars) {
      for (const [m, box] of Object.entries(c.bars.boxes[b.part] ?? {})) out.push([box[0], Number(m), staff, box[1], box[3], box[2], box[4]]);
      staff += Math.max(1, b.staves);
    }
    return out;
  });
  function tapOriginal(span: Span, staff: number, extend = false) {
    const c = checking;
    if (!c) return;
    const part = (c.feedback ? partOfStaff(c.feedback.bars, staff) : null) ?? "P1";
    pin = null;
    c.tapBar({ part, measure: span.first, upTo: span.last }, extend);
  }
  /** Where the bars selected are on the original, for the sidebar's picture of them. */
  const barPlace = $derived.by(() => {
    const b = checking?.bar;
    return b && shownCheck ? placeOf(shownCheck, b) : null;
  });
  // What is marked on the original's page shown: what the selected doubt is
  // about, else the selected bar.
  const scanMarks = $derived.by(() => {
    const c = checking;
    if (!c) return [];
    const look = c.look?.index === c.selected ? c.look : null;
    const about = look && c.bar && c.version.doubts.find((d) => d.index === c.selected)?.measure === c.bar.measure ? marksOn(look, scanPage) : [];
    if (about.length) return about;
    const b = c.bar, at = b && shownCheck ? placeOf(shownCheck, b) : null;
    return at && at.page === scanPage ? [at.box] : [];
  });
  const pins = $derived((checking?.feedback?.remarks ?? []).filter((r) => r.page === scanPage && r.x !== null));
  const scanCount = $derived(piece?.scan_pages ?? 0);

  // A bar selected in Check (from the list, the original or the music) is
  // shown on the original and on the music, turned to if need be.  What was
  // selected before Check was entered stays where it is: entering draws nothing.
  let followed = "";
  $effect(() => {
    const b = checking?.bar ?? null, inCheck = mode === "check";
    const key = b ? `${b.part}.${b.measure}.${b.upTo}` : "";
    if (!inCheck || key === followed) { followed = key; return; }
    followed = key;
    // (a frame after the sidebar says what is selected: the two together were one frame of 300 ms at x6)
    followNext?.();
    // (correcting begun in that frame has gone to the bar itself)
    const editing = untrack(() => checkEditing);
    followNext = afterFrame(() => { followNext = null; if (mode === "check" && checkEditing === editing) showBar(checking?.bar ?? null); });
  });
  let followNext: (() => void) | null = null;
  $effect(() => () => followNext?.());
  $effect(() => {
    const look = checking?.look, inCheck = mode === "check";
    if (!look || !inCheck || look.index !== checking?.selected) return;
    const page = look.places?.[0]?.page ?? look.scan?.page;
    untrack(() => { if (page && page !== scanPage) void showScan(page).then(() => tick()).then(() => layoutEl?.showMark()); });
  });
  function showBar(b: { part: string; measure: number; upTo: number } | null) {
    if (!b || !shownCheck || !entry) return;
    const there = placeOf(shownCheck, b)?.page ?? pageOfBar(shownCheck.checking.version.printed, b.part, b.measure);
    void (there && there !== scanPage ? showScan(there) : Promise.resolve()).then(() => tick()).then(() => layoutEl?.showMark());
    if (checkEditing) {
      const m = draftIndex(originsIn(paperIn(b.part)), b.measure), p = Math.max(0, checking?.feedback?.bars.findIndex((x) => x.part === b.part) ?? 0);
      if (m !== null) void surface?.jumpTo(p, m);
      return;
    }
    const paper = paperIn(b.part), page = entries.pageOfStored(entry, b.measure, paper), p = stand?.place();
    if (page !== null && p && page !== p.page) stand?.goToBar(at, b.measure, null, paper);
    // (as the frame begins, when all that changed for the press is in: asked before, the page was laid out twice)
    requestAnimationFrame(() => barInSight(b.measure));
  }
  /** Bring a bar of the stand's page shown into sight in Check's room. */
  function barInSight(stored: number) {
    const box = stack?.scrollBox(), el = stack?.pageEl(), p = stand?.place(), d = entry?.drawing;
    const pv = p && d ? d.now(p.page) : null, k = draftIndex(origins, stored);
    if (!box || !el || !pv || k === null) return;
    const found = svgBoxes(pv.svg, pv.page), rect = found ? spanRect(found.boxes, k, found.unit) : null;
    if (!rect) return;
    const r = el.getBoundingClientRect(), b = box.getBoundingClientRect(), pad = 0.05 * r.width;
    const top = r.top - b.top + rect.y0 * r.width - pad, bottom = r.top - b.top + rect.y1 * r.width + pad;
    if (top < 0) box.scrollTop += top; else if (bottom > box.clientHeight) box.scrollTop += Math.min(top, bottom - box.clientHeight);
  }

  // Correcting: Edit's tools in Check's room, on the desk's page, the
  // original and the sidebar kept, at the doubt or bar said to be wrong.
  function setEditing(on: boolean) {
    if (on === checkEditing) return;
    if (on) { toDesk(); checkEditing = true; }
    else { fromDesk("check"); checkEditing = false; if (pieceId) void editing.flush(pieceId); }
  }
  /** "Correct it now", or "Correct from reading N" (that reading put in first). */
  async function fix(d: Doubt | null, from: Choice | null = null) {
    const c = checking;
    if (!c || !(await c.startCorrecting(d, from))) return;
    const b = c.correcting?.bar ?? null;
    setEditing(true);
    await tick();
    if (d) return surface?.toDoubt(String(d.index));
    const m = b ? draftIndex(originsIn(paperIn(b.part)), b.measure) : null, p = Math.max(0, c.feedback?.bars.findIndex((x) => x.part === b?.part) ?? 0);
    if (m !== null) return surface?.jumpTo(p, m);
  }
  /** "Done": the edits sent and their version followed, then the bar said to match the original. */
  async function doneCorrecting() {
    const c = checking, id = pieceId;
    if (!c) return;
    setEditing(false);
    if (id) { await editing.flush(id); await editing.saves.get(id)?.flush(); }
    await tick();
    if (entry?.versionId && entry.versionId !== c.versionId) c.follow(entry.versionId);
    await c.doneCorrecting();
  }
  function stopCorrecting() { checking?.stopCorrecting(); setEditing(false); }
  /** The bar selected, in a few words, for the sidebar folded to one line. */
  const named = $derived.by(() => {
    const c = checking, b = c?.bar;
    if (!c || !b) return "";
    const n = (m: number) => c.feedback?.bars.find((x) => x.part === b.part)?.numbers[m] ?? String(m + 1);
    const count = c.order.filter((d) => (d.part === b.part || d.part === null) && barsOf(d).some((m) => b.measure <= m && m <= b.upTo)).length;
    return `${b.upTo > b.measure ? `Bars ${n(b.measure)} to ${n(b.upTo)}` : `Bar ${n(b.measure)}`}${count ? ` · ${count} ${count === 1 ? "doubt" : "doubts"}` : ""}`;
  });

  // The measuring run's mode change: each resolves once the mode is on the screen.
  const deskShown = () => !!document.querySelector(".piece[data-piece-mode='edit'] .spot.desk-row .page:not([data-drawn='0'])");
  const standShown = () => !!document.querySelector(".piece[data-piece-mode='play'] .spot.seen .page:not([data-drawn='0']), .piece[data-piece-mode='play'] .spot.seen .paper canvas");
  const checkShown = () => !!document.querySelector(".piece[data-piece-mode='check'] [data-check]:not(.resting)")
    && !!document.querySelector(".piece[data-piece-mode='check'] .spot.seen .page:not([data-drawn='0'])");
  $effect(() => offer({
    mode: async (to) => { onmode(to); await until(to === "edit" ? deskShown : to === "play" ? standShown : checkShown, "The mode change"); },
    noop: async () => {},
  }));
</script>

<svelte:window {onkeydown} />

{#snippet menu(close: () => void, version: Version | null, open = true, onlist: (() => void) | undefined = undefined)}
  {#if piece}
    <MoreMenu {piece} {version} {open} surface={entry?.surface} place={entries.sheet} setlist={entries.setlistId || null} {sheets} paper={paperOf(entry?.drawing, place?.page ?? 1)} unsaved={!!autosave?.changes} onclose={close} onsaid={(text) => (said = text)} onjob={followJob} onerror={(why) => (said = why)}
      {onlist} onhistory={() => (historyOpen = true)}
      ondeleted={() => go(entries.setlistId ? `setlists/${entries.setlistId}` : "library")} />
  {/if}
{/snippet}
{#snippet more(close: () => void, open: boolean)}{@render menu(close, entry?.version ?? null, open)}{/snippet}
{#snippet moreInCheck(close: () => void, open: boolean)}{@render menu(close, entry?.version ?? null, open, checking && !older ? () => (listOpen = true) : undefined)}{/snippet}

<!-- (each mode's bar names its own mode, whatever is shown: brought in a frame before the change, it is right) -->
{#snippet bar(play: { tools: import("svelte").Snippet; sub: string; away: boolean } | null)}
  <PieceBar title={entry?.title ?? piece?.title ?? ""} sub={play ? (line === "Saved" ? (readingLine || play.sub) : `${play.sub} · ${line}`) : said || readingLine} mode="play" {modes} {onmode} {onback}
    tools={play?.tools} more={piece ? more : undefined} overlay={!!play} away={play?.away ?? false} />
{/snippet}
{#snippet editBar(edit: { tools: import("svelte").Snippet; sub: string })}
  {#if editingInCheck}
    <!-- (Check's editing: the screen's bar is Check's; Edit's tools stand in the music's room. Only while
         correcting: on `mode === "check"` every entry into Check, and every way out, made Edit's whole
         toolbar again under the resting editor, 23 ms of a 70 ms entry at x6 on the PC, Task 21) -->
    <div class="edit-strip">{@render edit.tools()}</div>
  {:else}
    <PieceBar title={entry?.title ?? piece?.title ?? ""} sub={edit.sub || said || readingLine} mode="edit" {modes} {onmode} {onback} tools={edit.tools} more={piece ? more : undefined} />
  {/if}
{/snippet}
{#snippet checkBar()}
  <PieceBar title={entry?.title ?? piece?.title ?? ""} sub={said || readingLine || (line === "Saved" ? (checking ? `${checking.left} to answer` : "") : line)} mode="check" {modes} {onmode} {onback}
    more={piece ? moreInCheck : undefined} />
{/snippet}
{#snippet original()}
  {#if scanUrl}<img src={scanUrl} alt={`The original, page ${scanPage}`} draggable="false" />{/if}
  {#each pins as r (r.id)}<span class="pin" style:left={`${(r.x ?? 0) * 100}%`} style:top={`${(r.y ?? 0) * 100}%`}></span>{/each}
  {#each scanMarks as m, i (i)}
    <div class="mark" data-mark style:left={`${m[0] * 100}%`} style:top={`${m[1] * 100}%`} style:width={`${(m[2] - m[0]) * 100}%`} style:height={`${(m[3] - m[1]) * 100}%`}></div>
  {/each}
  {#if pin && pin.page === scanPage}<span class="pin new" style:left={`${pin.x * 100}%`} style:top={`${pin.y * 100}%`}></span>{/if}
{/snippet}
{#snippet originalPages()}
  <button class="btn ghost" disabled={scanPage <= 1} onclick={() => showScan(scanPage - 1)} title="The page before." aria-label="The original's page before"><ChevronLeft size={16} strokeWidth={1.5} /></button>
  <span class="figure">{scanPage} of {scanCount}</span>
  <button class="btn ghost" disabled={scanPage >= scanCount} onclick={() => showScan(scanPage + 1)} title="The next page." aria-label="The original's next page"><ChevronRight size={16} strokeWidth={1.5} /></button>
{/snippet}
{#snippet sidebar()}
  {#if checking}
    <CheckSidebar {checking} active={mode === "check"} editing={editingInCheck} {session} bar={editedBar} scanUrl={scanUrl} {scanPage} {sheets} place={barPlace}
      pictureOf={(page) => shownCheck?.scans.page(page) ?? Promise.reject(new Error("No original."))}
      offline={line.startsWith("Not sent yet")} {pin} onunpin={() => (pin = null)} onfix={(d, from) => void fix(d, from)}
      ondone={() => void doneCorrecting()} onstop={stopCorrecting} onhistory={() => (historyOpen = true)} />
  {/if}
{/snippet}

<div class="piece" data-piece-mode={mode} data-entry={at} data-version={entry?.versionId ?? ""} data-unsent={autosave?.changes ? "1" : "0"} data-save-line={autosave?.line ?? "Saved"}
  data-drawings={drawingsOf(entries.list).length}
  data-shown-page={place?.page ?? ""} data-zoom={Math.round((place?.zoom.z ?? 1) * 100)}>
  <Stand bind:this={stand} {entries} {stack} active={mode === "play" && !older} opens={standOpens} check={standCheck} checkPage={deskAt} {checkMarks} {bar}>
    {#if layout}
      <PageStack bind:this={stack} drawing={layout.drawing} arrangement={editNow ? "desk" : "stand"} leaves={layout.leaves} list={layout.list} screen={layout.screen}
        half={layout.half} fold={layout.fold} zoom={layout.zoom} bind:deskZoom bind:checkZoom bind:checkWidth {perPage} drawingAt={(i) => stand?.drawingAt(i) ?? null} {desk} inset={stackInset} check={mode === "check"} />
    {/if}
  </Stand>

  <!-- Edit's room: the screen, or in Check with editing on, the music's room -->
  <div class="edit-room" style:top={editingInCheck && hole ? `${hole.top}px` : null} style:left={editingInCheck && hole ? `${hole.left}px` : null}
    style:right={editingInCheck && hole ? `${hole.right}px` : null} style:bottom={editingInCheck && hole ? `${hole.bottom}px` : null}>
    {#if session && editedSave && edited?.piece && edited.drawing}
      <EditSurface bind:this={surface} {session} row={edited.version} autosave={editedSave} piece={edited.piece} prefs={entries.prefsAll} active={editNow} bind:side drawing={edited.drawing}
        sheet={() => stack?.deskSheetOf() ?? null} page={deskAt} {doubt} hasCheck={modesFor(edited.piece).includes("check")} bind:zoom={deskZoom} bind:inset head={editBar} {onmode}
        onbar={(b) => (editedBar = b)} onsave={() => void editing.flush(edited?.pieceId ?? pieceId)} />
    {:else if editNow}
      <div class="over">{@render editBar({ tools: noTools, sub: "" })}<p class="gate">Opening…</p></div>
    {/if}
  </div>

  {#if shownCheck && checking}
    <CheckLayout bind:this={layoutEl} active={mode === "check"} editing={checkEditing} head={checkBar} scan={scanCount ? original : null} tools={originalPages} {sidebar}
      bind:readingZoom={checkZoom} fitWidth={checkWidth}
      boxes={scanRows} page={scanPage} {named} ontapbar={tapOriginal} onplace={(at) => (pin = { page: scanPage, ...at })} bind:hole />
  {:else if mode === "check"}
    <div class="over">{@render checkBar()}<p class="gate">Opening…</p></div>
  {/if}
  {#if mode === "check" && !checkEditing && place}
    <div class="check-pages" style:right={`${(hole?.right ?? 0) + 14}px`} style:bottom={`${(hole?.bottom ?? 0) + 12}px`}>
      <button class="vbtn small" disabled={place.page <= 1} onclick={() => stand?.turnBy(-1)} title="The page before (Page Up)." aria-label="Previous page"><ChevronLeft size={20} strokeWidth={1.75} /></button>
      <span class="figure">{place.page} of {entry?.drawing?.pages || 1}</span>
      <button class="vbtn small" disabled={place.page >= (entry?.drawing?.pages || 1)} onclick={() => stand?.turnBy(1)} title="The next page (Page Down)." aria-label="Next page"><ChevronRight size={20} strokeWidth={1.75} /></button>
    </div>
  {/if}
  {#if listOpen && checking && mode === "check"}
    <SaidPanel {checking} onclose={() => (listOpen = false)} onpage={(page) => { listOpen = false; void showScan(page); }}
      onpick={(part, measure) => { listOpen = false; checking.pickBar({ part, measure, upTo: measure }); }} />
  {/if}
  {#if said && mode === "play"}<button class="said" onclick={() => (said = "")}>{said}</button>{/if}
  {#if older}
    {#key older}
      <OlderVersion pieceId={olderPiece} versionId={older} title={olderOf?.title ?? piece?.title ?? ""} said={olderSaid} busy={making} more={menu}
        onmake={makeCurrent} onback={leaveOlder} onclose={onback} />
    {/key}
  {/if}
  {#if historyOpen && pieceId}
    <!-- (a set list turned to another piece while it is open: that piece's) -->
    {#key pieceId}
      <HistoryPanel {pieceId} unsent={editing.saves.get(pieceId)?.changes ?? 0} current={shownCurrent} onversion={openVersion} onclose={() => (historyOpen = false)} />
    {/key}
  {/if}
  {#if editing.asking}
    {@const q = editing.asking}
    <div class="asking">
      <Ask question={{ title: "Another device saved this piece", fields: [], done: "Put mine on top",
        hint: `${q.changes} ${q.changes === 1 ? "change" : "changes"} made here ${relative(q.at / 1000)} are not in its version, and some of the same bars were changed there.`,
        more: [["Drop mine and keep the other device's", { which: "discard" }]], go: (v) => q.answer(v.which === "discard" ? "discard" : "on-top") }} onclose={q.dismiss} />
    </div>
  {/if}
</div>

{#snippet noTools()}{/snippet}

<style>
  .piece { position: fixed; inset: 0; z-index: 40; background: var(--backdrop); }
  /* (taps reach it inside Edit's room, which lets them through to the pages: its bar's Back, modes and More, offline too) */
  .over { position: absolute; inset: 0; z-index: 30; display: flex; flex-direction: column; background: var(--backdrop); pointer-events: auto; }
  .edit-room { position: absolute; inset: 0; pointer-events: none; }
  .edit-strip { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; min-height: 54px; padding: 4px 8px; background: var(--chrome); border-bottom: 1px solid var(--line); }
  /* Check's pages, turned from a pill over the music's room, as Edit's are. */
  /* Under Check's own layer (25): seen through its room, and under its larger view. */
  .check-pages { position: absolute; z-index: 24; display: flex; align-items: center; gap: 2px; padding: 3px 5px; border-radius: 999px;
    background: var(--popover); border: 1px solid var(--line-popover); box-shadow: var(--shadow-float); color: var(--text-muted); }
  /* What is marked on the original: the bar chosen, and remarks pinned to it. */
  .mark { position: absolute; pointer-events: none; border-radius: 3px; border: 2px solid var(--accent); background: color-mix(in oklab, var(--accent) 14%, transparent); }
  .pin { position: absolute; width: 18px; height: 18px; margin: -9px 0 0 -9px; border-radius: 50%; pointer-events: none;
    border: 2px solid var(--caution); background: color-mix(in oklab, var(--caution) 30%, transparent); }
  .pin.new { border-color: var(--accent); background: color-mix(in oklab, var(--accent) 30%, transparent); }
  img { display: block; width: 100%; height: auto; }
  .gate { flex: 1; margin: 0; display: grid; place-content: center; color: var(--text-muted); }
  .said { position: absolute; left: 50%; transform: translateX(-50%); bottom: 14px; z-index: 9; max-width: calc(100% - 24px); padding: 10px 16px;
    border-radius: 999px; border: 1px solid var(--line-popover); background: var(--popover); color: var(--text); font: var(--text-control) var(--font-ui); cursor: pointer; }
  .asking { position: absolute; left: 0; right: 0; bottom: 0; z-index: 60; }
  /* What Play puts over its pages is Play's alone. */
  .piece :global(.viewer.resting > .pill) { display: none; }

  .piece :global(.vbtn) { flex: none; min-width: 48px; height: 48px; padding: 0 10px; border: 1px solid transparent; border-radius: var(--r-tool);
    background: transparent; color: var(--text); display: inline-flex; align-items: center; justify-content: center; gap: 8px;
    font: 600 var(--text-body) var(--font-ui); cursor: pointer; text-decoration: none; }
  :global(:where(html:not(.tablet))) .piece :global(.vbtn:hover) { background: var(--control-hover); }
  .piece :global(.vbtn.on) { background: var(--control-active); color: var(--text-strong); border-color: var(--accent-dim); }
  .piece :global(.vbtn.solid) { background: var(--accent); color: var(--accent-ink); padding: 0 18px; }
  .piece :global(.vbtn.text) { padding: 0 14px; border-color: var(--line); font-weight: 500; }
  .piece :global(.vbtn.danger) { color: var(--critical); }
  .piece :global(.vbtn.small) { min-width: 44px; height: 44px; }
  /* Selected is the neutral control fill (house style). */
  .piece .vbtn.correct.on { background: var(--control); border-color: transparent; }
  @media (max-width: 700px) { .correct span { display: none; } }
  .piece :global(.vbtn:disabled) { opacity: .35; cursor: not-allowed; }
</style>
