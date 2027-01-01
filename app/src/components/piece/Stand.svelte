<script lang="ts">
  // Play: the stand.  One piece, or a set list from end to end, turned
  // through as a list of leaves (pages, and a card between two pieces).  The
  // screen before and the screen after the one shown are drawn and waiting
  // (`PageStack`), so a turn only changes which is visible.  Markings are
  // drawn over a page with a pen, a mouse or (until a pen has been seen) a
  // finger; any other touch turns the page.
  //
  // Moved from the 0.6.2 viewer (`Viewer.svelte`), bodies kept.  What changed
  // is what a page is: the reading is the piece's one live drawing, and where
  // its bars are is measured off each drawn page (`Page.staffBoxes`) instead
  // of read from the server's index of pictures it drew.  A bar the edits not
  // sent yet put in has no stored number and carries no marking.
  import { afterFrame } from "../../lib/after.svelte";
  import { density } from "../../lib/density.svelte";
  import { AFTER_PRESS, whenQuiet } from "../../lib/quiet";
  import type { Snippet } from "svelte";
  import { flushSync, tick, untrack } from "svelte";
  import { wheelTimes } from "../../lib/pc";
  import { api, go, shell } from "../../lib/client.svelte";
  import { holdFull, isFull, onFull, setFull, staysFull, steady } from "../../lib/fullscreen";
  import { shapeSeen } from "../../lib/offline/link.svelte";
  import { describe, type Action, type Hint } from "../../lib/history";
  import { flat, simplify, strokePath, type Pt } from "../../lib/ink";
  import {
    barRect, barUnder, bounds, clampSize, drawnFor, foldAt, newId, scaledBy,
    topAt, type Marking, type Placed, type Put, type Rect, type Text, type View,
  } from "../../lib/marks";
  import { off, offer, until } from "../../lib/measure.svelte";
  import { step as timed } from "../../lib/timing";
  import { picture, pictureNow, remembered, SCAN_WIDTH, scanPath, scanWidth, type Live, type Picked } from "../../lib/pages";
  import { inForce, standSize, surroundOf, type Prefs } from "../../lib/prefs";
  import { isSpan } from "../../lib/stamps";
  import { storedBars, type Preview } from "../../lib/editor";
  import type { Sound } from "../../lib/player";
  import {
    draws, dragTurns, gesture, penPicksUp, HIGHLIGHT_WIDTH, inkColour, keyAction, leafOf, leaves, loadSettings, saveBookmark,
    saveSettings, screenOf, screens, turn, used, WHOLE, WIDTH_UNIT, zoneAt, zoomed, loadBookmark, type Leaf, type Zoom,
  } from "../../lib/viewer";
  import type { Entries, Entry } from "../../lib/piece/entries.svelte";
  import type { PlayPlace } from "../../lib/piece/handover";
  import { aheadPages, aspectOf, boxesHere, readyPages } from "../../lib/piece/stack";
  import { pagesIn, pagesKnown, surfaceIn } from "../../lib/piece/surface";
  import { paperOf as partOn, soundPath } from "../../lib/piece/papers";
  import { firstStoredOn, Places } from "../../lib/piece/places.svelte";
  import { pickBox, spanInHand, stampInHand } from "../../lib/piece/inhand";
  import { nowhere, press, put as putOn, settle as settleLoose, type Pressed } from "../../lib/piece/putting";
  import { keepOut } from "../../lib/piece/pastlayer";
  import { feels, type Felt } from "../../lib/piece/felt";
  import Listen from "../edit/Listen.svelte";
  import type { Drawing } from "../../lib/piece/drawing.svelte";
  import type PageStack from "./PageStack.svelte";
  import type { PageExtras } from "./PageStack.svelte";
  import type { PageMarks, PageTones } from "./Page.svelte";
  import type { Span } from "../../lib/piece/stack";
  import PlayPanels, { type Panel } from "./PlayPanels.svelte";
  import PlayTools, { type Tool } from "./PlayTools.svelte";
  import PlayBarTools from "./PlayBarTools.svelte";
  import { barsOnPages, followedBar } from "../../lib/piece/playalong";
  import SetCard from "./SetCard.svelte";

  let { entries, stack, active, opens = active, still = false, check = false, checkPage = 1, checkMarks = null, bar, foot, children }: {
    entries: Entries; stack: ReturnType<typeof PageStack> | undefined; active: boolean;
    /** An older version of the piece, played as it is (`OlderVersion`, over
     *  the piece's own stand): nothing is drawn on it, no place is kept, and
     *  the measuring run and the whole screen are the piece's own stand's. */
    still?: boolean;
    /** The piece is opened now, Play or not: Edit shows the same drawing. */
    opens?: boolean;
    /** Check shows the stand's pages: the reading, one page a screen, not held
     *  closer and never half turned.  Play's place is kept for its return. */
    check?: boolean;
    /** The page of the reading Check opens on where Play shows the original. */
    checkPage?: number;
    /** What Check puts on every page of the reading: its colours and its taps. */
    checkMarks?: { tones: PageTones; ontapbar: (bars: Span, staff: number, extend?: boolean, page?: number) => void } | null;
    /** The piece's bar, given what Play puts in it and the line under the title. */
    bar: Snippet<[{ tools: Snippet; sub: string; away: boolean }]>;
    /** What stands at the foot of the screen, given whether the bar is shown
     *  (it comes and goes with the same tap): the older version's strip. */
    foot?: Snippet<[boolean]>;
    /** The pages (`PageStack`), laid under what the stand puts over them. */
    children: Snippet;
  } = $props();

  const setlistId = untrack(() => entries.setlistId), pieceId = untrack(() => entries.pieceId);
  const pieces = $derived(entries.list);
  const effs = $derived(entries.effs);
  let settings = $state(loadSettings());
  let trying = $state<number | null>(null);   // a part-turn amount being dragged, not yet set
  let at = $state(0);                       // the first leaf of the screen shown
  let half = $state(false);
  // The bar is away when a piece opens into Play, the music first (the owner,
  // 2026-12-07: "Top bar should not show when a piece opens into play"); a tap
  // brings it.  Opened in Edit or Check, the bar was just used to come here, so
  // it is there on the first change to Play.  An older version opens with it:
  // its strip is what says it is not the current one, and holds the way back.
  let chrome = $state(untrack(() => !active || still));
  let panel = $state<Panel>(null);
  let tool = $state<Tool>("none");
  let stageW = $state(0), stageH = $state(0);
  let stage: HTMLDivElement | undefined = $state();
  let frame: HTMLDivElement | undefined = $state();
  // The page held closer: while two fingers do it, and as it was let go.
  let zoom = $state.raw<Zoom>(WHOLE);
  let full = $state(isFull());
  let pictures = $state(0);                 // counts pictures arriving, to draw them when they do
  let selected = $state<string | null>(null);
  let penSeen = $state(false);
  let told = $state("");                    // what the last undo or redo did, said in a line

  // What is being drawn or moved right now.
  let workLeaf = $state(-1);
  let live = $state.raw<Live | null>(null);
  let ghost = $state.raw<Placed[]>([]);
  let hide = $state.raw<Set<string> | null>(null);
  // (`on`, `replaces`: asked for, so that they stay the very objects they are)
  let writing = $state<{ on: () => Loc; replaces: () => Text | null; x: number; y: number; left: number; top: number; px: number; value: string } | null>(null);

  $effect(() => { saveSettings($state.snapshot(settings)); });

  // ------------------------------------------------------------ what is shown

  const landscape = $derived(stageW > stageH);
  /** The surface an entry shows: in Check the reading, wherever it has one. */
  const surfaceOf = (e: Entry) => surfaceIn(e, check);
  const pagesOf = (e: Entry) => pagesIn(e, check);
  const all = $derived(leaves(pieces.map(pagesOf), effs.map((v) => v.card)));
  // The entry whose settings are in force, as a state written when it changes.
  // `cur` derived straight from `at` was marked on every turn, and with it all
  // that reads the paper, fit or step: every marking's colour on the page,
  // once for each path (`tools/marks.mjs`, the stress part, 2026-12-08).
  const atEntry = $derived(all[Math.min(at, Math.max(all.length - 1, 0))]?.entry ?? 0);
  let curEntry = $state(untrack(() => atEntry));
  $effect.pre(() => {
    const now = atEntry;
    if (now !== untrack(() => curEntry)) curEntry = now;
  });
  const cur = $derived<Prefs>(effs[curEntry] ?? inForce(entries.prefsAll, setlistId || null, null).values);
  const two = $derived(!check && cur.two && landscape && cur.fit === "page");
  const list = $derived(screens(all, two, cur.step === "one"));
  const screen = $derived(screenOf(list, Math.min(at, Math.max(all.length - 1, 0))));
  const shown = $derived(list[screen] ?? []);
  const leaf = $derived<Leaf | null>(all[shown[0]] ?? null);
  const entry = $derived(leaf ? pieces[leaf.entry] ?? null : null);
  const halves = $derived(!check && cur.step === "part" && !two && cur.fit === "page" && tool === "none");
  const night = $derived(cur.paper === "night");
  const profile = $derived(entry ? entries.prof(entry) : entries.print(cur));
  // Where a part turn cuts: how far down the page, and how far down the screen.
  const fold = $derived.by(() => {
    const target = (trying ?? cur.part) / 100;
    // Only a part turn cuts (`half`, the cut shown: both need `halves`): otherwise
    // `foldAt` looked through every staff of the piece on every turn, 1.5 ms of
    // a turn on the tablet's stress part (2026-12-08).
    if (!halves) return { f: target, px: stageH * target };
    const next = all[list[screen + 1]?.[0] ?? -1];
    if (!leaf || leaf.kind !== "page") return { f: target, px: stageH * target };
    const e = pieces[leaf.entry];
    const after = next?.kind === "page" ? next : null;
    const index = e?.surface === "score" && after && after.entry === leaf.entry ? indexOf(e) : null;
    const f = after ? foldAt(index, leaf.page, after.page, target, cur.snap) : target;
    const s = size(aspectOfLeaf(after ?? leaf), 1);
    return { f, px: (stageH - s.height) / 2 + f * s.height };
  });
  // The cut is shown while it is being set, not only while a page is half turned.
  const foldShown = $derived(half || (panel === "view" && halves && leaf?.kind === "page"));

  // Where the bars are on each drawn page (`places.svelte.ts`): measured once
  // a page is in the document, and only where something is placed by bar.
  const places = new Places();
  const indexOf = (e: Entry) => places.indexOf(e);
  const viewOf = (e: Entry, page: number) => places.viewOf(e, page);
  const layoutOf = (e: Entry) => places.layoutOf(e);
  const needsPlaces = (e: Entry | undefined | null): boolean => !!e && e.surface === "score" && !!e.drawing
    && (tool !== "none" || listening?.entry === e.n || (!!effs[e.n]?.doubts && e.doubts.length > 0) || places.marked(e));
  /** Measure where the bars are on a ready page, if anything needs them. */
  function measureLeaf(i: number) {
    if (gone) return;                       // asked a frame late, after the stand had gone
    const l = all[i];
    if (l?.kind !== "page") return;
    const e = pieces[l.entry], p = e?.drawing?.now(l.page);
    if (!p || places.has(p) || !needsPlaces(e)) return;
    const got = stack?.sheet(i)?.staffBoxes(p.svg);
    // (kept in a task of its own: it places every marking of the piece again)
    if (got) later(() => { if (!gone && !places.has(p)) places.keep(p, got); });
  }
  // A page about to be put on the screen, or one whose staves came with its picture: what is written on it is placed
  // now, so that it is there in the page's own frame.  (Any other waiting page is measured once it is drawn.)
  const putting_ = new Map<number, () => void>();
  const puttingOf = (i: number) => {
    let f = putting_.get(i);
    if (!f) putting_.set(i, (f = () => {
      const l = all[i], e = l?.kind === "page" ? pieces[l.entry] : null, p = l?.kind === "page" ? e?.drawing?.now(l.page) : null;
      if (gone || !e || !p || l?.kind !== "page" || !needsPlaces(e) || (!shown.includes(i) && !boxesHere(p.svg))) return;
      places.now(e, l.page);
    }));
    return f;
  };
  const later = (work: () => void) => requestAnimationFrame(() => setTimeout(work, 0));
  // Something now needs the places of the pages already drawn (a tool taken up, listening begun).
  $effect(() => {
    if (!needsPlaces(entry)) return;
    const near = [screen - 1, screen, screen + 1].flatMap((s) => list[s] ?? []);
    untrack(() => later(() => near.forEach(measureLeaf)));
  });
  function itemsOf(l: Leaf | undefined): Placed[] {
    const e = l?.kind === "page" ? pieces[l.entry] : null;
    if (!e || l?.kind !== "page") return [];
    const list = layoutOf(e).pages.get(l.page) ?? [];
    return e.surface === "score" && e.marks.loose.length ? withLoose(e, l.page, list) : list;
  }
  /** With what was drawn before it was known which bars the page holds (`Markings.loose`): where it was drawn. */
  function withLoose(e: Entry, page: number, list: Placed[]): Placed[] {
    const on = e.marks.loose.filter((one) => one.page === page && !e.hidden.includes(one.m.layer)), gone = new Set(e.marks.loose.flatMap((one) => one.removed));
    return same(`l${e.key}|${page}`, [...list.filter((p) => !gone.has(p.m.id)), ...on], (a, b) => a.length === b.length && a.every((p, k) => p === b[k]));
  }
  // And put in its bar as soon as that is known: the page measured, or the bars put in on it saved.
  $effect(() => {
    void places.rev;
    for (const e of pieces) {
      if (e.rev < 0 || !e.marks.loose.length || !e.drawing) continue;
      void e.drawing.shown;
      untrack(() => later(() => { if (!gone && settleLoose(places, e)) syncSoon(e.key); }));
    }
  });
  // Play's bar, kept once it has been made and moved aside while it is not seen.
  const barShown = $derived(chrome && tool === "none");
  const barAway = $derived(!barShown || !active);
  let barMade = $state(false);
  $effect(() => {
    if (barMade || entries.loading) return;
    if (barShown) { barMade = true; return; }
    return whenQuiet(() => { barMade = true; }, 1500, AFTER_PRESS);
  });
  // The tools for drawing too, after the bar.
  let trayMade = $state(false);
  $effect(() => {
    if (trayMade || !barMade || still) return;
    return whenQuiet(() => { trayMade = true; }, 500, AFTER_PRESS);
  });
  // (what it says of the place is left alone while it is aside: a turn writes nothing in it)
  let barSaid = "";
  const barSub = $derived.by(() => (barAway ? barSaid : (barSaid = where)));
  const unplaced = $derived(entry ? layoutOf(entry).unplaced : []);

  const screen_ = window.screen;
  function pathOf(l: Leaf): string | null {
    const e = l.kind === "page" ? pieces[l.entry] : null;
    if (!e || surfaceOf(e) !== "scan" || l.kind !== "page") return null;
    return scanPath(e.pieceId, l.page, shell ? SCAN_WIDTH : scanWidth(Math.max(screen_.width, screen_.height), devicePixelRatio));
  }
  function aspectOfLeaf(l: Leaf): number {
    const path = pathOf(l);
    void pictures;
    const have = path ? pictureNow(path) : null;
    if (have) return have.aspect;
    const d = l.kind === "page" ? pieces[l.entry]?.drawing : null;
    const p = d && l.kind === "page" ? d.now(l.page) ?? [...d.shown.values()][0] : null;
    return (p && aspectOf(p.svg)) || 1.414;
  }
  /** A leaf's size on the stand, from its shape and how many share its screen. */
  const size = (aspect: number, count: number, room = { w: stageW, h: stageH }) => standSize(cur, aspect, { width: room.w, height: room.h }, two, count);
  const doubtsOf = (l: Leaf): Rect[] => (l.kind === "page" && effs[l.entry]?.doubts && pieces[l.entry] ? places.doubtsOn(pieces[l.entry], l.page) : []);

  // Pictures of the original: the screens either side first, then everything
  // being played, one at a time while nothing else is happening.
  let fetching = 0;
  function want(l: Leaf | undefined): Promise<unknown> | null {
    const path = l ? pathOf(l) : null;
    if (!path || pictureNow(path)) return null;
    return picture(api, path).then(() => { pictures++; }, () => { pictures++; });
  }
  $effect(() => {
    const near = [screen, screen + 1, screen - 1, screen + 2].flatMap((s) => list[s] ?? []).map((i) => all[i]);
    const rest = all.slice();
    const run = ++fetching;
    (async () => {
      await Promise.all(near.map((l) => want(l)));
      for (const l of rest) {
        if (run !== fetching) return;
        const waiting = want(l);
        if (waiting) { await waiting; await new Promise((r) => setTimeout(r, 30)); }
      }
    })();
    return () => { fetching++; };
  });

  // Where the player is, kept on this device.
  $effect(() => {
    if (still || entries.loading || !leaf || leaf.kind !== "page" || !entry?.piece || surfaceOf(entry) !== entry.surface) return;
    // (on the original, the bar last seen on the reading stays: Edit opens there)
    const on = entry.surface === "score", had = on ? null : loadBookmark(entry.piece.id), paper = on ? partOn(entry.drawing, leaf.page) : had?.paper;
    saveBookmark(entry.piece.id, { surface: entry.surface, page: leaf.page,
      bar: on ? firstStoredOn(entry, leaf.page) : had?.bar ?? null, hidden: entry.hidden, ...(paper ? { paper } : {}) });
  });

  // ------------------------------------------------------------- one page's extras
  //
  // A turn must hand the pages that stay the very same objects (carried from
  // Task 8: on the tablet a turn is 24 ms), so each is kept per leaf and given
  // again while nothing in it changed.
  const memo = new Map<string, unknown>(), NONE: never[] = [];
  function same<T>(key: string, value: T, equal: (a: T, b: T) => boolean): T {
    const was = memo.get(key) as T | undefined;
    if (was !== undefined && equal(was, value)) return was;
    memo.set(key, value);
    return value;
  }
  const rectsEqual = (a: Rect[], b: Rect[]) => a.length === b.length && a.every((r, k) => r.x0 === b[k].x0 && r.y0 === b[k].y0 && r.x1 === b[k].x1 && r.y1 === b[k].y1);
  const told_ = new Map<number, () => void>();
  const presentedOf = (i: number) => {
    let f = told_.get(i);
    if (!f) told_.set(i, (f = () => later(() => measureLeaf(i))));
    return f;
  };
  /** What Play puts on a leaf (`PageStack`). */
  export function perPage(i: number): PageExtras {
    const l = all[i];
    const paper = l ? effs[l.entry]?.paper ?? cur.paper : cur.paper;
    if (!l || l.kind === "card") return { size, paper, card };
    const e = pieces[l.entry];
    const items = off["no-markings"] ? NONE : itemsOf(l);
    const mine = workLeaf === i;
    const marks: PageMarks = same(`m${i}`, { items, hide: mine ? hide : null, ghost: mine ? ghost : NONE, live: mine ? live : null,
      picked: shown.includes(i) ? pickedOn(i) : null },
      (a, b) => a.items === b.items && a.hide === b.hide && a.ghost === b.ghost && a.live === b.live
      && JSON.stringify(a.picked) === JSON.stringify(b.picked));
    const doubts = same(`d${i}`, doubtsOf(l), rectsEqual);
    const heardNow = heardOn(l);
    const heard = same(`h${i}`, heardNow, (a, b) => a === b || (!!a && !!b && rectsEqual([a], [b])));
    const out: PageExtras = { size, paper, marks, doubts, heard, onpresented: presentedOf(i), onputting: puttingOf(i) };
    if (e && surfaceOf(e) === "scan") {
      void pictures;
      const path = pathOf(l), got = path ? pictureNow(path) : null;
      out.scan = same(`s${i}`, { picture: got, problem: path ? "" : "This page cannot be shown." }, (a, b) => a.picture === b.picture && a.problem === b.problem);
    } else {
      out.drawing = e?.drawing ?? null;
      if (check && checkMarks) { out.tones = checkMarks.tones; out.ontapbar = checkMarks.ontapbar; }
    }
    return out;
  }

  /** The drawing a leaf is a page of, for the pages got ready far ahead. */
  export function drawingAt(i: number): Drawing | null {
    const l = all[i], e = l?.kind === "page" ? pieces[l.entry] : null;
    return e && surfaceOf(e) !== "scan" ? e.drawing : null;
  }
  /** What PageStack is given: the leaves and where the stand is. */
  export function layout() {
    if (check) return { leaves: all, list, screen, half: false, fold: null, zoom: WHOLE, drawing: entry?.drawing ?? null };
    return { leaves: all, list, screen, half, fold: half ? fold.px : null, zoom, drawing: entry?.drawing ?? null };
  }

  // Check shows the stand's pages one a screen: where Play shows the
  // original, the reading at `checkPage`; back in Play, the original where it
  // was, or the reading where Check turned it to (a half turn kept if not).
  let played = { at: 0, half: false, entry: 0, scan: false };     // Play's place, while Play's
  $effect.pre(() => {
    if (!check && leaf) { const now = { at, half, entry: leaf.entry, scan: entry?.surface === "scan" }; untrack(() => { played = now; }); }
  });
  let playBack: typeof played | null = null;
  let checkFrom = 0;                        // the leaf Check opened on: turned from, Play follows
  let owed = $state(false);                 // Check's first page waits for the reading to know its pages
  $effect.pre(() => {
    const on = check;
    untrack(() => {
      if (on && !playBack) {
        playBack = played;
        half = false;
        if (played.scan) { at = leafOf(all, played.entry, checkPage); owed = !!entry && !pagesKnown(entry); }
        checkFrom = at;
      } else if (!on && playBack) {
        const back = playBack;
        playBack = null;
        if (back.scan) at = back.at;
        else if (at === checkFrom) { at = back.at; half = back.half; }
      }
    });
  });
  // The reading's pages known: to the page of the bar last seen, unless Check was turned meanwhile.
  $effect.pre(() => {
    if (!owed || !check || !entry || !pagesKnown(entry)) return;
    untrack(() => {
      owed = false;
      if (at !== checkFrom || !entry) return;
      const last = entry.piece ? loadBookmark(entry.piece.id) : null, bar = last?.bar ?? null;
      at = checkFrom = leafOf(all, leaf?.entry ?? 0, (bar === null ? null : entries.pageOfStored(entry, bar, last?.paper)) ?? 1);
    });
  });
  /** Opened straight into Check: a piece left on its original is there again in Play. */
  function openedInCheck(entryAt: number, page: number) {
    const e = pieces[entryAt];
    if (!check || !playBack || e?.surface !== "scan") return;
    const inPlay = leaves(pieces.map((p) => pagesIn(p, false)), effs.map((v) => v.card));
    playBack = { at: leafOf(inPlay, entryAt, page), half: false, entry: entryAt, scan: true };
    at = checkFrom = leafOf(all, entryAt, 1);
    owed = true;
  }
  /** Check's turns: the stand's, from the top of the page turned to. */
  export async function turnBy(by: 1 | -1) {
    await step(by);
    const box = stack?.scrollBox();
    if (box && check) box.scrollTop = 0;
  }

  // ------------------------------------------------------------------ turning

  const calm = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const settle = (from: number, to: number | null, direction: 1 | -1, startX = 0, kind: Prefs["animation"] = cur.animation) =>
    stack?.settle(from, to, direction, startX, kind);
  const stopMoving = () => stack?.stop();

  // A turn made ready is shown before anything else is done: what it changes
  // here is owed until its frame is drawn, or until something asks for it.
  let owes: { work: () => void; off: () => void } | null = null;
  function settleTurn() {
    const was = owes;
    owes = null;
    if (was) { was.off(); was.work(); }
  }
  let turnsShown = $state(0);
  $effect(() => {
    const a = stack, kind = cur.animation;
    void turnsShown; void screen; void list; void stageW; void stageH; void density.now;
    if (!a || !(active || check) || half || halves || zoom.z > 1 || entries.loading || !placed || tool !== "none") return;
    let off = () => {};
    // (a page either side still being drawn: asked again, a few times, until it is there)
    const ask = (left: number) => { off = whenQuiet(() => { if (!untrack(() => a.prepareTurns(kind)) && left) ask(left - 1); }, 150 + 150 * (10 - left), 250); };
    ask(10);
    return () => { off(); a.forgetTurns(); };
  });

  async function step(direction: 1 | -1, startX = 0) {
    timed("turn: asked");
    settleTurn();
    if (writing) commitText();
    const box = stack?.scrollBox();
    if (cur.fit === "width" && !two && box && box.scrollHeight > box.clientHeight + 2) {
      // A page as wide as the screen is read a screenful at a time.
      const room = direction === 1 ? box.scrollHeight - box.clientHeight - box.scrollTop : box.scrollTop;
      if (room > 2) { box.scrollTop += direction * box.clientHeight * 0.88; return; }
    }
    const next = turn({ screen, half }, direction, list, all, halves);
    if (next.screen === screen && next.half === half) { if (startX) settle(screen, null, direction, startX); return; }
    const moved = next.screen !== screen;
    if (moved && !half && !next.half && !startX && stack?.turnAhead(screen, next.screen, direction, () => { turnsShown++; })) {
      await new Promise<void>((done) => {
        const work = () => {
          chrome = false; panel = panel === "list" ? panel : null;
          selected = null; whole();
          at = list[next.screen]?.[0] ?? at;
          flushSync();
          stack?.turned();
          done();
        };
        owes = { work, off: afterFrame(() => { owes = null; work(); }) };
      });
      return;
    }
    chrome = false; panel = panel === "list" ? panel : null;
    selected = null; whole();
    if (moved && !half && !next.half) settle(screen, next.screen, direction, startX);
    else stopMoving();
    at = list[next.screen][0];
    half = next.half;
    if (moved) await tick(); // (`cur` is the entry turned to after it: set by a pre-effect)
    if (moved && cur.fit === "width") {
      // The stage scrolls, not each screen (carried from Task 8): the page
      // turned to begins at its top, or at its foot going back.
      const fresh = stack?.scrollBox();
      if (fresh) fresh.scrollTop = direction === 1 ? 0 : fresh.scrollHeight;
    }
  }

  function jump(leafIndex: number) {
    settleTurn();
    stopMoving();
    at = Math.max(0, Math.min(leafIndex, all.length - 1));
    half = false; selected = null; whole();
  }

  /** Go to a bar of an entry, by its number in the stored version: on the
   *  original, to the page of it the reading says the bar is on.  `known`, its
   *  page where whoever asks knows it (of several printed parts, the part's own);
   *  `paper`, which of those the bar is in. */
  export function goToBar(entryIndex: number, stored: number | null, known: number | null = null, paper = 0) {
    const e = pieces[entryIndex], p = e?.drawing ? [...e.drawing.shown.values()][0] : null;
    if (!e) return;
    const page = known ?? (e.surface === "scan" ? (stored !== null && p?.scan_pages[Math.max(0, storedBars(p, e.versionId).indexOf(stored))]) || 1 : stored === null ? 1 : entries.pageOfStored(e, stored, paper) ?? 1);
    jump(leafOf(all, entryIndex, page));
  }

  /** Where Play is, for the mode that comes next; and how large a page of the reading is shown alone there. */
  export function place(): PlayPlace {
    // (until the stand has turned to the entry it opens on, that entry: not
    // the first, which a set list's leaves begin with while they are made)
    if (!placed) return { entry: entries.start, page: 1, surface: "score", zoom: WHOLE, two: false, card: false };
    return { entry: leaf?.entry ?? 0, page: leaf?.kind === "page" ? leaf.page : 1, surface: entry ? surfaceOf(entry) : "score", zoom: check ? WHOLE : zoom, two,
      card: leaf?.kind === "card" };
  }
  /** The bar over the page, and whether Play shows it: a change of mode brings it in or takes it away (`ahead.ts`). */
  export function topBar(): { el: HTMLElement | null; shown: boolean } { return { el: frame?.querySelector<HTMLElement>(":scope > .top") ?? null, shown: barShown && barMade }; }
  export function deskSize() { return { size: (aspect: number) => size(aspect, two ? 2 : 1, deskRoom), paper: cur.paper }; }

  /** Before another mode: a text box committed, a drag let go, a pinch ended
   *  at the whole page, listening stopped, markings not yet sent sent (no other request). */
  export function leave() {
    settleTurn();
    if (writing) commitText();
    keepInHand();
    cancelWork();
    // A pinch cut short by the change leaves the page whole.
    if (pinch || zoom.z < 1.08) whole();
    pinch = null; touches.clear();
    stopListening();
    for (const e of entries.list) if (e.piece && e.marks.pending.length) e.marks.sync(entries.sender(e));
  }

  // -------------------------------------------------------------- listening

  // The piece on the stand played back: the bar that sounds is marked, and the
  // pages follow it.  A tap on a bar goes on from there.
  let listening = $state<{ entry: number; versionId: string; paper: number } | null>(null);     // (of several printed parts, the one on the stand)
  let heard = $state<number | null>(null);      // the bar drawn for the one that sounds
  let goOn = $state<number | null>(null);       // where to begin: the bar tapped, or the one it was stopped in
  let listen: ReturnType<typeof Listen> | undefined = $state();
  let turned = 0;                               // the page it last turned to: who turns on from there is let be

  async function startListening() {
    settleTurn();
    if (!entry?.versionId || !leaf) return;
    listening = { entry: leaf.entry, versionId: entry.versionId, paper: leaf.kind === "page" && entry.surface === "score" ? partOn(entry.drawing, leaf.page) : loadBookmark(entry.pieceId)?.paper ?? 0 };
    heard = goOn = null; turned = 0; panel = null;
    if (entry.surface === "scan" && canScore) setSurface("score");
    await tick();
    listen?.toggle();
  }
  function stopListening() { listening = null; heard = goOn = playingBar = null; }
  function firstShown(): number {
    const e = listening ? pieces[listening.entry] : null, l = all[shown.find((i) => all[i]?.kind === "page") ?? -1];
    if (!e || l?.kind !== "page") return 0;
    if (goOn !== null && shown.some((i) => { const s = all[i]; return s.kind === "page" && s.page === entries.pageOfStored(e, goOn!, listening!.paper); })) return goOn;
    return firstStoredOn(e, l.page) ?? 0;
  }
  async function sounds(measure: number | null) {
    playingBar = measure;
    if (measure === null) { goOn = heard ?? goOn; heard = null; return; }
    const e = listening ? pieces[listening.entry] : null, index = e ? indexOf(e) : null;
    if (!e) return;
    const paper = listening!.paper, bar = index ? drawnFor(index, measure, paper) : null;
    heard = bar ?? measure;
    const page = entries.pageOfStored(e, measure, paper);
    if (page !== null && page !== turned) {
      turned = page;
      const to = leafOf(all, listening!.entry, page);
      if (!shown.includes(to)) { jump(to); chrome = false; }
    }
    const rect = index && heard !== null ? barRect(index, heard, paper) : null;
    if (rect && cur.fit === "width" && !two) {
      await tick();
      const box = stack?.scrollBox(), paper = stack?.pageEl();
      if (!box || !paper) return;
      const r = paper.getBoundingClientRect(), b = box.getBoundingClientRect();
      const top = r.top - b.top + box.scrollTop + rect.y0 * r.width, foot = r.top - b.top + box.scrollTop + rect.y1 * r.width;
      if (top < box.scrollTop || foot > box.scrollTop + box.clientHeight - 70) box.scrollTo({ top: Math.max(0, top - 40), behavior: "smooth" });
    }
  }
  function heardOn(l: Leaf): Rect | null {
    if (!listening || l.kind !== "page" || l.entry !== listening.entry) return null;
    const e = pieces[l.entry], index = e ? indexOf(e) : null, b = heard ?? goOn, rect = index && b !== null ? barRect(index, b, listening.paper) : null;
    return rect && rect.page === l.page ? rect : null;
  }
  const paperOf = (i: number) => stack?.element(i)?.querySelector<HTMLElement>(".paper") ?? null;
  /** A tap while listening: on a bar, it goes on from there. */
  function tappedBar(x: number, y: number): boolean {
    const e = listening ? pieces[listening.entry] : null, index = e ? indexOf(e) : null;
    if (!index) return false;
    for (const i of shown) {
      const l = all[i], r = paperOf(i)?.getBoundingClientRect();
      if (l.kind !== "page" || l.entry !== listening!.entry || !r) continue;
      const b = partOn(e!.drawing, l.page) === listening!.paper ? barUnder(index, l.page, (x - r.left) / r.width, (y - r.top) / r.width) : null;
      if (b !== null) { goOn = b; listen?.seek(b); return true; }
      if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) { chrome = !chrome; return true; }      // no tap on the page turns it now
    }
    return false;
  }
  // ------------------------------------------------------------ the keys

  // The Instruments tab's keys under the music, to play along (`PlayKeys`):
  // loaded the first time they are opened, and nothing of them before.
  let keysOpen = $state(false), keysMade = $state(false);
  let keysHigh = $state(0);
  /** The bar's own height: on the tablet it is two rows, and what is said under it stood behind it. */
  let barHigh = $state(0);
  let playingBar = $state<number | null>(null);     // the stored bar playback is in
  let listenPlaying = $state(false);
  const keysInView = $derived.by(() => {
    const e = entry, l = leaf;
    if (!keysMade || !e || l?.kind !== "page") return null;
    const pages = shown.map((i) => all[i]).filter((x): x is Extract<Leaf, { kind: "page" }> => x.kind === "page" && x.entry === l.entry).map((x) => x.page);
    return barsOnPages(e, pages);
  });
  const keysBar = $derived(followedBar({ playback: !!listening, playing: playingBar, stopped: goOn, inView: keysInView }));
  // The printed part on the stand: the one heard, of several.
  const onStand = $derived(leaf?.kind === "page" && entry?.surface === "score" ? partOn(entry.drawing, leaf.page) : 0);
  $effect(() => { const paper = onStand; if (listening && !listenPlaying && leaf?.kind === "page" && paper !== listening.paper) untrack(() => { listening = { ...listening!, paper }; heard = goOn = null; turned = 0; }); });
  function toggleKeys() { keysOpen = !keysOpen; keysMade ||= keysOpen; }
  const transport = {
    play: () => { if (!listening) void startListening(); else if (!listenPlaying) void listen?.toggle(); },
    stop: () => listen?.stop(),
    playing: () => listenPlaying,
  };

  // Another piece of the set list, or a pen taken up, ends it.
  $effect(() => { if (listening && (tool !== "none" || (leaf && leaf.entry !== listening.entry))) untrack(stopListening); });

  function close() {
    syncAll();
    go(setlistId ? `setlists/${setlistId}` : "library");
  }

  function onkeydown(e: KeyboardEvent) {
    if (!active) return;
    const target = e.target as HTMLElement | null;
    if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT")) return;
    if (e.ctrlKey || e.metaKey) {
      if (tool !== "none" && e.key.toLowerCase() === "z") { e.preventDefault(); if (e.shiftKey) panels?.redo(); else panels?.undo(); }
      else if (tool !== "none" && e.key.toLowerCase() === "y") { e.preventDefault(); panels?.redo(); }
      return;
    }
    if (e.altKey) return;
    if ((e.key === "Delete" || e.key === "Backspace") && selected) { e.preventDefault(); tray?.removeSelected(); return; }
    const action = keyAction(e.key, e.shiftKey, cur.keys, cur.keysSwap);
    if (!action) return;
    // A button that has the focus is not pressed by the pedal: the page turns.
    e.preventDefault();
    if (action === "next") step(1);
    else if (action === "previous") step(-1);
    else if (action === "first") jump(0);
    else if (action === "last") jump(all.length - 1);
    else if (action === "goto") { panel = "goto"; chrome = true; }
    else if (panel) panel = null;
    else if (tool !== "none") stopAnnotating();
    else close();
  }

  // --------------------------------------------------------- the screen itself

  $effect(() => {
    if (!stage) return;
    const watch = new ResizeObserver(() => { if (!roomHeld) readRoom(); });
    watch.observe(stage);
    return () => watch.disconnect();
  });
  const readRoom = () => { if (stage) { stageW = stage.clientWidth; stageH = stage.clientHeight; } };
  // The drawing tools take room from the page and give it back.  They come and
  // go in the frame of the press, over the page's foot; the pages are fitted to
  // the new room in the next one.  Both at once were 60 ms of layout in the
  // press's own frame (PC at x6, 2026-12-22).
  let roomHeld = false, roomOff = () => {};
  function holdRoom() {
    roomOff();
    roomHeld = true; stack?.holdRoom(true);
    roomOff = afterFrame(() => { roomHeld = false; roomOff = () => {}; readRoom(); stack?.holdRoom(false); });
  }
  $effect(() => () => roomOff());
  // Edit's page, under the stand, is as large as the room without the tools: it
  // is never seen beside them, and sized with them it was laid out twice for nothing.
  let deskRoom = $state.raw({ w: 0, h: 0 });
  $effect.pre(() => {
    const w = stageW, h = stageH;
    if (roomHeld || (tool !== "none" && active)) return;   // (held: the room is still the tools's)
    untrack(() => { if (deskRoom.w !== w || deskRoom.h !== h) deskRoom = { w, h }; });
  });

  const measure = () => ({ width: frame?.clientWidth || innerWidth, height: frame?.clientHeight || innerHeight });
  // Only going full screen moves the screen's size (a tablet takes a few
  // frames to hide its bars): otherwise one frame, so the stand is laid out.
  // Waiting for three steady measurements every time was 170-180 ms of every
  // open on the owner's tablet, already full screen (2026-12-11).
  async function settled() {
    if (settings.full && !staysFull() && await setFull(true)) await steady(measure, { width: window.screen.width, height: window.screen.height });
    else await new Promise((r) => requestAnimationFrame(() => r(null)));
  }
  // Opened the first time Play is shown: Edit and Check opened straight from
  // a link do not wait for the stand's drawing, nor pay for it (Task 9 fix round 1).
  let opened = false, placed = $state(false);
  $effect(() => {
    if (opened || !frame || !opens) return;
    opened = true;
    untrack(() => { entries.open(measure, settled, entries.start).then((got) => { if (!gone) { at = leafOf(all, got.entry, got.page); openedInCheck(got.entry, got.page); placed = true; } }); });
  });
  $effect(() => { entries.onprefs = (take) => { void remap(take); }; return () => { entries.onprefs = null; }; });
  let gone = false; $effect(() => () => { gone = true; });     // gone: what is answered late is nobody's
  // A piece of a set list is drawn once a turn can reach it (`Entries.reach`), not at open.
  // (and the pages got ready far ahead of a turn: the piece after, the one before, and further where they are short)
  const reaching = $derived([...new Set([...readyPages(list, all, screen, half).map((r) => r.entry),
    ...aheadPages(list, all, screen, 1).far.map((l) => all[l].entry)])].join());
  $effect(() => { void pieces; const near = reaching.split(",").map(Number);
    if (!entries.loading) untrack(() => entries.reach(leaf?.entry ?? 0, near)); });
  // Turned round, or a window made another size: the pages are laid out again
  // once it has settled, and never while something is written on them.
  let frames = $state(0);
  $effect(() => {
    if (!frame) return;
    const watch = new ResizeObserver(() => { frames++; });
    watch.observe(frame);
    return () => watch.disconnect();
  });
  $effect(() => {
    void frames;
    if (entries.loading || entries.fatal || tool !== "none") return;
    const wait = setTimeout(() => untrack(() => { reshape(); }), 350);
    return () => clearTimeout(wait);
  });
  async function reshape() {
    const next = measure(), was = entries.sheet;
    if (next.width === was.width && next.height === was.height) return;
    await remap(() => {
      entries.sheet = next;
      shapeSeen(next);
      entries.reprint(next);
    });
  }

  async function remap(change: () => void | Promise<void>) {
    settleTurn();
    // Keep the player on the same music while what is turned through changes.
    const l = leaf, e = entry;
    const bar = l?.kind === "page" && e?.surface === "score" ? firstStoredOn(e, l.page) : null, paper = l?.kind === "page" ? partOn(e?.drawing, l.page) : 0;
    const was = e?.surface;
    await change();
    await tick();
    if (!l || !e) return;
    const now = pieces[l.entry];
    let page = l.kind === "page" ? l.page : 1;
    if (now && now.surface !== was) page = 1;
    if (now?.surface === "score" && was === "score" && bar !== null && now.drawing) {
      // a drawing in another print knows where its pages begin once one is here
      if (!now.drawing.starts.length) await now.drawing.want(page).catch(() => {});
      page = entries.pageOfStored(now, bar, paper) ?? 1;
    }
    at = l.kind === "card" ? all.findIndex((x) => x.kind === "card" && x.entry === l.entry) : leafOf(all, l.entry, page);
    if (at < 0) at = 0;
    half = false;
  }

  function setSurface(surface: "score" | "scan") {
    if (!leaf || !entry || entry.surface === surface) return;
    const i = leaf.entry;
    selected = null;
    remap(() => entries.patch(i, { surface }));
  }

  $effect(() => { if (chrome && !entries.loading) untrack(() => { entries.refreshUnread(); }); });

  async function fullscreen() {
    if (!(await setFull(!full))) told = shell ? "The whole screen could not be taken." : "This browser did not allow full screen.";
  }
  $effect(() => {
    const stop = onFull((on) => { full = on; });
    // However this is left, what comes after has its bars back (another piece has the whole screen still).
    const leave = untrack(() => still) ? () => {} : holdFull();
    return () => { stop(); leave(); };
  });

  // ------------------------------------------------------------------ closer
  //
  // Two fingers hold a page closer, in the hand and while writing on it, and
  // one finger then moves it.  Only the picture is scaled, so nothing that
  // works out where a pen is has to know: it asks where the page is.  A page
  // half turned is never held closer (carried from Task 8).
  const whole = () => { zoom = WHOLE; };
  const around = () => {
    const box = stack?.scrollBox();
    return { width: stageW, height: stageH, tall: box?.querySelector<HTMLElement>(".zoomer")?.offsetHeight || stageH, scroll: box?.scrollTop ?? 0 };
  };
  const touches = new Map<number, { x: number; y: number }>();
  let pinch: { from: { x: number; y: number }; apart: number; was: Zoom } | null = null;
  function fingers() {
    const box = stage!.getBoundingClientRect(), [a, b] = [...touches.values()];
    return { middle: { x: (a.x + b.x) / 2 - box.left, y: (a.y + b.y) / 2 - box.top }, apart: Math.max(20, Math.hypot(a.x - b.x, a.y - b.y)) };
  }
  /** Barely held closer is the whole page: asked once a pinch or the wheel has stopped. */
  const snap = () => { if (zoom.z < 1.08) whole(); };
  function letGo() {
    pinch = null;
    snap();
  }
  let wheelRest: ReturnType<typeof setTimeout> | undefined;
  /** Closer or further with the buttons and the wheel, round a place on the stage.
   *  The wheel's steps are asked whether they are the whole page only once it
   *  rests: asked at every step, a slow turn of a smooth wheel or a touchpad
   *  (each step under 1.08) went back to the whole page every time, and only a
   *  fast one got the page closer (the owner on beta.13). */
  function zoomBy(times: number, round = { x: stageW / 2, y: stageH / 2 }, wheel = false) {
    if (writing) commitText();
    if (half) return;
    zoom = zoomed(zoom, round, round, times, around());
    clearTimeout(wheelRest);
    if (wheel) wheelRest = setTimeout(snap, 300);
    else letGo();
  }
  /** Ctrl and plus, minus or nought (`pc.zoomKey`): larger, smaller, the whole page. */
  export function zoomStep(dir: 1 | -1 | 0) {
    if (!active) return;
    if (dir === 0) whole();
    else zoomBy(dir > 0 ? 1.25 : 0.8);
  }
  function onwheel(e: WheelEvent) {
    if (!active || !stage || (!e.ctrlKey && !e.metaKey && zoom.z === 1)) return;
    e.preventDefault();
    const box = stage.getBoundingClientRect(), round = { x: e.clientX - box.left, y: e.clientY - box.top };
    if (e.ctrlKey || e.metaKey) zoomBy(wheelTimes(e.deltaY, e.deltaMode), round, true);
    else zoom = zoomed(zoom, round, { x: round.x - e.deltaX, y: round.y - e.deltaY }, 1, around());
  }

  // ---------------------------------------------------------------- markings

  let panels: ReturnType<typeof PlayPanels> | undefined = $state();
  let tray: ReturnType<typeof PlayTools> | undefined = $state();
  const syncTimers = new Map<string, ReturnType<typeof setTimeout>>();
  function syncSoon(key: string, wait = 500) {
    // At most one send in the wait: drawing fast does not put it off.
    if (syncTimers.has(key)) return;
    syncTimers.set(key, setTimeout(() => {
      syncTimers.delete(key);
      const e = pieces[entries.indexOf(key)];
      if (e) e.marks.sync(entries.sender(e));
    }, wait));
  }
  function syncAll() {
    if (still) return;
    for (const e of entries.list) if (e.piece) e.marks.sync(entries.sender(e));
  }

  const canDraw = $derived(!still && leaf?.kind === "page");
  function startAnnotating(first: Tool = "pen") {
    holdRoom();
    tool = first; chrome = false; panel = null; half = false;
  }
  function stopAnnotating() {
    if (writing) commitText();
    holdRoom();
    keepInHand();
    tool = "none"; selected = null; panel = null; overTools = false; cancelWork(); whole();
    syncAll();
  }
  /** What a pen or a mouse had drawn when the stroke was cut short, by the system or by the screen going: it was seen on
   *  the page, so it is kept.  (A finger's is not: a hand laid on the glass is cut short just so.) */
  function keepInHand() {
    const was = drag, at = ghost[0];
    if (!was || was.kind === "gesture" || !was.loc.kept) return;
    drag = null; penDown = false;
    if (was.kind === "ink") putInk(was);
    else if (at && was.kind === "stamp") putStamp(was.loc, at.x, at.y);
    else if (at && was.kind === "span") putSpan(was.loc, at.x, at.y, at.x2, at.y2);
  }
  function cancelWork() { live = null; ghost = []; hide = null; workLeaf = -1; drag = null; }

  /** Do one thing to a piece's markings.  It is a row of the piece's
   *  history, named from what it put on and took off (`hint` says why, where
   *  that cannot be told), and can be undone here or on another device. */
  function act(entryIndex: number, added: Marking[], removed: Marking[], hint?: Hint, page: number | null = leaf?.kind === "page" ? leaf.page : null) {
    const e = pieces[entryIndex];
    if (e) actOn(e, added, removed, hint, page);
  }
  function actOn(e: Entry, added: Marking[], removed: Marking[], hint: Hint | undefined, page: number | null) {
    told = "";
    e.marks.act({ added, removed }, { ...describe(added, removed, hint, page), surface: e.surface, page: hint === "unplaced" ? null : page });
    syncSoon(e.key);
  }

  /** A place on a page, and the page as it was at the press (`putting.ts`).  `kept`: a stroke cut short is kept (`keepInHand`). */
  type Loc = Pressed & { leaf: number; rect: DOMRect; kept: boolean };
  function locOf(i: number, el: HTMLElement): Loc | null {
    const l = all[i], e = l?.kind === "page" ? pieces[l.entry] : null;
    if (!e || l?.kind !== "page") return null;
    const at = press(places, e, l.page, stack?.sheet(i), (on, got) => later(() => { if (!gone && !places.has(on)) places.keep(on, got); }));
    return { ...at, leaf: i, rect: el.getBoundingClientRect(), kept: false };
  }
  function put(loc: Loc, one: Omit<Put, "page">, removed: Marking[] = [], hint?: Hint) {
    told = "";
    putOn(places, loc, stack?.sheet(loc.leaf), one, removed, hint);
    syncSoon(loc.e.key);
  }
  function locate(clientX: number, clientY: number, only = -1): Loc | null {
    let best: { el: HTMLElement; i: number; d: number } | null = null;
    for (const i of shown) {
      if (only >= 0 && i !== only) continue;
      const el = paperOf(i);
      if (!el) continue;
      const r = el.getBoundingClientRect();
      const dx = Math.max(r.left - clientX, 0, clientX - r.right), dy = Math.max(r.top - clientY, 0, clientY - r.bottom);
      const d = Math.hypot(dx, dy);
      if (!best || d < best.d) best = { el, i, d };
    }
    if (!best || (only < 0 && best.d > 0)) return null;
    return locOf(best.i, best.el);
  }
  const px = (loc: Loc, e: PointerEvent) => (e.clientX - loc.rect.left) / loc.rect.width;
  const py = (loc: Loc, e: PointerEvent) => (e.clientY - loc.rect.top) / loc.rect.width;

  function pickedOn(leafIndex: number): Picked | null {
    if (!selected) return null;
    const p = itemsOf(all[leafIndex]).find((x) => x.m.id === selected);
    return !p || (hide?.has(p.m.id) ?? false) ? null : pickBox(p);
  }

  type Drag =
    | { kind: "gesture"; id: number; x0: number; y0: number; t0: number; scroll0: number; scrolled: boolean; follows: -1 | 0 | 1; was?: Zoom }
    | { kind: "ink"; id: number; loc: Loc; points: Pt[]; highlighter: boolean }
    | { kind: "erase"; id: number; loc: Loc; gone: Map<string, Marking> }
    | { kind: "stamp"; id: number; loc: Loc }
    | { kind: "span"; id: number; loc: Loc; x0: number; y0: number }
    | { kind: "move"; id: number; loc: Loc; p: Placed; x0: number; y0: number; far: boolean }
    | { kind: "size"; id: number; loc: Loc; p: Placed; d0: number }
    | { kind: "end"; id: number; loc: Loc; p: Placed; which: "start" | "end" }
    | { kind: "text"; id: number; loc: Loc; x0: number; y0: number };
  let drag: Drag | null = null;
  let penDown = false;
  /** The tools' bar laid over the page: the stroke that picked up the pen is being drawn. */
  let overTools = $state(false);
  // (a pen lifted after Play stopped being shown is not seen: the bar is not left laid over the page)
  $effect(() => { if (!active) overTools = false; });
  /** Whether a drag across moves the page with it: only where a turn slides,
   *  and a turn is a whole screen. */
  const follows = () => cur.turnBy !== "tap" && cur.animation === "slide" && !calm && !halves && !half
    && !(cur.fit === "width" && !two) && !writing && zoom.z === 1;

  const inkWidth = () => settings.width * WIDTH_UNIT;

  /** Whether a press lands on the marking already picked: a handle, or its body. */
  function grab(e: PointerEvent, loc: Loc): Drag | null {
    if (!selected) return null;
    const p = itemsOf(all[loc.leaf]).find((x) => x.m.id === selected);
    const picked = pickedOn(loc.leaf);
    if (!p || !picked) return null;
    const x = px(loc, e), y = py(loc, e), reach = 22 / loc.rect.width;
    for (const h of picked.handles) {
      if (Math.hypot(x - h.x, y - h.y) > reach) continue;
      if (h.kind === "size") {
        const cx = (picked.rect.x0 + picked.rect.x1) / 2, cy = (picked.rect.y0 + picked.rect.y1) / 2;
        const ox = p.m.kind === "text" ? p.x : cx, oy = p.m.kind === "text" ? p.y : cy;
        return { kind: "size", id: e.pointerId, loc, p: { ...p, x2: ox, y2: oy }, d0: Math.max(Math.hypot(h.x - ox, h.y - oy), 1e-4) };
      }
      return { kind: "end", id: e.pointerId, loc, p, which: h.kind as "start" | "end" };
    }
    const r = picked.rect;
    if (x >= r.x0 && x <= r.x1 && y >= r.y0 && y <= r.y1) return { kind: "move", id: e.pointerId, loc, p, x0: x, y0: y, far: false };
    return null;
  }

  // The stand's presses come from the page box (`PageStack`'s), and are left
  // alone while it is the desk's: two handlers must not act on one press
  // (carried from Task 8).
  // (a press kept while the piece opened is given on by hand, `firstcover.svelte.ts`: its finger may be up by then)
  const capture = (box: HTMLElement | null | undefined, id: number) => { try { box?.setPointerCapture?.(id); } catch { /* the pointer is gone */ } };
  function onpointerdown(e: PointerEvent) {
    settleTurn();
    if (!active) return;
    if (e.pointerType === "pen") penSeen = true;
    const box = stack?.scrollBox();
    if (e.pointerType === "touch") {
      touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
      // A second finger: what the first began (a stroke, a page sliding) was not meant.
      if (touches.size === 2 && !penDown && !half && !writing && stage) {
        if (drag?.kind === "gesture" && drag.follows) { stack?.release(screen); stack?.release(screen + drag.follows); }
        cancelWork();
        capture(box, e.pointerId);
        const { middle, apart } = fingers();
        pinch = { from: middle, apart, was: zoom };
        return;
      }
      if (pinch) return;
    }
    // A hand resting on the glass before the pen came down (as a tablet is
    // held): what its touch began, a page sliding or scrolled or moved, was
    // not meant.  It is put back as it was, and the pen goes on to draw from
    // this first point; the hand's later moves and lift are not the pen's
    // (Task 22 review).
    if (e.pointerType === "pen" && drag?.kind === "gesture" && touches.has(drag.id)) letHandGo(drag, box);
    if (drag || (e.pointerType === "mouse" && e.button !== 0)) return;
    if (writing) { commitText(); return; }
    // A pen put on the page picks itself up and draws from this first point
    // (`penPicksUp`).  The tools' bar is made first, laid over the page while
    // this stroke is drawn (`overTools`): taking its room at once shrank the
    // page under the pen, and the stroke landed 15 px from where it was drawn
    // on 800 x 1280 (touch-walk).  It takes its room once the pen is lifted.
    if (penPicksUp(e.pointerType, tool, canDraw)) flushSync(() => { overTools = true; startAnnotating("pen"); });
    const drawing = tool !== "none" && draws(e.pointerType, penSeen, penDown, settings.finger);
    const loc = drawing ? locate(e.clientX, e.clientY) : null;
    capture(box, e.pointerId);
    if (!drawing || !loc) {
      // Anything that does not draw turns the page, as it does while reading.
      drag = { kind: "gesture", id: e.pointerId, x0: e.clientX, y0: e.clientY, t0: e.timeStamp,
               scroll0: box?.scrollTop ?? 0, scrolled: false, follows: 0, was: zoom };
      return;
    }
    if (e.pointerType === "pen") penDown = true;
    loc.kept = e.pointerType !== "touch";
    e.preventDefault();
    workLeaf = loc.leaf;
    const x = px(loc, e), y = py(loc, e);
    if (tool === "pen" || tool === "highlighter") {
      const pressure = e.pointerType === "pen" && tool === "pen" && e.pressure > 0 ? e.pressure : 0.5;
      drag = { kind: "ink", id: e.pointerId, loc, points: [[x, y, pressure]], highlighter: tool === "highlighter" };
      selected = null;
      drawLive();
    } else if (tool === "eraser") {
      drag = { kind: "erase", id: e.pointerId, loc, gone: new Map() };
      selected = null;
      erase(x, y);
    } else {
      const held = grab(e, loc);
      if (held) { drag = held; return; }
      if (tool === "select") {
        const hit = topAt(itemsOf(all[loc.leaf]), x, y, 14 / loc.rect.width);
        selected = hit?.m.id ?? null;
        if (hit) drag = { kind: "move", id: e.pointerId, loc, p: hit, x0: x, y0: y, far: false };
        else drag = { kind: "gesture", id: e.pointerId, x0: e.clientX, y0: e.clientY, t0: e.timeStamp, scroll0: box?.scrollTop ?? 0, scrolled: true, follows: 0, was: zoom };
      } else if (tool === "text") {
        drag = { kind: "text", id: e.pointerId, loc, x0: x, y0: y };
      } else if (isSpan(settings.stamp)) {
        selected = null;
        drag = { kind: "span", id: e.pointerId, loc, x0: x, y0: y };
        ghost = [spanInHand(x, y, x, y, loc, settings)];
      } else {
        selected = null;
        drag = { kind: "stamp", id: e.pointerId, loc };
        ghost = [stampInHand(x, y, loc, settings)];
      }
    }
  }

  function drawLive() {
    if (drag?.kind !== "ink") return;
    const K = 1000;
    const width = (drag.highlighter ? HIGHLIGHT_WIDTH : inkWidth()) * drag.loc.unit * K;
    const drawn = strokePath(drag.points.map(([x, y, p]) => [x * K, y * K, p]), width);
    live = { ...drawn, width, highlighter: drag.highlighter,
             colour: inkColour(drag.highlighter ? settings.highlight : settings.colour, night, drag.highlighter) };
  }

  function erase(x: number, y: number) {
    if (drag?.kind !== "erase") return;
    const reach = 12 / drag.loc.rect.width;
    let more = false;
    for (const p of itemsOf(all[drag.loc.leaf])) {
      if (drag.gone.has(p.m.id)) continue;
      const b = bounds(p);
      if (x < b.x0 - reach || x > b.x1 + reach || y < b.y0 - reach || y > b.y1 + reach) continue;
      if (topAt([p], x, y, reach)) { drag.gone.set(p.m.id, p.m); more = true; }
    }
    if (more) hide = new Set(drag.gone.keys());
  }

  /** Put back what a touch's gesture began, as though it had not been made. */
  function letHandGo(g: Extract<Drag, { kind: "gesture" }>, box: ReturnType<NonNullable<typeof stack>["scrollBox"]> | undefined) {
    if (g.follows) { stack?.release(screen); stack?.release(screen + g.follows); }
    if (g.scrolled && g.was && zoom.z > 1) zoom = g.was;
    else if (g.scrolled && box) box.scrollTop = g.scroll0;
    drag = null;
  }

  function onpointermove(e: PointerEvent) {
    if (!active) return;
    if (touches.has(e.pointerId)) touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch && touches.size >= 2) {
      const { middle, apart } = fingers();
      zoom = zoomed(pinch.was, pinch.from, middle, apart / pinch.apart, around());
      return;
    }
    if (!drag || e.pointerId !== drag.id) return;
    if (drag.kind === "gesture") {
      const dx = e.clientX - drag.x0, dy = e.clientY - drag.y0;
      if (zoom.z > 1 && drag.was) {
        // A page held closer is moved by the finger, and does not turn.
        if (!drag.scrolled && Math.hypot(dx, dy) < 8) return;
        drag.scrolled = true;
        zoom = zoomed(drag.was, { x: 0, y: 0 }, { x: dx, y: dy }, 1, around());
        return;
      }
      if (e.pointerType === "touch" && cur.fit === "width" && Math.abs(dy) > 8 && Math.abs(dy) > Math.abs(dx)) {
        const box = stack?.scrollBox();
        if (box) { box.scrollTop = drag.scroll0 - dy; drag.scrolled = true; }
      }
      // Sliding: the page follows the finger that drags it, with the page it
      // is being turned to beside it.
      if (follows() && !drag.scrolled && (drag.follows || (Math.abs(dx) > 10 && Math.abs(dx) > Math.abs(dy) * 1.2))) {
        const way = dx < 0 ? 1 : -1;
        if (!drag.follows) stopMoving();
        if (drag.follows && drag.follows !== way) stack?.release(screen + drag.follows);
        drag.follows = way;
        const to = turn({ screen, half: false }, way, list, all, false).screen;
        stack?.follow(dx, to === screen ? null : to);
      }
      return;
    }
    const loc = drag.loc, x = px(loc, e), y = py(loc, e);
    if (drag.kind === "ink") {
      const events = e.getCoalescedEvents?.() ?? [];
      for (const c of events.length ? events : [e]) {
        const pressure = c.pointerType === "pen" && !drag.highlighter && c.pressure > 0 ? c.pressure : 0.5;
        drag.points.push([px(loc, c), py(loc, c), pressure]);
      }
      drawLive();
    } else if (drag.kind === "erase") erase(x, y);
    else if (drag.kind === "stamp") ghost = [stampInHand(x, y, loc, settings)];
    else if (drag.kind === "span") ghost = [spanInHand(drag.x0, drag.y0, x, y, loc, settings)];
    else if (drag.kind === "move") {
      const dx = x - drag.x0, dy = y - drag.y0;
      if (!drag.far && Math.hypot(dx, dy) * loc.rect.width < 4) return;
      drag.far = true;
      const p = drag.p;
      ghost = [{ ...p, x: p.x + dx, y: p.y + dy, x2: p.x2 + dx, y2: p.y2 + dy }];
      hide = new Set([p.m.id]);
    } else if (drag.kind === "size") {
      const factor = Math.hypot(x - drag.p.x2, y - drag.p.y2) / drag.d0;
      ghost = [{ ...drag.p, m: { ...scaledBy(drag.p.m, factor), id: "in-hand" } as Marking, x2: drag.p.x, y2: drag.p.y }];
      hide = new Set([drag.p.m.id]);
    } else if (drag.kind === "end") {
      const p = drag.p;
      ghost = [drag.which === "start" ? { ...p, x, y } : { ...p, x2: x, y2: y }];
      hide = new Set([p.m.id]);
    }
  }

  function onpointerup(e: PointerEvent) {
    touches.delete(e.pointerId);
    if (!active) return;
    // (the stroke is kept first, by the page as it was drawn on; then the bar takes its room)
    if (overTools && e.pointerId === drag?.id) queueMicrotask(() => { overTools = false; });
    if (pinch) { if (touches.size < 2) letGo(); return; }
    if (!drag || e.pointerId !== drag.id) return;
    const done = drag;
    drag = null;
    if (e.pointerType === "pen") penDown = false;
    if (done.kind === "gesture") {
      if (done.follows) {
        // Let go: far enough and it turns, from where the finger left it; otherwise it goes back.
        const dx = e.clientX - done.x0;
        const turns = e.type === "pointercancel" ? 0 : dragTurns(dx, stageW, e.timeStamp - done.t0);
        const atEnd = turn({ screen, half: false }, done.follows, list, all, false).screen === screen;
        if (turns === done.follows && !atEnd) step(turns, dx);
        else settle(screen, null, done.follows, atEnd ? dx * 0.25 : dx, "slide");
        return;
      }
      if (done.scrolled || e.type === "pointercancel") return;
      const what = gesture(e.clientX - done.x0, e.clientY - done.y0, e.timeStamp - done.t0);
      if (what === "next" || what === "previous") { if (cur.turnBy !== "tap") step(what === "next" ? 1 : -1); }
      else if (what === "tap" && tappedBar(e.clientX, e.clientY)) return;
      else if (what === "tap" && stage) {
        const box = stage.getBoundingClientRect();
        const zone = cur.turnBy === "drag" || zoom.z > 1 ? "middle" : zoneAt(e.clientX - box.left, e.clientY - box.top, box.width, box.height, cur.zones);
        if (zone === "next") step(1);
        else if (zone === "previous") step(-1);
        else if (tool === "none") { chrome = !chrome; if (!chrome) panel = null; }
        else if (panel) panel = null;
      }
      return;
    }
    const loc = done.loc, x = px(loc, e), y = py(loc, e);
    if (e.type === "pointercancel") { drag = done; keepInHand(); cancelWork(); return; }
    if (done.kind === "ink") putInk(done);
    else if (done.kind === "erase") {
      if (done.gone.size) actOn(loc.e, [], [...done.gone.values()], "erase", loc.page);
    } else if (done.kind === "stamp") putStamp(loc, x, y);
    else if (done.kind === "span") {
      // A tap with no drag still leaves something to take by its ends.
      const short = Math.hypot(x - done.x0, y - done.y0) * loc.rect.width < 10;
      putSpan(loc, done.x0, done.y0, short ? done.x0 + 3 * loc.unit : x, short ? done.y0 : y);
    } else if (done.kind === "move") {
      if (done.far) {
        const dx = x - done.x0, dy = y - done.y0, p = done.p, id = newId();
        put(loc, { ...p, m: { ...p.m, id }, x: p.x + dx, y: p.y + dy, x2: p.x2 + dx, y2: p.y2 + dy }, [p.m], "move");
        selected = id;
      } else selected = done.p.m.id;
    } else if (done.kind === "size") {
      const factor = Math.hypot(x - done.p.x2, y - done.p.y2) / done.d0;
      if (Math.abs(factor - 1) > 0.03) {
        const made = scaledBy(done.p.m, factor);
        actOn(loc.e, [made], [done.p.m], "size", loc.page);
        selected = made.id;
      }
    } else if (done.kind === "end") {
      const p = done.p;
      if (p.m.kind === "span") {
        const id = newId();
        put(loc, { ...p, m: { ...p.m, id }, ...(done.which === "start" ? { x, y } : { x2: x, y2: y }) }, [p.m], "end");
        selected = id;
      }
    } else if (done.kind === "text") {
      if (Math.hypot(x - done.x0, y - done.y0) * loc.rect.width < 12) {
        const hit = topAt(itemsOf(all[loc.leaf]).filter((p) => p.m.kind === "text"), x, y, 8 / loc.rect.width);
        if (hit) { selected = hit.m.id; }
        else beginText(loc, x, y, null);
      }
    }
    live = null; ghost = []; hide = null; workLeaf = -1;
  }
  function putInk({ loc, points: drawn, highlighter }: Extract<Drag, { kind: "ink" }>) {
    const points = simplify(drawn, 0.5 / loc.rect.width), unit = loc.unit;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const [a, b] of points) { x0 = Math.min(x0, a); x1 = Math.max(x1, a); y0 = Math.min(y0, b); y1 = Math.max(y1, b); }
    // The stroke is kept relative to where the anchor really is, so it
    // comes back exactly where it was drawn.
    const x = (x0 + x1) / 2, y = (y0 + y1) / 2;
    put(loc, { x, y, x2: x, y2: y, unit, m: {
      id: newId(), kind: "ink", layer: settings.layer, anchor: nowhere(loc, x, y), tool: highlighter ? "highlighter" : "pen",
      colour: highlighter ? settings.highlight : settings.colour,
      width: highlighter ? HIGHLIGHT_WIDTH : inkWidth(),
      points: flat(points.map(([a, b, p]) => [(a - x) / unit, (b - y) / unit, p])),
    } });
  }
  function putStamp(loc: Loc, x: number, y: number) {
    const id = newId();
    put(loc, { x, y, x2: x, y2: y, unit: loc.unit, m: { id, kind: "stamp", layer: settings.layer, colour: settings.colour, anchor: nowhere(loc, x, y),
      stamp: settings.stamp, size: settings.stampSize } });
    selected = id;
    settings.recent = used(settings.recent, settings.stamp);
  }
  function putSpan(loc: Loc, x: number, y: number, x2: number, y2: number) {
    const id = newId();
    put(loc, { x, y, x2, y2, unit: loc.unit, m: { id, kind: "span", stamp: settings.stamp, size: clampSize(0.8 * settings.stampSize), colour: settings.colour,
      layer: settings.layer, anchor: nowhere(loc, x, y), to: nowhere(loc, x2, y2), d: [0, 0] } });
    selected = id;
    settings.recent = used(settings.recent, settings.stamp);
  }

  // The page box is PageStack's: the stand listens on it.
  $effect(() => {
    const box = stack?.scrollBox();
    if (!box) return;
    const menu = (e: Event) => e.preventDefault();
    box.addEventListener("pointerdown", onpointerdown);
    box.addEventListener("pointermove", onpointermove);
    box.addEventListener("pointerup", onpointerup);
    box.addEventListener("pointercancel", onpointerup);
    box.addEventListener("wheel", onwheel, { passive: false });
    box.addEventListener("contextmenu", menu);
    return () => {
      box.removeEventListener("pointerdown", onpointerdown);
      box.removeEventListener("pointermove", onpointermove);
      box.removeEventListener("pointerup", onpointerup);
      box.removeEventListener("pointercancel", onpointerup);
      box.removeEventListener("wheel", onwheel);
      box.removeEventListener("contextmenu", menu);
    };
  });

  // Where a finger lands is shown in the next frame, before it is known what
  // the touch is (`felt.ts`): in Play the side that will answer a tap, asked as
  // `onpointerup` does; in Edit and Check, and on a bar to listen from, the place itself.
  let feltBox: HTMLDivElement | undefined = $state();
  function feltAt(e: PointerEvent): Felt | null {
    if (!active) return e.pointerType === "mouse" ? null : "ring";
    if (writing || pinch) return null;
    // (a pen and a finger that draw show their own line)
    if (penPicksUp(e.pointerType, tool, canDraw) || (tool !== "none" && draws(e.pointerType, penSeen, penDown, settings.finger))) return null;
    if (listening) return "ring";
    if (!stage) return null;
    const box = stage.getBoundingClientRect();
    const zone = cur.turnBy === "drag" || zoom.z > 1 ? "middle" : zoneAt(e.clientX - box.left, e.clientY - box.top, box.width, box.height, cur.zones);
    if (zone === "middle") return tool === "none" || panel ? "top" : null;
    return zone === "previous" ? "left" : cur.zones === "bottom" ? "bottom" : "right";
  }
  $effect(() => {
    const box = stack?.scrollBox(), over = feltBox;
    return box && over ? untrack(() => feels(box, over, feltAt)) : undefined;
  });

  // Text is typed into a box laid over the page where it was tapped.
  const TEXT_SIZE = 0.8;
  function beginText(loc: Loc, x: number, y: number, replaces: Text | null) {
    const box = stage!.getBoundingClientRect();
    const size = (replaces?.size ?? TEXT_SIZE * settings.stampSize) * loc.unit * loc.rect.width;
    writing = { on: () => loc, x, y, left: loc.rect.left - box.left + x * loc.rect.width,
                top: loc.rect.top - box.top + y * loc.rect.width, px: Math.max(size, 14), value: replaces?.text ?? "", replaces: () => replaces };
    selected = null;
  }
  let typingBox: HTMLTextAreaElement | undefined = $state();
  $effect(() => { if (writing && typingBox) typingBox.focus(); });
  function commitText() {
    const w = writing;
    writing = null;
    if (!w) return;
    const text = w.value.replace(/\s+$/g, "");
    const loc = w.on(), at = { x: w.x, y: w.y, x2: w.x, y2: w.y, unit: loc.unit };
    const old = w.replaces();
    if (!text) { if (old) actOn(loc.e, [], [old], "remove", loc.page); return; }
    if (old && old.text === text) return;
    const made: Text = { id: newId(), kind: "text", layer: old?.layer ?? settings.layer, colour: old?.colour ?? settings.colour,
      anchor: old?.anchor ?? nowhere(loc, w.x, w.y), text: text.slice(0, 500), size: old?.size ?? clampSize(TEXT_SIZE * settings.stampSize) };
    if (old) actOn(loc.e, [made], [old], "edit", loc.page); else put(loc, { ...at, m: made });
    selected = made.id;
  }
  function editSelectedText() {
    const found = selectedPlaced();
    if (!found || found.p.m.kind !== "text" || !stage) return;
    const el = paperOf(found.leaf), loc = el ? locOf(found.leaf, el) : null;
    if (loc) beginText(loc, found.p.x, found.p.y, found.p.m);
  }

  function selectedPlaced(): { p: Placed; leaf: number } | null {
    if (!selected) return null;
    for (const i of shown) {
      const p = itemsOf(all[i]).find((x) => x.m.id === selected);
      if (p) return { p, leaf: i };
    }
    return null;
  }
  const picked = $derived(selectedPlaced());
  /** Put the marking picked on another layer: off this one, on that one. */
  function relayerSelected(layer: string) {
    const found = selectedPlaced();
    if (!found || found.p.m.layer === layer) return;
    const made = { ...found.p.m, id: newId(), layer } as Marking;
    act(all[found.leaf].entry, [made], [found.p.m], "layer", found.p.page);
    selected = entry?.hidden.includes(layer) ? null : made.id;
  }

  const openDoubts = $derived(entry?.doubts.length ?? 0);
  const waiting = $derived(pieces.reduce((n, e) => n + (e.rev >= 0 ? e.marks.pending.length + e.marks.loose.length : 0), 0));
  const trouble = $derived(pieces.map((e) => (e.rev >= 0 ? e.marks.trouble : "")).find(Boolean) ?? "");
  const where = $derived.by(() => {
    if (!leaf || !entry) return "";
    const position = entries.setlist ? ` · ${leaf.entry + 1} of ${pieces.length} in ${entries.setlist.name}` : "";
    if (leaf.kind === "card") return `Next piece${position}`;
    const last = all[shown[shown.length - 1]];
    const pages = shown.length > 1 && last.kind === "page" ? `Pages ${leaf.page} and ${last.page}` : `Page ${leaf.page}`;
    return `${pages} of ${pagesOf(entry)}${position}`;
  });
  const canScan = $derived((entry?.scanPages ?? 0) > 0);
  const canScore = $derived((entry?.drawing?.pages || entry?.counted || 0) > 0);
  const surround = $derived(surroundOf(cur));

  // What the measuring run (`measure.svelte.ts`) may ask of the stand; each
  // resolves once the change is on the screen.  The piece is read while the
  // stand is here and kept (a prop read after it has gone is its default);
  // a set list being played offers no opening.
  const pageShown = () => !!document.querySelector(".piece .spot.seen .page:not([data-drawn='0']), .piece .spot.seen .paper canvas");
  const measured = untrack(() => pieceId);
  $effect(() => still ? undefined : offer({
    ...(measured ? { open: async () => { go(`piece/${measured}/play`); await until(pageShown, "The first page", 120000); } } : {}),
    turn: async (by) => { await step(by); await until(() => !stack?.moving(), "The turn"); },
    pinch: async (scale) => {
      if (scale <= 1 || half) { whole(); return; }
      const middle = { x: stageW / 2, y: stageH / 2 };
      zoom = zoomed(WHOLE, middle, middle, scale, around());
      await tick();
    },
    noop: async () => {},
  }));
</script>

<svelte:window {onkeydown} />

{#snippet card(n: number)}<SetCard entry={pieces[n]} {n} count={pieces.length} pages={pieces[n] ? pagesOf(pieces[n]) : 0} />{/snippet}
{#snippet tools()}
  <PlayBarTools bind:panel doubts={still ? 0 : openDoubts} pieceId={entry?.pieceId ?? ""} surface={entry?.surface} {canScore} {canScan} setlist={!!entries.setlist}
    canListen={!!entry?.versionId} listening={!!listening} {canDraw} {full} onsurface={setSurface} keys={keysOpen} onkeys={toggleKeys}
    onlisten={() => (listening ? stopListening() : startListening())} ondraw={() => startAnnotating()} onfull={fullscreen} />
{/snippet}

<div class="viewer" bind:this={frame} class:annotating={tool !== "none"} class:resting={!active} data-leaf={at} data-half={half} data-where={where} data-title={entry?.title ?? ""}
  data-waiting={waiting} data-tool={tool} data-paper={cur.paper} data-animation={cur.animation} data-step={cur.step} data-surround={cur.surround} data-zoom={Math.round(zoom.z * 100)} data-print={profile}
  data-fold={Math.round(fold.f * 1000) / 1000} style:background={surround}>
  <div class="stage" bind:this={stage} class:drawing={tool !== "none"}>
    {#if entries.loading}
      <p class="gate">Opening…</p>
    {:else if entries.fatal}
      <div class="gate" data-fatal><p class="error">{entries.fatal}</p><button class="vbtn solid" onclick={close}>Back</button></div>
    {:else}
      {@render children()}
      {#if foldShown}<div class="fold" class:trying={!half} aria-hidden="true" style:top={`${fold.px}px`}></div>{/if}
    {/if}

    <div class="felt" bind:this={feltBox} aria-hidden="true"></div>

    {#if writing}
      <textarea class="typing" bind:this={typingBox} rows="1" style:left={`${writing.left}px`} style:top={`${writing.top}px`}
        style:font-size={`${writing.px}px`} style:color={inkColour(settings.colour, night)} bind:value={writing.value}
        placeholder="Type a note" onpointerdown={(e) => e.stopPropagation()}
        onkeydown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); commitText(); } else if (e.key === "Escape") { writing = null; } }}
        onblur={commitText}></textarea>
    {/if}
  </div>

  {#if keysMade && entry?.versionId}
    <div class="keys" class:hidden={!keysOpen || !active || tool !== "none"} bind:clientHeight={keysHigh}>
      {#await import("./PlayKeys.svelte") then made}
        {#key `${entry.versionId}/${onStand}`}
          <made.default load={() => remembered<Sound>(api, soundPath(entry!.versionId!, onStand))} bar={keysBar} range={keysInView}
            active={keysOpen && active && tool === "none"} playback={!!listening} {transport} onclose={() => (keysOpen = false)}
            onplayback={(on) => { if (on && !listening) void startListening(); else if (!on && listening) { listen?.stop(); stopListening(); } }} />
        {/key}
      {/await}
    </div>
  {/if}

  <!-- Kept while another mode shows, moved aside, so that coming back to Play makes nothing: made
       again at every return it was 24 ms of the 34 ms of script in Edit -> Play at x6 on the PC (Task 21). -->
  <!-- Made ahead too, once nothing is pressed (`barMade`): the first tap on the page's middle made it, 170 ms at x6. -->
  {#if (barMade || barShown) && !entries.loading}
    <div class="top" bind:clientHeight={barHigh} class:away={barAway} aria-hidden={barAway} onfocusin={(e) => { if (barAway) keepOut(e, e.currentTarget); }}>{@render bar({ tools, sub: barSub, away: barAway })}</div>
  {/if}
  {#if foot && active && tool === "none"}{@render foot(chrome)}{/if}

  <PlayPanels bind:this={panels} bind:panel bind:trying bind:settings bind:told {entries} {entry} {leaf} {all} {shown} {picked} {unplaced}
    {places} awakeWanted={cur.awake} low={tool !== "none"} {pagesOf} {itemsOf} {remap} {syncSoon} {syncAll} onjump={jump} onrelayer={relayerSelected}
    onstop={stopMoving} ondeselect={() => (selected = null)} onact={act} />

  <!-- What sits at the foot of the music, lifted over the keys while they are open.  The height is
       set here and not on the viewer: on the viewer every change of it restyled all 4,000 elements
       of the pages under it (a turn that showed or hid a row of the keys, 4x CPU: 60-90 ms against 12). -->
  <div class="lift" style:--below={keysOpen && active && tool === "none" ? `${keysHigh}px` : undefined} style:--bar={barHigh ? `${barHigh}px` : undefined}>
  {#if tool === "none" && !entries.loading && !entries.fatal && unplaced.length && chrome}
    <button class="pill" onclick={() => (panel = "unplaced")}>{unplaced.length} marking{unplaced.length === 1 ? "" : "s"} could not be placed on this version</button>
  {/if}
  {#if listening}
    {#key listening.versionId}
      <Listen bind:this={listen} onplaying={(on) => (listenPlaying = on)} load={() => remembered<Sound>(api, soundPath(listening!.versionId, listening!.paper))} from={firstShown} onbar={sounds} small={!chrome} onmore={() => (chrome = true)}
        onfail={(why) => { told = why; chrome = true; stopListening(); }} onclose={stopListening} />
    {/key}
  {/if}
  {#if zoom.z > 1 && tool === "none"}<button class="pill back" onclick={whole}>{Math.round(zoom.z * 100)}% · Whole page</button>{/if}
  {#if entries.away}<button class="pill" onclick={() => (entries.away = "")} data-away>{entries.away}</button>{/if}
  {#if (trouble || told) && (chrome || tool !== "none")}<p class="pill quiet" role="status">{trouble || told}</p>{/if}
  </div>

  {#if tool !== "none" || trayMade}
    <PlayTools bind:this={tray} bind:tool bind:panel bind:settings {night} {picked} entryOf={(i) => all[i].entry} {waiting} zoom={zoom.z}
      canUndo={panels?.canUndo() ?? false} canRedo={panels?.canRedo() ?? false} onundo={() => panels?.undo()} onredo={() => panels?.redo()}
      ondone={stopAnnotating} onact={act} onselect={(id) => (selected = id)} onedittext={editSelectedText} over={overTools}
      onzoom={zoomBy} onwhole={whole} onstep={step} />
  {/if}
</div>

<style>
  .viewer { position: absolute; inset: 0; background: var(--backdrop); display: flex; flex-direction: column;
    user-select: none; -webkit-user-select: none; }
  .stage { position: relative; flex: 1; min-height: 0; overflow: hidden; touch-action: none; }
  /* (a mouse's: the cursor is handed down, and changing it restyled all 2,600 elements under it, for a finger too) */
  :global(:where(html:not(.tablet))) .stage.drawing { cursor: crosshair; }
  .keys { flex: none; display: flex; flex-direction: column; }
  .keys.hidden { display: none; }
  .lift { display: contents; }
  .top { position: absolute; top: 0; left: 0; right: 0; z-index: 10; }
  .top.away { translate: 0 -110vh; }     /* (just off the screen: `ahead.ts`) */
  .fold { position: absolute; left: 0; right: 0; top: 50%; height: 0; border-top: 2px dashed var(--accent); z-index: 3; opacity: .7; pointer-events: none; }
  .fold.trying { border-top-width: 3px; opacity: 1; }
  .gate { position: absolute; inset: 0; margin: 0; display: grid; place-content: center; justify-items: center; gap: var(--s3);
    color: var(--text-muted); font-size: var(--text-page); padding: var(--s5); text-align: center; }
  .pill { position: absolute; left: 50%; transform: translateX(-50%); bottom: calc(14px + var(--below, 0px)); z-index: 9; margin: 0; max-width: calc(100% - 24px);
    padding: 10px 16px; border-radius: 999px; border: 1px solid var(--caution-line); background: var(--caution-bg); color: var(--caution);
    font: var(--text-control) var(--font-ui); cursor: pointer; text-align: center; }
  .pill.back { border-color: var(--line-popover); background: var(--popover); color: var(--text); min-height: 44px; }
  .pill.quiet { bottom: auto; top: calc(var(--bar, 62px) + 10px); cursor: default; }
  .annotating .pill.quiet { top: 10px; }

  /* What a finger is felt by (`felt.ts`): bars at the edges, over the paper's
     margin, and a ring.  Always there, each a layer of its own, shown by
     opacity alone.  The fill is the pressed controls' (currentColor over what
     is under it, app.css), stronger for its few pixels, in one grey that is
     seen on white, warm and night paper alike: the paper is not the theme's. */
  .felt { position: absolute; inset: 0; z-index: 7; overflow: hidden; pointer-events: none; contain: strict; color: #808080; }
  .felt :global(i) { position: absolute; display: block; opacity: 0; will-change: opacity; border-radius: 3px; background: currentColor;
    transition: opacity var(--t-hover) var(--ease); }
  .felt :global(i.on) { opacity: .75; transition: none; }
  .felt :global([data-felt="left"]), .felt :global([data-felt="right"]) { top: calc(50% - 60px); width: 5px; height: 120px; }
  .felt :global([data-felt="left"]) { left: 3px; }
  .felt :global([data-felt="right"]) { right: 3px; }
  .felt :global([data-felt="top"]), .felt :global([data-felt="bottom"]) { left: calc(50% - 60px); width: 120px; height: 5px; }
  .felt :global([data-felt="top"]) { top: 3px; }
  .felt :global([data-felt="bottom"]) { bottom: 3px; }
  .felt :global([data-felt="ring"]) { left: -32px; top: -32px; width: 64px; height: 64px; border-radius: 50%; background: none; border: 2px solid currentColor; }

  .typing { position: absolute; z-index: 8; min-width: 160px; max-width: 70%; padding: 2px 6px; margin: -3px 0 0 -7px; border: 1px dashed var(--accent);
    border-radius: 4px; background: rgba(255, 255, 255, .92); font-family: var(--font-ui); font-weight: 600; line-height: 1.25; resize: none;
    outline: none; field-sizing: content; user-select: text; -webkit-user-select: text; }
</style>
