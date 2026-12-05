<script lang="ts">
  // The stand: one piece, or a set list from end to end, full screen.
  //
  // What is turned through is a list of leaves (pages, and a card between two
  // pieces).  The screen before and the screen after the one shown are drawn
  // and waiting, so a turn only changes which is visible.  Markings are drawn
  // over a page with a pen, a mouse or (until a pen has been seen) a finger;
  // any other touch turns the page.
  import {
    ArrowLeft, ChevronLeft, ChevronRight, Eraser, Eye, EyeOff, FileMusic, Hand, Headphones, Highlighter, History, Layers, ListMusic, Maximize, Minimize, Minus,
    Palette, PenLine, Pencil, Plus, Redo2, Scaling, Settings2, Spline, Stamp as StampIcon, Trash2, TriangleAlert, Type, Undo2, Hash, X,
    ZoomIn, ZoomOut,
  } from "@lucide/svelte";
  import { tick, untrack } from "svelte";
  import { api, go, shell } from "../lib/client.svelte";
  import { isFull, onFull, setFull } from "../lib/fullscreen";
  import { shapeSeen } from "../lib/offline/link.svelte";
  import { describe, ordered, position, type Action, type ActionKind, type Hint } from "../lib/history";
  import { flat, simplify, strokePath, type Pt } from "../lib/ink";
  import {
    anchorAt, barNumbered, barRect, barUnder, bounds, clampSize, drawnFor, firstBarOn, foldAt, laidOut, movedTo, newId, pageOfBar, place, scaledBy,
    spanBetween, topAt, unitOf, type Marking, type PageIndex, type Placed, type Rect, type Text, type View,
  } from "../lib/marks";
  import { Markings, markingsFor, marksSender, type Op, type Pulled } from "../lib/markstore";
  import { ahead, indexPath, picture, pictureNow, remembered, SCAN_WIDTH, scanPath, scanWidth, scorePath, type Live, type Picked } from "../lib/pages";
  import {
    ANIMATION_MS, BUILT_IN, inForce, levelOf, MARGINS, NOTHING, placeOf, printOf, surroundOf, withLevel, withValues,
    type AllPrefs, type Key, type Overrides, type Prefs, type Scope,
  } from "../lib/prefs";
  import { loadPrefs, savePrefs } from "../lib/prefstore";
  import { off, offer, until } from "../lib/measure.svelte";
  import type { Setlist } from "../lib/setlists";
  import { isSpan, spanDef, stampDef } from "../lib/stamps";
  import type { Piece, Version } from "../lib/types";
  import {
    draws, dragTurns, gesture, HIGHLIGHT_WIDTH, HIGHLIGHTS, inkColour, INKS, keyAction, LAYERS, leafOf, leaves, loadBookmark,
    loadSettings, pageSize, saveBookmark, saveSettings, screenOf, screens, turn, used, WHOLE, WIDTH_UNIT, WIDTHS, zoneAt, zoomed,
    type Leaf, type Zoom,
  } from "../lib/viewer";
  import type { Sound } from "../lib/player";
  import Listen from "../components/edit/Listen.svelte";
  import PageLayer from "../components/viewer/PageLayer.svelte";
  import StampArt from "../components/viewer/StampArt.svelte";
  import StampPicker from "../components/viewer/StampPicker.svelte";
  import ViewerPrefs from "../components/viewer/ViewerPrefs.svelte";

  let { pieceId = "", setlistId = "", start = 0 }: { pieceId?: string; setlistId?: string; start?: number } = $props();

  type Entry = {
    key: string; n: number; pieceId: string; title: string; note: string; piece: Piece | null; versionId: string | null;
    doubts: number[]; scanPages: number; indexes: Record<string, PageIndex>;   // by print (`prefs.printOf`)
    surface: "score" | "scan"; marks: Markings; rev: number; problem: string; hidden: string[];
  };
  type Tool = "none" | "select" | "pen" | "highlighter" | "eraser" | "text" | "stamp";
  type Panel = null | "view" | "goto" | "list" | "layers" | "stamps" | "unplaced" | "history";

  let entries = $state.raw<Entry[]>([]);
  let setlist = $state.raw<Setlist | null>(null);
  let loading = $state(true);
  let fatal = $state("");
  let settings = $state(loadSettings());
  // How the viewer behaves: common, this set list's, each piece's (`prefs.ts`).
  let prefsAll = $state.raw<AllPrefs>(NOTHING);
  let level = $state<"common" | "setlist" | "piece">("common");
  let trying = $state<number | null>(null);   // a part-turn amount being dragged, not yet set
  let at = $state(0);                       // the first leaf of the screen shown
  let half = $state(false);
  let chrome = $state(true);
  let panel = $state<Panel>(null);
  let tool = $state<Tool>("none");
  let stageW = $state(0), stageH = $state(0);
  let stage: HTMLDivElement | undefined = $state();
  let frame: HTMLDivElement | undefined = $state();
  // The size of the screen the pages are laid out for.  Not the stage's: the
  // tray and a keyboard take from that, and the music must not move to other
  // lines because somebody writes on it.
  let sheet = $state.raw({ width: 0, height: 0 });
  // The page held closer: while two fingers do it, and as it was let go.
  let zoom = $state.raw<Zoom>(WHOLE);
  let closer = $state(1);
  let full = $state(isFull());
  let pictures = $state(0);                 // counts pictures arriving, to draw them when they do
  let notice = $state("");
  let selected = $state<string | null>(null);
  let penSeen = $state(false);
  let gotoPage = $state(""), gotoBar = $state("");

  // What is being drawn or moved right now.
  let workLeaf = $state(-1);
  let live = $state.raw<Live | null>(null);
  let ghost = $state.raw<Placed[]>([]);
  let hide = $state.raw<Set<string> | null>(null);
  let writing = $state<{ leaf: number; page: number; entry: number; x: number; y: number; left: number; top: number; px: number;
                         value: string; replaces: Marking | null } | null>(null);

  $effect(() => { saveSettings($state.snapshot(settings)); });

  // ------------------------------------------------------------ what is shown

  // What is in force for each piece being played, and for the one on the stand.
  const effs = $derived(entries.map((e) => inForce(prefsAll, setlistId || null, e.pieceId).values));
  // How a piece's engraving is printed: its page size and what is left off it.
  const print = (values: Prefs, size = sheet): string => printOf(values, placeOf(values, size.width, size.height));
  const prof = (e: Entry): string => print(effs[e.n] ?? BUILT_IN);
  const landscape = $derived(stageW > stageH);

  function pagesOf(entry: Entry): number {
    return entry.surface === "score" ? entry.indexes[prof(entry)]?.pages ?? 0 : entry.scanPages;
  }
  const all = $derived(leaves(entries.map(pagesOf), effs.map((v) => v.card)));
  const cur = $derived<Prefs>(effs[all[Math.min(at, Math.max(all.length - 1, 0))]?.entry ?? 0] ?? inForce(prefsAll, setlistId || null, null).values);
  const two = $derived(cur.two && landscape && cur.fit === "page");
  const list = $derived(screens(all, two, cur.step === "one"));
  const screen = $derived(screenOf(list, Math.min(at, Math.max(all.length - 1, 0))));
  const shown = $derived(list[screen] ?? []);
  const leaf = $derived<Leaf | null>(all[shown[0]] ?? null);
  const entry = $derived(leaf ? entries[leaf.entry] ?? null : null);
  const halves = $derived(cur.step === "part" && !two && cur.fit === "page" && tool === "none");
  const mounted = $derived([screen - 1, screen, screen + 1].filter((s) => s >= 0 && s < list.length));
  const night = $derived(cur.paper === "night");
  const profile = $derived(entry ? prof(entry) : print(cur));
  // Where a part turn cuts: how far down the page, and how far down the screen.
  const fold = $derived.by(() => {
    const target = (trying ?? cur.part) / 100;
    const next = all[list[screen + 1]?.[0] ?? -1];
    if (!leaf || leaf.kind !== "page") return { f: target, px: stageH * target };
    const e = entries[leaf.entry];
    const after = next?.kind === "page" ? next : null;
    const index = e?.surface === "score" && after && after.entry === leaf.entry ? e.indexes[prof(e)] ?? null : null;
    const f = after ? foldAt(index, leaf.page, after.page, target, cur.snap) : target;
    const size = sizeOf(after ?? leaf, 1);
    return { f, px: (stageH - size.height) / 2 + f * size.height };
  });
  // The cut is shown while it is being set, not only while a page is half turned.
  const foldShown = $derived(half || (panel === "view" && halves && leaf?.kind === "page"));

  function viewOf(e: Entry): View | null {
    if (e.surface === "scan") return { surface: "scan" };
    const index = e.indexes[prof(e)];
    return index && e.versionId ? { surface: "score", version: e.versionId, index, maps: e.marks.maps } : null;
  }

  const layouts = new Map<string, { key: string; pages: Map<number, Placed[]>; unplaced: Marking[] }>();
  function layoutOf(e: Entry) {
    const key = `${e.rev}/${e.surface}/${prof(e)}/${e.hidden.join()}`;
    let found = layouts.get(e.key);
    if (!found || found.key !== key) {
      const view = viewOf(e);
      const seen = [...e.marks.live.values()].filter((m) => !e.hidden.includes(m.layer));
      found = { key, ...(view ? laidOut(seen, view) : { pages: new Map(), unplaced: [] }) };
      layouts.set(e.key, found);
    }
    return found;
  }
  function itemsOf(l: Leaf): Placed[] {
    if (l.kind !== "page") return [];
    const e = entries[l.entry];
    return e ? layoutOf(e).pages.get(l.page) ?? [] : [];
  }
  const unplaced = $derived(entry ? layoutOf(entry).unplaced : []);

  function pathOf(l: Leaf): string | null {
    if (l.kind !== "page") return null;
    const e = entries[l.entry];
    if (!e) return null;
    if (e.surface === "scan") return scanPath(e.pieceId, l.page, shell ? SCAN_WIDTH : scanWidth(Math.max(screen_.width, screen_.height), devicePixelRatio));
    return e.versionId ? scorePath(e.versionId, prof(e), l.page, e.indexes[prof(e)]?.drawn) : null;
  }
  const screen_ = window.screen;

  function aspectOf(l: Leaf): number {
    const path = pathOf(l);
    void pictures;
    const have = path ? pictureNow(path) : null;
    if (have) return have.aspect;
    const e = l.kind === "page" ? entries[l.entry] : null;
    const index = e?.surface === "score" ? e.indexes[prof(e)] : null;
    return index && index.width ? index.height / index.width : 1.414;
  }
  function sizeOf(l: Leaf, count: number) {
    const margin = MARGINS[cur.margin];
    const slot = count > 1 ? (stageW - 8) / 2 + margin : stageW;
    return pageSize(aspectOf(l), slot, stageH, two ? "page" : cur.fit, margin);
  }
  function doubtsOf(l: Leaf): Rect[] {
    if (l.kind !== "page" || !effs[l.entry]?.doubts) return [];
    const e = entries[l.entry], index = e?.surface === "score" ? e.indexes[prof(e)] : null;
    if (!e || !index) return [];
    const out: Rect[] = [];
    for (const measure of e.doubts) {
      const rect = barRect(index, measure);
      if (rect && rect.page === l.page) out.push(rect);
    }
    return out;
  }
  function keyOf(leafIndexes: number[]): string {
    return leafIndexes.map((i) => {
      const l = all[i], e = entries[l.entry];
      return l.kind === "card" ? `card/${e?.key}` : `${e?.key}/${e?.surface}/${e ? prof(e) : ""}/${l.page}`;
    }).join("+");
  }

  // ----------------------------------------------------------------- loading

  function patch(i: number, changes: Partial<Entry>) {
    entries = entries.map((e, k) => (k === i ? { ...e, ...changes } : e));
  }
  function indexOfEntry(key: string): number { return entries.findIndex((e) => e.key === key); }

  function sender(e: { pieceId: string; versionId: string | null }) {
    return marksSender(api, e.pieceId, e.versionId);
  }

  const syncTimers = new Map<string, ReturnType<typeof setTimeout>>();
  function syncSoon(key: string, wait = 500) {
    // At most one send in the wait: drawing fast does not put it off.
    if (syncTimers.has(key)) return;
    syncTimers.set(key, setTimeout(() => {
      syncTimers.delete(key);
      const e = entries[indexOfEntry(key)];
      if (e) e.marks.sync(sender(e));
    }, wait));
  }
  function syncAll() {
    for (const e of entries) if (e.piece) e.marks.sync(sender(e));
  }

  async function loadIndex(e: Entry, wanted: string): Promise<PageIndex | null> {
    if (!e.versionId) return null;
    return remembered<PageIndex>(api, indexPath(e.versionId, wanted));
  }

  async function loadEntry(i: number) {
    const blank = entries[i];
    try {
      const piece = await remembered<Piece>(api, `/api/pieces/${blank.pieceId}`);
      const versionId = piece.current_version_id;
      const bookmark = loadBookmark(piece.id);
      let index: PageIndex | null = null, doubts: number[] = [], problem = "";
      if (versionId) {
        try {
          index = await loadIndex({ ...blank, versionId }, prof(blank));
        } catch (e) { problem = (e as Error).message; }
        // The page does not wait for what is marked on it.
        remembered<Version>(api, `/api/versions/${versionId}`).then((version) => {
          doubts = version.doubts.filter((d) => d.state === "open" && !d.resolved && typeof d.measure === "number").map((d) => d.measure as number);
          if (entries[i]?.key === blank.key && entries[i].versionId === versionId) patch(i, { doubts });
        }, () => {});
      }
      const scanPages = piece.scan_pages ?? 0;
      const opens = effs[blank.n]?.surface ?? "last";
      let surface: "score" | "scan" = opens === "last" ? bookmark?.surface ?? (index ? "score" : "scan") : opens;
      if (surface === "score" && !index) surface = "scan";
      if (surface === "scan" && !scanPages && index) surface = "score";
      // A piece that is in a set list twice is one set of markings.
      const marks = markingsFor(piece.id, () => {
        entries = entries.map((e) => (e.pieceId === piece.id ? { ...e, rev: e.rev + 1 } : e));
      });
      await marks.recalled();
      patch(i, {
        piece, versionId, title: blank.title || piece.title, scanPages, doubts, surface, marks,
        indexes: index ? { [prof(blank)]: index } : {}, hidden: bookmark?.hidden ?? [],
        problem: !index && !scanPages ? (problem || (piece.unsent && "This piece is on this device only. It can be opened when it has been sent to the server.") || "This piece has not been read yet and has no scan to show.") : "",
      });
      marks.sync(sender({ pieceId: piece.id, versionId }));
    } catch (e) {
      patch(i, { problem: (e as Error).message });
    }
  }

  async function open() {
    loading = true; fatal = "";
    try {
      let wanted: { pieceId: string; title: string; note: string }[];
      // What does not hang on the screen's shape is asked for while that settles.
      const prefsCome = loadPrefs(api);
      prefsCome.catch(() => {});
      if (!setlistId) ahead<Piece>(api, `/api/pieces/${pieceId}`).then((p) => { if (p.current_version_id) ahead(api, `/api/versions/${p.current_version_id}`).catch(() => {}); }, () => {});
      // The screen first: the pages are drawn in its shape.
      if (settings.full && !full) await setFull(true);
      await settled();
      sheet = measure();
      shapeSeen(sheet);
      // The settings first: what a piece opens on and how it is printed are among them.
      try { prefsAll = await prefsCome; }
      catch (e) { notice = `The viewer's settings could not be fetched (${(e as Error).message}); the built-in ones are in use.`; }
      if (setlistId) {
        setlist = await remembered<Setlist>(api, `/api/setlists/${setlistId}`);
        wanted = setlist.items.map((item) => ({ pieceId: item.piece_id, title: item.title ?? "", note: item.note }));
        if (!wanted.length) { fatal = "This set list is empty."; return; }
      } else wanted = [{ pieceId, title: "", note: "" }];
      entries = wanted.map((w, i) => ({
        key: `${i}:${w.pieceId}`, n: i, ...w, piece: null, versionId: null, doubts: [], scanPages: 0, indexes: {},
        surface: "score", marks: new Markings(`unopened-${i}`, { load: () => ({ pending: [], refused: [] }), save: () => {} }),
        rev: 0, problem: "", hidden: [],
      }));
      await Promise.all(entries.map((_, i) => loadEntry(i)));
      const first = Math.max(0, Math.min(start, entries.length - 1));
      const e = entries[first];
      let page = 1;
      if (!setlistId && e?.piece) {
        const bookmark = loadBookmark(e.piece.id);
        const index = e.indexes[prof(e)];
        if (bookmark) {
          page = bookmark.surface === e.surface ? bookmark.page : 1;
          if (e.surface === "score" && index && bookmark.bar !== null) page = pageOfBar(index, bookmark.bar) ?? page;
        }
      }
      at = leafOf(all, first, page);
      if (!setlistId && e?.problem && !pagesOf(e)) fatal = e.problem;
    } catch (e) { fatal = (e as Error).message; }
    finally { loading = false; }
  }

  $effect(() => {
    void pieceId; void setlistId;
    untrack(() => { open(); });
  });

  const measure = () => ({ width: frame?.clientWidth || innerWidth, height: frame?.clientHeight || innerHeight });
  /** When the screen has had the same size for a moment: hiding a tablet's
   *  bars takes it a few frames. */
  async function settled() {
    let was = measure();
    for (let same = 0, tries = 0; same < 3 && tries < 20; tries++) {
      await new Promise((r) => setTimeout(r, 40));
      const now = measure();
      same = now.width === was.width && now.height === was.height ? same + 1 : 0;
      was = now;
    }
  }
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
    if (loading || fatal || tool !== "none") return;
    const wait = setTimeout(() => untrack(() => { reshape(); }), 350);
    return () => clearTimeout(wait);
  });
  async function reshape() {
    const next = measure();
    if (next.width === sheet.width && next.height === sheet.height) return;
    const prints = entries.map((e, i) => print(effs[i] ?? BUILT_IN, next));
    const loaded = await Promise.all(entries.map((e, i) => (e.indexes[prints[i]] || !e.versionId ? null
      : loadIndex(e, prints[i]).catch(() => "none" as const))));
    // With no server to draw that shape the pages stay as they are.
    if (loaded.includes("none") || tool !== "none") return;
    const now = measure();
    if (now.width !== next.width || now.height !== next.height) return;
    await remap(() => {
      entries = entries.map((e, i) => (loaded[i] ? { ...e, indexes: { ...e.indexes, [prints[i]]: loaded[i] as PageIndex } } : e));
      sheet = next;
      shapeSeen(next);
    });
  }

  // Pictures: the screens either side first, then everything being played,
  // one at a time while nothing else is happening.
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
  function pictureOf(l: Leaf) {
    void pictures;
    const path = pathOf(l);
    return path ? pictureNow(path) : null;
  }
  function problemOf(l: Leaf): string {
    void pictures;
    const path = pathOf(l);
    return path || l.kind !== "page" ? "" : "This page cannot be shown.";
  }

  // Where the player is, kept on this device.
  $effect(() => {
    if (loading || !leaf || leaf.kind !== "page" || !entry?.piece) return;
    const index = entry.surface === "score" ? entry.indexes[prof(entry)] : null;
    saveBookmark(entry.piece.id, { surface: entry.surface, page: leaf.page,
      bar: index ? firstBarOn(index, leaf.page) : null, hidden: entry.hidden });
  });

  // ------------------------------------------------------------------ turning

  function scroller(s = screen): HTMLElement | null {
    return stage?.querySelector<HTMLElement>(`.screen[data-screen="${s}"]`) ?? null;
  }

  // A turn that is shown moving.  The page turned to is already drawn, and
  // what is on the stand changes at once: the animation only moves two
  // pictures that exist, on the compositor, and a second turn does not wait
  // for it.
  const calm = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  let running: { stop(): void } | null = null;
  const shift = (x: number) => `translateX(${x}px)`;
  function unstyle(...els: (HTMLElement | null)[]) {
    for (const el of els) if (el) { el.style.visibility = ""; el.style.transform = ""; el.style.zIndex = ""; }
  }
  /** Move the screen `from` out and the screen `to` in; `startX` is how far a
   *  finger has already dragged them.  `to` null: back to where it was. */
  function settle(from: number, to: number | null, direction: 1 | -1, startX = 0, kind: Prefs["animation"] = cur.animation) {
    running?.stop();
    const a = scroller(from), b = to === null ? scroller(from + direction) : scroller(to);
    const wide = stageW + 16;
    if (calm || off["no-animation"] || !a || !stageW || (kind === "none" && !startX) || (to !== null && !b)) { unstyle(a, b); return; }
    const timing = { duration: Math.max(60, ANIMATION_MS[kind === "none" ? "slide" : kind] * (1 - Math.min(Math.abs(startX) / wide, 0.7))),
                     easing: "cubic-bezier(.2, .7, .2, 1)" };
    const moves: Animation[] = [];
    a.style.visibility = "visible";
    if (b) b.style.visibility = "visible";
    if (kind === "fade" && to !== null && b) {
      b.style.zIndex = "1";
      moves.push(b.animate([{ opacity: 0 }, { opacity: 1 }], timing));
    } else {
      const end = to === null ? 0 : -direction * wide;
      moves.push(a.animate([{ transform: shift(startX) }, { transform: shift(end) }], timing));
      if (b) moves.push(b.animate([{ transform: shift(startX + direction * wide) }, { transform: shift(end + direction * wide) }], timing));
    }
    a.style.transform = ""; if (b) b.style.transform = "";
    const mine = { stop() { for (const m of moves) m.cancel(); unstyle(a, b); if (running === mine) running = null; } };
    running = mine;
    Promise.all(moves.map((m) => m.finished)).then(() => {
      if (running !== mine) return;
      mine.stop();
      performance.mark("sheeets-turn-settled");
    }, () => {});
  }

  async function step(direction: 1 | -1, startX = 0) {
    if (writing) commitText();
    const box = scroller();
    if (cur.fit === "width" && !two && box && box.scrollHeight > box.clientHeight + 2) {
      // A page as wide as the screen is read a screenful at a time.
      const room = direction === 1 ? box.scrollHeight - box.clientHeight - box.scrollTop : box.scrollTop;
      if (room > 2) { box.scrollTop += direction * box.clientHeight * 0.88; return; }
    }
    const next = turn({ screen, half }, direction, list, all, halves);
    if (next.screen === screen && next.half === half) { if (startX) settle(screen, null, direction, startX); return; }
    chrome = false; panel = panel === "list" ? panel : null;
    selected = null; whole();
    const moved = next.screen !== screen;
    if (moved && !half && !next.half) settle(screen, next.screen, direction, startX);
    else running?.stop();
    at = list[next.screen][0];
    half = next.half;
    if (moved && cur.fit === "width") {
      await tick();
      const fresh = scroller(next.screen);
      if (fresh) fresh.scrollTop = direction === 1 ? 0 : fresh.scrollHeight;
    }
  }

  function jump(leafIndex: number) {
    running?.stop();
    at = Math.max(0, Math.min(leafIndex, all.length - 1));
    half = false; selected = null; whole();
  }

  // -------------------------------------------------------------- listening

  // The piece on the stand played back: the bar that sounds is marked, and the
  // pages follow it.  A tap on a bar goes on from there.
  let listening = $state<{ entry: number; versionId: string } | null>(null);
  let heard = $state<number | null>(null);      // the bar drawn for the one that sounds
  let goOn = $state<number | null>(null);       // where to begin: the bar tapped, or the one it was stopped in
  let listen: ReturnType<typeof Listen> | undefined = $state();
  let turned = 0;                               // the page it last turned to: who turns on from there is let be

  const indexNow = (i: number): PageIndex | null => (entries[i]?.surface === "score" ? entries[i].indexes[prof(entries[i])] ?? null : null);
  async function startListening() {
    if (!entry?.versionId || !leaf) return;
    listening = { entry: leaf.entry, versionId: entry.versionId };
    heard = goOn = null; turned = 0; panel = null;
    if (entry.surface === "scan" && canScore) setSurface("score");
    await tick();
    listen?.toggle();
  }
  function stopListening() { listening = null; heard = goOn = null; }
  function firstShown(): number {
    const index = listening && indexNow(listening.entry), l = all[shown.find((i) => all[i]?.kind === "page") ?? -1];
    if (!index || l?.kind !== "page") return 0;
    if (goOn !== null && shown.some((i) => { const s = all[i]; return s.kind === "page" && s.page === pageOfBar(index, goOn!); })) return goOn;
    return firstBarOn(index, l.page) ?? 0;
  }
  async function sounds(measure: number | null) {
    if (measure === null) { goOn = heard ?? goOn; heard = null; return; }
    const index = listening && indexNow(listening.entry);
    if (!index) return;
    const bar = drawnFor(index, measure), rect = bar === null ? null : barRect(index, bar);
    heard = bar;
    if (!rect) return;
    if (rect.page !== turned) {
      turned = rect.page;
      const to = leafOf(all, listening!.entry, rect.page);
      if (!shown.includes(to)) { jump(to); chrome = false; }
    }
    if (cur.fit === "width" && !two) {
      await tick();
      const box = scroller(), page = box?.querySelector<HTMLElement>(".paper");
      if (!box || !page) return;
      const top = page.offsetTop + rect.y0 * page.clientWidth, foot = page.offsetTop + rect.y1 * page.clientWidth;
      if (top < box.scrollTop || foot > box.scrollTop + box.clientHeight - 70) box.scrollTo({ top: Math.max(0, top - 40), behavior: "smooth" });
    }
  }
  function heardOn(l: Leaf): Rect | null {
    if (!listening || l.kind !== "page" || l.entry !== listening.entry) return null;
    const index = indexNow(l.entry), bar = heard ?? goOn, rect = index && bar !== null ? barRect(index, bar) : null;
    return rect && rect.page === l.page ? rect : null;
  }
  /** A tap while listening: on a bar, it goes on from there. */
  function tappedBar(x: number, y: number): boolean {
    const index = listening && indexNow(listening.entry);
    if (!index) return false;
    for (const i of shown) {
      const l = all[i], r = scroller()?.querySelector(`.paper[data-leaf="${i}"]`)?.getBoundingClientRect();
      if (l.kind !== "page" || l.entry !== listening!.entry || !r) continue;
      const bar = barUnder(index, l.page, (x - r.left) / r.width, (y - r.top) / r.width);
      if (bar !== null) { goOn = bar; listen?.seek(bar); return true; }
      if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) { chrome = !chrome; return true; }      // no tap on the page turns it now
    }
    return false;
  }
  // Another piece of the set list, or a pen taken up, ends it.
  $effect(() => { if (listening && (tool !== "none" || (leaf && leaf.entry !== listening.entry))) untrack(stopListening); });

  function close() {
    syncAll();
    go(setlistId ? `setlists/${setlistId}` : "library");
  }

  function onkeydown(e: KeyboardEvent) {
    const target = e.target as HTMLElement | null;
    if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT")) return;
    if (e.ctrlKey || e.metaKey) {
      if (tool !== "none" && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); }
      else if (tool !== "none" && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); }
      return;
    }
    if (e.altKey) return;
    if ((e.key === "Delete" || e.key === "Backspace") && selected) { e.preventDefault(); removeSelected(); return; }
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
    const watch = new ResizeObserver(() => { stageW = stage!.clientWidth; stageH = stage!.clientHeight; });
    watch.observe(stage);
    return () => watch.disconnect();
  });

  // The screen stays on while a piece is open, where the browser allows it.
  let awake = $state<"on" | "off" | "unsupported">("off");
  $effect(() => {
    let lock: { release(): Promise<void> } | null = null, over = false;
    const wake = (navigator as Navigator & { wakeLock?: { request(kind: string): Promise<{ release(): Promise<void> }> } }).wakeLock;
    const wanted = cur.awake;
    const hold = async () => {
      if (!wanted) { awake = "off"; return; }
      if (!wake) { awake = "unsupported"; return; }
      try { lock = await wake.request("screen"); awake = "on"; if (over) lock.release(); }
      catch { awake = "off"; }
    };
    const back = () => {
      if (document.visibilityState !== "visible") return;
      hold();
      syncAll();
      refreshUnread();
    };
    const online = () => { syncAll(); refreshUnread(); };
    hold();
    document.addEventListener("visibilitychange", back);
    addEventListener("online", online);
    return () => {
      over = true;
      lock?.release().catch(() => {});
      document.removeEventListener("visibilitychange", back);
      removeEventListener("online", online);
    };
  });

  async function fullscreen() {
    if (!(await setFull(!full))) told = shell ? "The whole screen could not be taken." : "This browser did not allow full screen.";
  }
  $effect(() => {
    const stop = onFull((on) => { full = on; });
    // However this is left, what comes after has its bars back.
    return () => { stop(); setFull(false); };
  });

  // ------------------------------------------------------------------ closer
  //
  // Two fingers hold a page closer, in the hand and while writing on it, and
  // one finger then moves it.  Only the picture is scaled, so nothing that
  // works out where a pen is has to know: it asks where the page is.
  const whole = () => { zoom = WHOLE; closer = 1; };
  const around = () => {
    const box = scroller();
    return { width: stageW, height: stageH, tall: box?.querySelector<HTMLElement>(".zoomer")?.offsetHeight || stageH, scroll: box?.scrollTop ?? 0 };
  };
  const touches = new Map<number, { x: number; y: number }>();
  let pinch: { from: { x: number; y: number }; apart: number; was: Zoom } | null = null;
  function fingers() {
    const box = stage!.getBoundingClientRect(), [a, b] = [...touches.values()];
    return { middle: { x: (a.x + b.x) / 2 - box.left, y: (a.y + b.y) / 2 - box.top }, apart: Math.max(20, Math.hypot(a.x - b.x, a.y - b.y)) };
  }
  function letGo() {
    pinch = null;
    if (zoom.z < 1.08) whole(); else closer = zoom.z;
  }
  /** Closer or further with the buttons and the wheel, round a place on the stage. */
  function zoomBy(times: number, round = { x: stageW / 2, y: stageH / 2 }) {
    if (writing) commitText();
    if (half) return;
    zoom = zoomed(zoom, round, round, times, around());
    letGo();
  }
  function onwheel(e: WheelEvent) {
    if (!stage || (!e.ctrlKey && zoom.z === 1)) return;
    e.preventDefault();
    const box = stage.getBoundingClientRect(), round = { x: e.clientX - box.left, y: e.clientY - box.top };
    if (e.ctrlKey) zoomBy(Math.exp(-e.deltaY / 400), round);
    else zoom = zoomed(zoom, round, { x: round.x - e.deltaX, y: round.y - e.deltaY }, 1, around());
  }

  // ---------------------------------------------------------------- settings

  async function remap(change: () => void | Promise<void>) {
    // Keep the player on the same music while what is turned through changes.
    const l = leaf, e = entry;
    const index = e?.surface === "score" ? e.indexes[prof(e)] : null;
    const bar = l?.kind === "page" && index ? firstBarOn(index, l.page) : null;
    const was = e?.surface;
    await change();
    await tick();
    if (!l || !e) return;
    const now = entries[l.entry];
    let page = l.kind === "page" ? l.page : 1;
    const fresh = now?.surface === "score" ? now.indexes[prof(now)] : null;
    if (now && now.surface !== was) page = 1;
    if (now?.surface === "score" && was === "score" && fresh && bar !== null) page = pageOfBar(fresh, bar) ?? 1;
    at = l.kind === "card" ? all.findIndex((x) => x.kind === "card" && x.entry === l.entry) : leafOf(all, l.entry, page);
    if (at < 0) at = 0;
    half = false;
  }

  function setSurface(surface: "score" | "scan") {
    if (!leaf || !entry || entry.surface === surface) return;
    const i = leaf.entry;
    selected = null;
    remap(() => patch(i, { surface }));
  }

  // The level the settings panel is setting: common, this set list, this piece.
  const scopeNow = $derived<Scope | null>(level === "common" ? { level: "common" }
    : level === "setlist" ? (setlistId ? { level: "setlist", id: setlistId } : null)
    : entry ? { level: "piece", id: entry.pieceId } : null);

  /** Set one setting at the level chosen (or, with `undefined`, inherit it
   *  again).  It is in force at once and sent behind; the player stays on
   *  the same music while what is turned through changes. */
  const setPref = (key: Key, value: Prefs[Key] | undefined) => setPrefs({ [key]: value } as Overrides);
  // What has been pressed and is still being laid out: a second press adds to
  // it, and the panel shows it at once.
  let coming: typeof prefsAll | null = $state.raw(null);
  function setPrefs(values: Overrides) {
    const scope = scopeNow;
    if (!scope) return;
    const before = coming ?? prefsAll;
    const set = withValues(levelOf(before, scope), values);
    const next = withLevel(before, scope, set);
    coming = next;
    running?.stop();
    remap(async () => {
      // A print not fetched yet is fetched before it is asked for, so that
      // no piece is without pages for a moment.
      const loaded = await Promise.all(entries.map((e) => {
        const wanted = print(inForce(next, setlistId || null, e.pieceId).values);
        return e.indexes[wanted] || !e.versionId ? null : loadIndex(e, wanted).then((index) => [wanted, index] as const, () => null);
      }));
      entries = entries.map((e, i) => (loaded[i]?.[1] ? { ...e, indexes: { ...e.indexes, [loaded[i]![0]]: loaded[i]![1]! } } : e));
      if (coming !== next) return;                 // one pressed since has this in it
      prefsAll = next;
      coming = null;
    }).catch((e) => { coming = null; notice = (e as Error).message; });
    savePrefs(api, before, scope, set).then((done) => {
      notice = done.sent ? "" : "Kept on this device. It is sent when the server can be reached.";
    }, (e) => { coming = null; prefsAll = before; notice = (e as Error).message; });
  }

  // A piece opened before it was read has only its scan.  Whether it has
  // been read since is asked when the bar is shown, when the tab is seen
  // again and when the network comes back: never on a timer while a page is
  // being read.  What is on the stand does not change; the engraving
  // becomes something that can be chosen.
  let asking = false;
  async function refreshUnread() {
    if (asking || loading) return;
    asking = true;
    try {
      for (const blank of entries) {
        if (!blank.piece || blank.versionId) continue;
        try {
          const piece = await api.get<Piece>(`/api/pieces/${blank.pieceId}`);
          const versionId = piece.current_version_id;
          if (!versionId) continue;
          const index = await loadIndex({ ...blank, versionId }, prof(blank));
          const version = await api.get<Version>(`/api/versions/${versionId}`);
          const doubts = version.doubts.filter((d) => d.state === "open" && !d.resolved && typeof d.measure === "number")
            .map((d) => d.measure as number);
          const i = indexOfEntry(blank.key);
          if (i >= 0 && index) patch(i, { piece, versionId, doubts, indexes: { ...entries[i].indexes, [prof(blank)]: index }, problem: "" });
        } catch { /* asked again the next time */ }
      }
    } finally { asking = false; }
  }
  $effect(() => { if (chrome && !loading) untrack(() => { refreshUnread(); }); });

  function toggleLayer(id: string) {
    if (!leaf || !entry) return;
    const hidden = entry.hidden.includes(id) ? entry.hidden.filter((h) => h !== id) : [...entry.hidden, id];
    patch(leaf.entry, { hidden });
    if (hidden.includes(settings.layer)) notice = "The layer you draw on is hidden: new markings will not show until it is shown again.";
    else notice = "";
  }

  function goTo() {
    if (!leaf || !entry) return;
    const index = entry.surface === "score" ? entry.indexes[prof(entry)] : null;
    if (gotoBar.trim() && index) {
      const from = leaf.kind === "page" ? firstBarOn(index, leaf.page) ?? 0 : 0;
      const bar = barNumbered(index, gotoBar, from);
      const page = bar === null ? null : pageOfBar(index, bar);
      if (page === null) { notice = `There is no bar numbered ${gotoBar.trim()} in this piece.`; return; }
      jump(leafOf(all, leaf.entry, page));
    } else if (gotoPage.trim()) {
      const page = Number.parseInt(gotoPage, 10);
      if (!(page >= 1 && page <= pagesOf(entry))) { notice = `This piece has pages 1 to ${pagesOf(entry)}.`; return; }
      jump(leafOf(all, leaf.entry, page));
    } else return;
    notice = ""; gotoBar = ""; gotoPage = ""; panel = null;
  }

  // ---------------------------------------------------------------- markings

  function startAnnotating(first: Tool = "pen") {
    tool = first; chrome = false; panel = null; half = false;
  }
  function stopAnnotating() {
    if (writing) commitText();
    tool = "none"; selected = null; panel = null; cancelWork(); whole();
    syncAll();
  }
  function cancelWork() { live = null; ghost = []; hide = null; workLeaf = -1; drag = null; }

  /** Do one thing to a piece's markings.  It is a row of the piece's
   *  history, named from what it put on and took off (`hint` says why, where
   *  that cannot be told), and can be undone here or on another device. */
  function act(entryIndex: number, added: Marking[], removed: Marking[], hint?: Hint, page: number | null = leaf?.kind === "page" ? leaf.page : null) {
    const e = entries[entryIndex];
    if (!e) return;
    told = "";
    e.marks.act({ added, removed }, { ...describe(added, removed, hint, page), surface: e.surface, page: hint === "unplaced" ? null : page });
    syncSoon(e.key);
  }

  // The history: undo, redo, and going straight to a row.
  let told = $state("");                    // what the last undo or redo did, said in a line
  let onlyThisPage = $state(false);
  let historyList: HTMLElement | undefined = $state();
  const rows = $derived.by(() => { void entry?.rev; return entry ? ordered(entry.marks.actions) : []; });
  const standing = $derived.by(() => { void entry?.rev; return entry ? position(entry.marks.actions) : -1; });
  /** The pages a row's markings are on as the piece is printed now; the
   *  page it was made on where none of them can be placed any more. */
  function pagesOfRow(a: Action): number[] {
    const view = entry ? viewOf(entry) : null;
    const found = new Set<number>();
    if (entry && view) {
      for (const id of [...a.added, ...a.removed]) {
        const m = entry.marks.live.get(id) ?? entry.marks.gone.get(id);
        const p = m ? place(m, view) : null;
        if (p) found.add(p.page);
      }
    }
    if (!found.size && a.page !== null && a.surface === entry?.surface) found.add(a.page);
    return [...found].sort((x, y) => x - y);
  }
  const pagesShown = $derived(shown.map((i) => all[i]).filter((l) => l.kind === "page").map((l) => (l as { page: number }).page));
  const listed = $derived(rows.map((a, i) => ({ a, i, pages: pagesOfRow(a) }))
    .filter((r) => r.a.surface === entry?.surface && (!onlyThisPage || r.pages.some((p) => pagesShown.includes(p)))));
  function say(done: { action: Action; missed: number } | null, verb: string) {
    if (!done) return;
    const pages = pagesOfRow(done.action);
    told = `${verb}: ${done.action.label}${pages.length && !pages.some((p) => pagesShown.includes(p)) ? ` (page ${pages[0]})` : ""}`
      + (done.missed ? ". Part of it had already been changed by something done later." : "");
  }
  function undo() { if (entry) { selected = null; say(entry.marks.undo(), "Undone"); syncSoon(entry.key); } }
  function redo() { if (entry) { selected = null; say(entry.marks.redo(), "Done again"); syncSoon(entry.key); } }
  function jumpTo(index: number) {
    if (!entry) return;
    selected = null;
    const took = entry.marks.jump(index);
    told = took ? `${took} row${took === 1 ? "" : "s"} of the history ${took === 1 ? "was" : "were"} gone through.` : "";
    syncSoon(entry.key);
  }
  function olderHistory() {
    const e = entry;
    if (!e) return;
    e.marks.older((before) => api.get(`/api/pieces/${e.pieceId}/history?before=${before}`)).catch((err) => { notice = (err as Error).message; });
  }
  // The newest row is at the bottom, and that is where the list opens.
  $effect(() => { if (panel === "history" && historyList) { void rows.length; historyList.scrollTop = historyList.scrollHeight; } });
  const ICONS: Record<ActionKind, typeof PenLine> = {
    pen: PenLine, highlight: Highlighter, stamp: StampIcon, line: Spline, text: Type, erase: Eraser, clear: Trash2, move: Hand,
    size: Scaling, colour: Palette, layer: Layers, edit: Pencil, remove: Trash2,
  };

  function clearPage() {
    const targets = shown.map((i) => all[i]).filter((l) => l.kind === "page");
    const gone = targets.flatMap((l) => itemsOf(l).map((p) => p.m));
    if (!gone.length || !leaf) return;
    if (!confirm(`Remove the ${gone.length} marking${gone.length === 1 ? "" : "s"} shown on ${targets.length > 1 ? "these pages" : "this page"}? Undo brings them back.`)) return;
    selected = null;
    act(leaf.entry, [], gone, "clear");
  }

  type Loc = { leaf: number; entry: number; page: number; rect: DOMRect; view: View };
  function locate(clientX: number, clientY: number, only = -1): Loc | null {
    if (!stage) return null;
    let best: { el: HTMLElement; d: number } | null = null;
    for (const el of stage.querySelectorAll<HTMLElement>(".screen.shown [data-leaf]")) {
      if (only >= 0 && Number(el.dataset.leaf) !== only) continue;
      const r = el.getBoundingClientRect();
      const dx = Math.max(r.left - clientX, 0, clientX - r.right), dy = Math.max(r.top - clientY, 0, clientY - r.bottom);
      const d = Math.hypot(dx, dy);
      if (!best || d < best.d) best = { el, d };
    }
    if (!best || (only < 0 && best.d > 0)) return null;
    const index = Number(best.el.dataset.leaf), l = all[index];
    const e = l?.kind === "page" ? entries[l.entry] : null;
    const view = e ? viewOf(e) : null;
    if (!l || l.kind !== "page" || !e || !view) return null;
    return { leaf: index, entry: l.entry, page: l.page, rect: best.el.getBoundingClientRect(), view };
  }
  const px = (loc: Loc, e: PointerEvent) => (e.clientX - loc.rect.left) / loc.rect.width;
  const py = (loc: Loc, e: PointerEvent) => (e.clientY - loc.rect.top) / loc.rect.width;

  function pickedOn(leafIndex: number): Picked | null {
    if (!selected) return null;
    const p = itemsOf(all[leafIndex]).find((x) => x.m.id === selected);
    if (!p || (hide?.has(p.m.id) ?? false)) return null;
    // The box is never smaller than a finger can find.
    const b = bounds(p), least = 0.012;
    const padX = Math.max(0.004, (least - (b.x1 - b.x0)) / 2), padY = Math.max(0.004, (least - (b.y1 - b.y0)) / 2);
    const rect = { x0: b.x0 - padX, y0: b.y0 - padY, x1: b.x1 + padX, y1: b.y1 + padY };
    const handles = p.m.kind === "span"
      ? [{ x: p.x, y: p.y, kind: "start" }, { x: p.x2, y: p.y2, kind: "end" }]
      : [{ x: rect.x1, y: rect.y1, kind: "size" }];
    return { rect, handles };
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
  /** Whether a drag across moves the page with it: only where a turn slides,
   *  and a turn is a whole screen. */
  const follows = () => cur.turnBy !== "tap" && cur.animation === "slide" && !calm && !halves && !half
    && !(cur.fit === "width" && !two) && !writing && zoom.z === 1;

  const inkWidth = () => settings.width * WIDTH_UNIT;

  function stampInHand(x: number, y: number, loc: Loc): Placed {
    const m: Marking = { id: "in-hand", kind: "stamp", layer: settings.layer, colour: settings.colour, stamp: settings.stamp,
      size: settings.stampSize, anchor: { surface: "scan", page: loc.page, x, y } };
    return { m, page: loc.page, x, y, unit: unitOf(loc.view), x2: x, y2: y };
  }
  function spanInHand(x1: number, y1: number, x2: number, y2: number, loc: Loc): Placed {
    const m: Marking = { id: "in-hand", kind: "span", layer: settings.layer, colour: settings.colour, stamp: settings.stamp,
      size: 0.8 * settings.stampSize, anchor: { surface: "scan", page: loc.page, x: x1, y: y1 },
      to: { surface: "scan", page: loc.page, x: x2, y: y2 }, d: [0, 0] };
    return { m, page: loc.page, x: x1, y: y1, unit: unitOf(loc.view), x2, y2 };
  }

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

  function onpointerdown(e: PointerEvent) {
    if (e.pointerType === "pen") penSeen = true;
    if (e.pointerType === "touch") {
      touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
      // A second finger: what the first began (a stroke, a page sliding) was not meant.
      if (touches.size === 2 && !penDown && !half && !writing && stage) {
        if (drag?.kind === "gesture" && drag.follows) { unstyle(scroller(), scroller(screen + drag.follows)); }
        cancelWork();
        stage.setPointerCapture?.(e.pointerId);
        const { middle, apart } = fingers();
        pinch = { from: middle, apart, was: zoom };
        return;
      }
      if (pinch) return;
    }
    if (drag || (e.pointerType === "mouse" && e.button !== 0)) return;
    if (writing) { commitText(); return; }
    const drawing = tool !== "none" && draws(e.pointerType, penSeen, penDown, settings.finger);
    const loc = drawing ? locate(e.clientX, e.clientY) : null;
    stage?.setPointerCapture?.(e.pointerId);
    if (!drawing || !loc) {
      // Anything that does not draw turns the page, as it does while reading.
      drag = { kind: "gesture", id: e.pointerId, x0: e.clientX, y0: e.clientY, t0: e.timeStamp,
               scroll0: scroller()?.scrollTop ?? 0, scrolled: false, follows: 0, was: zoom };
      return;
    }
    if (e.pointerType === "pen") penDown = true;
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
        else drag = { kind: "gesture", id: e.pointerId, x0: e.clientX, y0: e.clientY, t0: e.timeStamp, scroll0: scroller()?.scrollTop ?? 0, scrolled: true, follows: 0, was: zoom };
      } else if (tool === "text") {
        drag = { kind: "text", id: e.pointerId, loc, x0: x, y0: y };
      } else if (isSpan(settings.stamp)) {
        selected = null;
        drag = { kind: "span", id: e.pointerId, loc, x0: x, y0: y };
        ghost = [spanInHand(x, y, x, y, loc)];
      } else {
        selected = null;
        drag = { kind: "stamp", id: e.pointerId, loc };
        ghost = [stampInHand(x, y, loc)];
      }
    }
  }

  function drawLive() {
    if (drag?.kind !== "ink") return;
    const K = 1000;
    const width = (drag.highlighter ? HIGHLIGHT_WIDTH : inkWidth()) * unitOf(drag.loc.view) * K;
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

  function onpointermove(e: PointerEvent) {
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
        const box = scroller();
        if (box) { box.scrollTop = drag.scroll0 - dy; drag.scrolled = true; }
      }
      // Sliding: the page follows the finger that drags it, with the page it
      // is being turned to beside it.
      if (follows() && !drag.scrolled && (drag.follows || (Math.abs(dx) > 10 && Math.abs(dx) > Math.abs(dy) * 1.2))) {
        const way = dx < 0 ? 1 : -1;
        if (!drag.follows) running?.stop();
        if (drag.follows && drag.follows !== way) unstyle(scroller(screen + drag.follows));
        drag.follows = way;
        const to = turn({ screen, half: false }, way, list, all, false).screen;
        const a = scroller(), b = to === screen ? null : scroller(to);
        // at either end there is nothing to turn to: the page gives a little and no more
        if (a) a.style.transform = shift(b ? dx : dx * 0.25);
        if (b) { b.style.visibility = "visible"; b.style.transform = shift(dx + way * (stageW + 16)); }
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
    else if (drag.kind === "stamp") ghost = [stampInHand(x, y, loc)];
    else if (drag.kind === "span") ghost = [spanInHand(drag.x0, drag.y0, x, y, loc)];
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
    const loc = done.loc, x = px(loc, e), y = py(loc, e), unit = unitOf(loc.view);
    if (e.type === "pointercancel") { cancelWork(); return; }
    if (done.kind === "ink") {
      const points = simplify(done.points, 0.5 / loc.rect.width);
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const [a, b] of points) { x0 = Math.min(x0, a); x1 = Math.max(x1, a); y0 = Math.min(y0, b); y1 = Math.max(y1, b); }
      const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      const anchor = anchorAt(loc.view, loc.page, cx, cy);
      if (anchor) {
        // The stroke is kept relative to where the anchor really is, so it
        // comes back exactly where it was drawn.
        act(loc.entry, [{
          id: newId(), kind: "ink", layer: settings.layer, anchor, tool: done.highlighter ? "highlighter" : "pen",
          colour: done.highlighter ? settings.highlight : settings.colour,
          width: done.highlighter ? HIGHLIGHT_WIDTH : inkWidth(),
          points: flat(points.map(([a, b, p]) => [(a - cx) / unit, (b - cy) / unit, p])),
        }], []);
      }
    } else if (done.kind === "erase") {
      if (done.gone.size) act(loc.entry, [], [...done.gone.values()], "erase", loc.page);
    } else if (done.kind === "stamp") {
      const anchor = anchorAt(loc.view, loc.page, x, y);
      if (anchor) {
        const made: Marking = { id: newId(), kind: "stamp", layer: settings.layer, colour: settings.colour, anchor,
          stamp: settings.stamp, size: settings.stampSize };
        act(loc.entry, [made], []);
        selected = made.id;
        settings.recent = used(settings.recent, settings.stamp);
      }
    } else if (done.kind === "span") {
      // A tap with no drag still leaves something to take by its ends.
      const short = Math.hypot(x - done.x0, y - done.y0) * loc.rect.width < 10;
      const made = spanBetween(loc.view, loc.page, done.x0, done.y0, short ? done.x0 + 3 * unit : x, short ? done.y0 : y,
        { stamp: settings.stamp, size: clampSize(0.8 * settings.stampSize), colour: settings.colour, layer: settings.layer });
      if (made) {
        act(loc.entry, [made], []);
        selected = made.id;
        settings.recent = used(settings.recent, settings.stamp);
      }
    } else if (done.kind === "move") {
      if (done.far) {
        const dx = x - done.x0, dy = y - done.y0, p = done.p;
        let made: Marking | null = null;
        if (p.m.kind === "span") made = spanBetween(loc.view, loc.page, p.x + dx, p.y + dy, p.x2 + dx, p.y2 + dy, p.m);
        else {
          const anchor = anchorAt(loc.view, loc.page, p.x + dx, p.y + dy);
          made = anchor ? movedTo(p.m, anchor) : null;
        }
        if (made) { act(loc.entry, [made], [p.m], "move", loc.page); selected = made.id; }
      } else selected = done.p.m.id;
    } else if (done.kind === "size") {
      const factor = Math.hypot(x - done.p.x2, y - done.p.y2) / done.d0;
      if (Math.abs(factor - 1) > 0.03) {
        const made = scaledBy(done.p.m, factor);
        act(loc.entry, [made], [done.p.m], "size", loc.page);
        selected = made.id;
      }
    } else if (done.kind === "end") {
      const p = done.p;
      if (p.m.kind === "span") {
        const made = done.which === "start" ? spanBetween(loc.view, loc.page, x, y, p.x2, p.y2, p.m)
                                            : spanBetween(loc.view, loc.page, p.x, p.y, x, y, p.m);
        if (made) { act(loc.entry, [made], [p.m], "end", loc.page); selected = made.id; }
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

  // Text is typed into a box laid over the page where it was tapped.
  const TEXT_SIZE = 0.8;
  function beginText(loc: Loc, x: number, y: number, replaces: Text | null) {
    const box = stage!.getBoundingClientRect();
    const size = (replaces?.size ?? TEXT_SIZE * settings.stampSize) * unitOf(loc.view) * loc.rect.width;
    writing = { leaf: loc.leaf, page: loc.page, entry: loc.entry, x, y, left: loc.rect.left - box.left + x * loc.rect.width,
                top: loc.rect.top - box.top + y * loc.rect.width, px: Math.max(size, 14), value: replaces?.text ?? "", replaces };
    selected = null;
  }
  let typingBox: HTMLTextAreaElement | undefined = $state();
  $effect(() => { if (writing && typingBox) typingBox.focus(); });
  function commitText() {
    const w = writing;
    writing = null;
    if (!w) return;
    const text = w.value.replace(/\s+$/g, "");
    const e = entries[w.entry], view = e ? viewOf(e) : null;
    if (!view) return;
    const old = w.replaces as Text | null;
    if (!text) { if (old) act(w.entry, [], [old], "remove", w.page); return; }
    if (old && old.text === text) return;
    const anchor = old ? old.anchor : anchorAt(view, w.page, w.x, w.y);
    if (!anchor) return;
    const made: Text = { id: newId(), kind: "text", layer: old?.layer ?? settings.layer, colour: old?.colour ?? settings.colour,
      anchor, text: text.slice(0, 500), size: old?.size ?? clampSize(TEXT_SIZE * settings.stampSize) };
    act(w.entry, [made], old ? [old] : [], old ? "edit" : undefined, w.page);
    selected = made.id;
  }
  function editSelectedText() {
    const found = selectedPlaced();
    if (!found || found.p.m.kind !== "text" || !stage) return;
    const el = stage.querySelector<HTMLElement>(`.screen.shown [data-leaf="${found.leaf}"]`);
    const e = entries[all[found.leaf].entry], view = e ? viewOf(e) : null;
    if (!el || !view) return;
    beginText({ leaf: found.leaf, entry: all[found.leaf].entry, page: found.p.page, rect: el.getBoundingClientRect(), view },
      found.p.x, found.p.y, found.p.m);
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
  function removeSelected() {
    const found = selectedPlaced();
    if (!found) return;
    act(all[found.leaf].entry, [], [found.p.m], "remove", found.p.page);
    selected = null;
  }
  function resizeSelected(factor: number) {
    const found = selectedPlaced();
    if (!found) return;
    const made = scaledBy(found.p.m, factor);
    act(all[found.leaf].entry, [made], [found.p.m], "size", found.p.page);
    selected = made.id;
  }
  function recolourSelected(colour: string) {
    const found = selectedPlaced();
    if (!found || found.p.m.kind === "ink" && found.p.m.tool === "highlighter") return;
    if (found.p.m.colour === colour) return;
    const made = { ...found.p.m, id: newId(), colour } as Marking;
    act(all[found.leaf].entry, [made], [found.p.m], "colour", found.p.page);
    selected = made.id;
  }
  /** Put the marking picked on another layer: off this one, on that one. */
  function relayerSelected(layer: string) {
    const found = selectedPlaced();
    if (!found || found.p.m.layer === layer) return;
    const made = { ...found.p.m, id: newId(), layer } as Marking;
    act(all[found.leaf].entry, [made], [found.p.m], "layer", found.p.page);
    selected = entry?.hidden.includes(layer) ? null : made.id;
  }

  function pickStamp(id: string) {
    settings.stamp = id;
    tool = "stamp"; selected = null; panel = null;
  }
  function pickColour(name: string) {
    if (tool === "highlighter") settings.highlight = name;
    else { settings.colour = name; recolourSelected(name); }
  }

  function dropUnplaced(which: Marking[]) {
    if (!leaf || !which.length) return;
    if (!confirm(`Remove ${which.length === 1 ? "this marking" : `these ${which.length} markings`}? ${which.length === 1 ? "It belongs" : "They belong"} to a bar this version no longer has.`)) return;
    act(leaf.entry, [], which, "unplaced");
  }

  const openDoubts = $derived(entry?.doubts.length ?? 0);
  const canUndo = $derived.by(() => { void entry?.rev; return entry?.marks.canUndo ?? false; });
  const canRedo = $derived.by(() => { void entry?.rev; return entry?.marks.canRedo ?? false; });
  const waiting = $derived(entries.reduce((n, e) => n + (e.rev >= 0 ? e.marks.pending.length : 0), 0));
  const trouble = $derived(entries.map((e) => (e.rev >= 0 ? e.marks.trouble : "")).find(Boolean) ?? "");
  const where = $derived.by(() => {
    if (!leaf || !entry) return "";
    const position = setlist ? ` · ${leaf.entry + 1} of ${entries.length} in ${setlist.name}` : "";
    if (leaf.kind === "card") return `Next piece${position}`;
    const last = all[shown[shown.length - 1]];
    const pages = shown.length > 1 && last.kind === "page" ? `Pages ${leaf.page} and ${last.page}` : `Page ${leaf.page}`;
    return `${pages} of ${pagesOf(entry)}${position}`;
  });
  const canScan = $derived((entry?.scanPages ?? 0) > 0);
  const canScore = $derived(!!entry?.indexes[profile]);
  const surround = $derived(surroundOf(cur));
  const paperOf = (l: Leaf) => effs[l.entry]?.paper ?? cur.paper;
  const colours = $derived(tool === "highlighter" ? HIGHLIGHTS : INKS);
  const colourNow = $derived(tool === "highlighter" ? settings.highlight : settings.colour);

  // What the measuring run (`measure.svelte.ts`) may ask of the stand; each
  // resolves once the change is on the screen.  A turn that moves settles in
  // the same moment it marks "sheeets-turn-settled"; one shown at once has
  // no `running` to wait for.
  const pageShown = () => !!document.querySelector(".viewer .screen.shown .paper") && !document.querySelector(".viewer .screen.shown .paper .wait");
  const editorShown = () => Number(document.querySelector<HTMLElement>(".editor .paper[data-drawn]")?.dataset.drawn ?? 0) > 0;
  // The piece is read while the viewer is here: a prop read after it has gone
  // is its default.  A set list being played offers no opening.
  const measured = untrack(() => pieceId);
  $effect(() => offer({
    ...(measured ? {
      open: async () => { go(`view/${measured}`); await until(pageShown, "The first page"); },
      mode: async (to: "play" | "edit" | "check") => { if (to === "edit") { go(`edit/${measured}`); await until(editorShown, "The editor's page"); } },
    } : {}),
    turn: async (by) => { await step(by); await until(() => !running, "The turn"); },
    pinch: async (scale) => {
      if (scale <= 1) { whole(); return; }
      const middle = { x: stageW / 2, y: stageH / 2 };
      zoom = zoomed(WHOLE, middle, middle, scale, around());
      await tick();
    },
    noop: async () => {},
  }));
</script>

<svelte:window {onkeydown} />

<div class="viewer" bind:this={frame} class:annotating={tool !== "none"} data-leaf={at} data-half={half} data-where={where} data-title={entry?.title ?? ""}
  data-waiting={waiting} data-tool={tool} data-paper={cur.paper} data-animation={cur.animation} data-step={cur.step} data-surround={cur.surround} data-zoom={Math.round(zoom.z * 100)} data-print={profile}
  data-fold={Math.round(fold.f * 1000) / 1000} style:background={surround}>
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="stage" bind:this={stage} class:drawing={tool !== "none"} {onwheel} {onpointerdown} {onpointermove} onpointerup={onpointerup}
    onpointercancel={onpointerup} oncontextmenu={(e) => e.preventDefault()}>
    {#if loading}
      <p class="gate">Opening…</p>
    {:else if fatal}
      <div class="gate"><p class="error">{fatal}</p><button class="vbtn solid" onclick={close}>Back</button></div>
    {:else}
      {#each mounted as s (keyOf(list[s]))}
        {@const leafIndexes = list[s]}
        <div class="screen" class:shown={s === screen} class:over={half && s === screen + 1} style:--fold={half && s === screen + 1 ? `${stageH - fold.px}px` : null} class:scrolls={cur.fit === "width" && !two}
          data-screen={s} aria-hidden={s !== screen}>
          <div class="zoomer" style:transform={s === screen && zoom.z > 1 ? `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.z})` : null}>
          {#each leafIndexes as i (i)}
            {@const l = all[i]}
            {#if l.kind === "card"}
              {@const e = entries[l.entry]}
              <div class="between" data-card={l.entry}>
                <p class="eyebrow">{l.entry === 0 ? "This set list starts with" : "Next"} · {l.entry + 1} of {entries.length}</p>
                <h2>{e?.title || "A piece that is no longer in the library"}</h2>
                {#if e?.note}<p class="say">{e.note}</p>{/if}
                {#if e?.problem}<p class="error">{e.problem}</p>
                {:else if e && !pagesOf(e)}<p class="error">This piece has no pages to show.</p>
                {:else}<p class="hint">Turn the page to begin.</p>{/if}
              </div>
            {:else}
              {@const size = sizeOf(l, leafIndexes.length)}
              <PageLayer leaf={i} picture={pictureOf(l)} problem={problemOf(l)}
                width={size.width} height={size.height} paper={paperOf(l)} items={off["no-markings"] ? [] : itemsOf(l)}
                hide={workLeaf === i ? hide : null} ghost={workLeaf === i ? ghost : []} live={workLeaf === i ? live : null}
                picked={s === screen ? pickedOn(i) : null} doubts={doubtsOf(l)} heard={heardOn(l)}
                wait={s === screen || (half && s === screen + 1) ? 0 : s > screen ? 1 : 40} closer={s === screen ? closer : 1} />
            {/if}
          {/each}
          </div>
        </div>
      {/each}
      {#if foldShown}<div class="fold" class:trying={!half} aria-hidden="true" style:top={`${fold.px}px`}></div>{/if}
    {/if}

    {#if writing}
      <textarea class="typing" bind:this={typingBox} rows="1" style:left={`${writing.left}px`} style:top={`${writing.top}px`}
        style:font-size={`${writing.px}px`} style:color={inkColour(settings.colour, night)} bind:value={writing.value}
        placeholder="Type a note" onpointerdown={(e) => e.stopPropagation()}
        onkeydown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); commitText(); } else if (e.key === "Escape") { writing = null; } }}
        onblur={commitText}></textarea>
    {/if}
  </div>

  {#if chrome && tool === "none" && !loading}
    <header class="bar">
      <button class="vbtn" onclick={close} title="Close" aria-label="Close the viewer"><ArrowLeft size={22} strokeWidth={1.75} /></button>
      <div class="names">
        <div class="title">{entry?.title ?? ""}</div>
        <div class="sub">{where}</div>
      </div>
      {#if openDoubts}
        <a class="badge caution doubts" href={`#/review/${entry?.pieceId}`} title="Bars the reading is not sure of. Open the review.">
          <TriangleAlert size={14} strokeWidth={1.75} />{openDoubts} open doubt{openDoubts === 1 ? "" : "s"}</a>
      {/if}
      <div class="seg big" role="group" aria-label="What is shown">
        <button class:on={entry?.surface === "score"} disabled={!canScore} onclick={() => setSurface("score")}>Engraved</button>
        <button class:on={entry?.surface === "scan"} disabled={!canScan} onclick={() => setSurface("scan")}>Scan</button>
      </div>
      <button class="vbtn" class:on={panel === "goto"} onclick={() => (panel = panel === "goto" ? null : "goto")} title="Go to a page or a bar (G)" aria-label="Go to"><Hash size={22} strokeWidth={1.75} /></button>
      {#if setlist}
        <button class="vbtn" class:on={panel === "list"} onclick={() => (panel = panel === "list" ? null : "list")} title="The set list" aria-label="The set list"><ListMusic size={22} strokeWidth={1.75} /></button>
      {/if}
      <button class="vbtn" class:on={panel === "view"} onclick={() => (panel = panel === "view" ? null : "view")} title="How the page is shown" aria-label="View settings"><Settings2 size={22} strokeWidth={1.75} /></button>
      {#if entry?.versionId}<a class="vbtn" href={`#/edit/${entry.pieceId}`} title="Edit the music" aria-label="Edit the music"><FileMusic size={22} strokeWidth={1.75} /></a>{/if}
      {#if entry?.versionId}<button class="vbtn" class:on={!!listening} onclick={() => (listening ? stopListening() : startListening())} title="Listen to it" aria-label="Listen to it" aria-pressed={!!listening} data-listen-start><Headphones size={22} strokeWidth={1.75} /></button>{/if}
      <button class="vbtn" onclick={() => startAnnotating()} title="Write on the page" aria-label="Write on the page" disabled={leaf?.kind !== "page"}><Pencil size={22} strokeWidth={1.75} /></button>
      <button class="vbtn wideonly" onclick={fullscreen} title={full ? "Leave full screen" : "Full screen"} aria-label={full ? "Leave full screen" : "Full screen"} aria-pressed={full}>
        {#if full}<Minimize size={22} strokeWidth={1.75} />{:else}<Maximize size={22} strokeWidth={1.75} />{/if}</button>
    </header>
  {/if}

  {#if panel && panel !== "stamps"}
    <aside class="sheet" class:low={tool !== "none"}>
      <div class="sheethead">
        <h3>{panel === "view" ? "Viewer settings" : panel === "goto" ? "Go to" : panel === "list" ? setlist?.name : panel === "layers" ? "Layers" : panel === "history" ? "History" : "Markings with no bar"}</h3>
        <button class="vbtn small" onclick={() => (panel = null)} aria-label="Close this panel"><X size={20} strokeWidth={1.75} /></button>
      </div>
      {#if panel === "view"}
        <div class="seg big levels" role="group" aria-label="Which settings">
          <button class:on={level === "common"} aria-pressed={level === "common"} onclick={() => (level = "common")}>Common</button>
          {#if setlistId}<button class:on={level === "setlist"} aria-pressed={level === "setlist"} onclick={() => (level = "setlist")}>This set list</button>{/if}
          <button class:on={level === "piece"} aria-pressed={level === "piece"} disabled={!entry} onclick={() => (level = "piece")}>This piece</button>
        </div>
        <p class="hint">{level === "common" ? "For every piece, on every device, unless a set list or a piece has its own."
          : level === "setlist" ? `Only while ${setlist?.name ?? "this set list"} is played. A piece's own settings still win.`
          : `Only for ${entry?.title || "this piece"}, wherever it is played.`}</p>
        {#if scopeNow}
          <ViewerPrefs all={coming ?? prefsAll} scope={scopeNow} context={{ setlist: setlistId || null, piece: entry?.pieceId ?? null }}
            onset={setPref} onsetmany={setPrefs} onpreview={(key, value) => { if (key === "part") trying = value as number | null; }} compact />
        {/if}
        <div class="eyebrow">This device only</div>
        <label class="check"><input type="checkbox" bind:checked={settings.full} onchange={() => setFull(settings.full)} /><span>Use the whole screen<small>{shell && /Android/.test(navigator.userAgent) ? "Hides the status bar and the navigation bar while a piece is open. Swipe in from the edge to see them for a moment." : "A piece opens in full screen."}</small></span></label>
        <label class="check"><input type="checkbox" bind:checked={settings.finger} /><span>A finger may draw<small>Until a pen touches the screen. After that, only the pen draws and a finger turns the page.</small></span></label>
        <p class="hint">{!cur.awake ? "The screen is not kept on (see Keep the screen on)." : awake === "on" ? "The screen is kept awake while this is open." : awake === "unsupported" ? "This browser cannot keep the screen awake: set the device's screen timeout yourself." : "The screen is not being kept awake just now."}</p>
      {:else if panel === "goto"}
        <form class="goto" onsubmit={(e) => { e.preventDefault(); goTo(); }}>
          <label class="stack">Page (1 to {entry ? pagesOf(entry) : 0})<input class="field tall" inputmode="numeric" bind:value={gotoPage} /></label>
          {#if entry?.surface === "score"}
            <label class="stack">Bar number<input class="field tall" inputmode="numeric" bind:value={gotoBar} /></label>
          {/if}
          <button class="vbtn solid" type="submit">Go</button>
        </form>
        <div class="row2">
          <button class="vbtn text" onclick={() => { jump(leafOf(all, leaf?.entry ?? 0, 1)); panel = null; }}>First page</button>
          <button class="vbtn text" onclick={() => { jump(leafOf(all, leaf?.entry ?? 0, entry ? pagesOf(entry) : 1)); panel = null; }}>Last page</button>
        </div>
      {:else if panel === "list"}
        <ol class="jump">
          {#each entries as e, i (e.key)}
            <li><button class:on={leaf?.entry === i} onclick={() => { jump(leafOf(all, i, 1)); panel = null; }}>
              <span class="n">{i + 1}</span><span class="t">{e.title || "No longer in the library"}{#if e.note}<small>{e.note}</small>{/if}</span>
              <span class="p">{pagesOf(e) ? `${pagesOf(e)} p.` : "no pages"}</span></button></li>
          {/each}
        </ol>
      {:else if panel === "layers"}
        {#each LAYERS as layer (layer.id)}
          <div class="layer">
            <button class="vbtn small" onclick={() => toggleLayer(layer.id)} aria-pressed={!entry?.hidden.includes(layer.id)}
              title={entry?.hidden.includes(layer.id) ? "Show this layer" : "Hide this layer"} aria-label={`${entry?.hidden.includes(layer.id) ? "Show" : "Hide"} ${layer.label}`}>
              {#if entry?.hidden.includes(layer.id)}<EyeOff size={20} strokeWidth={1.75} />{:else}<Eye size={20} strokeWidth={1.75} />{/if}</button>
            <label class="check grow"><input type="radio" name="layer" value={layer.id} bind:group={settings.layer} /><span>{layer.label}<small>{settings.layer === layer.id ? "New markings go here" : ""}</small></span></label>
            {#if picked && picked.p.m.layer !== layer.id}
              <button class="vbtn text small" onclick={() => relayerSelected(layer.id)} title="Put the marking that is picked on this layer">Move it here</button>
            {/if}
          </div>
        {/each}
        <button class="vbtn text danger" onclick={clearPage}><Trash2 size={18} strokeWidth={1.75} />Clear {shown.length > 1 ? "these pages" : "this page"}</button>
        {#if unplaced.length}
          <button class="vbtn text" onclick={() => (panel = "unplaced")}>{unplaced.length} marking{unplaced.length === 1 ? "" : "s"} with no bar in this version</button>
        {/if}
      {:else if panel === "history"}
        <div class="seg big levels" role="group" aria-label="Which rows">
          <button class:on={!onlyThisPage} aria-pressed={!onlyThisPage} onclick={() => (onlyThisPage = false)}>The whole piece</button>
          <button class:on={onlyThisPage} aria-pressed={onlyThisPage} onclick={() => (onlyThisPage = true)}>{pagesShown.length > 1 ? "These pages" : "This page"}</button>
        </div>
        <p class="hint">Everything done to this piece's markings, on any device, the newest last. Tap a row to go back to the page as it was just after it. The rows below it turn grey and can be done again, until something new is done.</p>
        <ol class="past" bind:this={historyList}>
          {#if entry?.marks.more}
            <li><button class="vbtn text" onclick={olderHistory}>Show older rows</button></li>
          {/if}
          <li><button class="was" class:now={standing === -1} data-row="-1" onclick={() => jumpTo(-1)}>
            <span class="ic"></span><span class="t">{entry?.marks.more ? "Before these rows" : "Before any markings"}</span></button></li>
          {#each listed as { a, i, pages } (a.id)}
            {@const Icon = ICONS[a.kind] ?? PenLine}
            <li><button class="was" class:grey={a.state === "undone"} class:now={i === standing} data-row={i} data-state={a.state} onclick={() => jumpTo(i)}>
              <span class="ic"><Icon size={18} strokeWidth={1.75} /></span>
              <span class="t">{a.label}{#if !a.mine}<small>on another device</small>{/if}</span>
              <span class="p">{pages.length ? `p. ${pages[0]}` : ""}</span></button></li>
          {/each}
        </ol>
        {#if !rows.length}<p class="hint">Nothing has been done to this piece's markings yet.</p>{/if}
      {:else if panel === "unplaced"}
        <p class="hint">These were drawn on a bar that this version of the piece no longer has. They are kept, and are shown again on the version they were drawn on (Library, Make current).</p>
        <ul class="lost">
          {#each unplaced as m (m.id)}
            <li><span>{m.kind === "ink" ? (m.tool === "highlighter" ? "A highlight" : "A pen stroke") : m.kind === "text" ? `Text: ${m.text}` : (stampDef(m.stamp)?.label ?? spanDef(m.stamp)?.label ?? "A stamp")}
              {#if m.anchor.surface === "score"}<small>was on bar {m.anchor.measure + 1}</small>{/if}</span>
              <button class="vbtn small" onclick={() => dropUnplaced([m])} aria-label="Remove this marking"><Trash2 size={18} strokeWidth={1.75} /></button></li>
          {/each}
        </ul>
      {/if}
      {#if notice}<p class="error">{notice}</p>{/if}
    </aside>
  {/if}

  {#if tool === "none" && !loading && !fatal && unplaced.length && chrome}
    <button class="pill" onclick={() => (panel = "unplaced")}>{unplaced.length} marking{unplaced.length === 1 ? "" : "s"} could not be placed on this version</button>
  {/if}
  {#if listening}
    {#key listening}
      <Listen bind:this={listen} load={() => remembered<Sound>(api, `/api/versions/${listening!.versionId}/sound`)} from={firstShown} onbar={sounds} small={!chrome} onmore={() => (chrome = true)}
        onfail={(why) => { told = why; chrome = true; stopListening(); }} onclose={stopListening} />
    {/key}
  {/if}
  {#if zoom.z > 1 && tool === "none"}<button class="pill back" onclick={whole}>{Math.round(zoom.z * 100)}% · Whole page</button>{/if}
  {#if (trouble || told) && (chrome || tool !== "none")}<p class="pill quiet" role="status">{trouble || told}</p>{/if}

  {#if tool !== "none"}
    <div class="tray">
      {#if panel === "stamps"}
        <div class="stamps"><StampPicker current={settings.stamp} recent={settings.recent} onpick={pickStamp} /></div>
      {/if}
      <div class="options">
        {#if picked}
          <span class="lbl">Selected</span>
          <button class="vbtn" onclick={() => resizeSelected(1 / 1.2)} title="Smaller" aria-label="Make it smaller"><Minus size={22} strokeWidth={1.75} /></button>
          <button class="vbtn" onclick={() => resizeSelected(1.2)} title="Larger" aria-label="Make it larger"><Plus size={22} strokeWidth={1.75} /></button>
          {#if picked.p.m.kind === "text"}<button class="vbtn text" onclick={editSelectedText}>Edit text</button>{/if}
          <button class="vbtn" onclick={removeSelected} title="Remove it (Delete)" aria-label="Remove the selected marking"><Trash2 size={22} strokeWidth={1.75} /></button>
          <span class="sep"></span>
        {/if}
        {#if tool !== "eraser"}
          {#each Object.entries(colours) as [name, c] (name)}
            <button class="swatch" class:on={colourNow === name} style:--c={night ? c.night : c.day} onclick={() => pickColour(name)}
              title={c.label} aria-label={`${c.label} ${tool === "highlighter" ? "highlighter" : "ink"}`} aria-pressed={colourNow === name}></button>
          {/each}
        {/if}
        {#if tool === "pen"}
          <span class="sep"></span>
          {#each WIDTHS as w}
            <button class="vbtn" class:on={settings.width === w} onclick={() => (settings.width = w)} title={`Pen width ${w}`} aria-label={`Pen width ${w}`} aria-pressed={settings.width === w}>
              <span class="nib" style:width={`${4 + w * 3.5}px`} style:height={`${4 + w * 3.5}px`}></span></button>
          {/each}
        {:else if tool === "stamp" || tool === "text"}
          <span class="sep"></span>
          <button class="vbtn" onclick={() => (settings.stampSize = clampSize(settings.stampSize / 1.2))} title="New ones smaller" aria-label="New stamps smaller"><Minus size={20} strokeWidth={1.75} /></button>
          <span class="lbl figure">{Math.round(settings.stampSize * 100)}%</span>
          <button class="vbtn" onclick={() => (settings.stampSize = clampSize(settings.stampSize * 1.2))} title="New ones larger" aria-label="New stamps larger"><Plus size={20} strokeWidth={1.75} /></button>
        {:else if tool === "eraser"}
          <span class="lbl">Rub over a marking to remove it. Undo brings it back.</span>
        {/if}
        {#if tool === "stamp"}
          <span class="sep"></span>
          {#each settings.recent.slice(0, 8) as id (id)}
            {@const def = stampDef(id)}
            <button class="vbtn recent" class:on={settings.stamp === id} onclick={() => pickStamp(id)} title={def?.label ?? spanDef(id)?.label} aria-label={def?.label ?? spanDef(id)?.label} data-recent={id}>
              {#if def}
                {@const side = Math.max(def.box[2], def.box[3], 0.9) + 0.24}
                <svg viewBox={`${def.box[0] + def.box[2] / 2 - side / 2} ${def.box[1] + def.box[3] / 2 - side / 2} ${side} ${side}`}><StampArt {def} /></svg>
              {:else}<span class="word">{spanDef(id)?.label.split(" ")[0]}</span>{/if}
            </button>
          {/each}
        {/if}
      </div>
      <div class="tools">
        <button class="vbtn solid" onclick={stopAnnotating}>Done</button>
        <span class="sep"></span>
        <button class="vbtn" class:on={tool === "select"} onclick={() => { tool = "select"; panel = null; }} title="Pick a marking to move, resize or remove" aria-label="Select and move" aria-pressed={tool === "select"}><Hand size={22} strokeWidth={1.75} /></button>
        <button class="vbtn" class:on={tool === "pen"} onclick={() => { tool = "pen"; selected = null; panel = null; }} title="Pen" aria-label="Pen" aria-pressed={tool === "pen"}><PenLine size={22} strokeWidth={1.75} /></button>
        <button class="vbtn" class:on={tool === "highlighter"} onclick={() => { tool = "highlighter"; selected = null; panel = null; }} title="Highlighter" aria-label="Highlighter" aria-pressed={tool === "highlighter"}><Highlighter size={22} strokeWidth={1.75} /></button>
        <button class="vbtn" class:on={tool === "eraser"} onclick={() => { tool = "eraser"; selected = null; panel = null; }} title="Eraser" aria-label="Eraser" aria-pressed={tool === "eraser"}><Eraser size={22} strokeWidth={1.75} /></button>
        <button class="vbtn" class:on={tool === "text"} onclick={() => { tool = "text"; selected = null; panel = null; }} title="Text: tap where it goes" aria-label="Text" aria-pressed={tool === "text"}><Type size={22} strokeWidth={1.75} /></button>
        <button class="vbtn" class:on={tool === "stamp"} onclick={() => { tool = "stamp"; panel = panel === "stamps" ? null : "stamps"; }} title="Stamps" aria-label="Stamps" aria-pressed={tool === "stamp"}><StampIcon size={22} strokeWidth={1.75} /></button>
        <span class="sep"></span>
        <button class="vbtn" onclick={undo} disabled={!canUndo} title="Undo (Ctrl+Z)" aria-label="Undo"><Undo2 size={22} strokeWidth={1.75} /></button>
        <button class="vbtn" onclick={redo} disabled={!canRedo} title="Redo (Ctrl+Y)" aria-label="Redo"><Redo2 size={22} strokeWidth={1.75} /></button>
        <button class="vbtn" class:on={panel === "history"} onclick={() => (panel = panel === "history" ? null : "history")} title="History: everything done, and back to any of it" aria-label="History"><History size={22} strokeWidth={1.75} /></button>
        <button class="vbtn" class:on={panel === "layers"} onclick={() => (panel = panel === "layers" ? null : "layers")} title="Layers, and clear the page" aria-label="Layers"><Layers size={22} strokeWidth={1.75} /></button>
        <span class="grow"></span>
        {#if waiting}<span class="lbl figure" title="Changes not yet on the server">{waiting} to send</span>{/if}
        <button class="vbtn mouse" onclick={() => zoomBy(1 / 1.5)} disabled={zoom.z === 1} title="Further away" aria-label="Zoom out"><ZoomOut size={22} strokeWidth={1.75} /></button>
        <button class="vbtn figure" onclick={whole} disabled={zoom.z === 1} title="The whole page" aria-label="The whole page">{Math.round(zoom.z * 100)}%</button>
        <button class="vbtn mouse" onclick={() => zoomBy(1.5)} title="Closer. Two fingers do it too." aria-label="Zoom in"><ZoomIn size={22} strokeWidth={1.75} /></button>
        <span class="sep"></span>
        <button class="vbtn" onclick={() => step(-1)} title="Previous page" aria-label="Previous page"><ChevronLeft size={24} strokeWidth={1.75} /></button>
        <button class="vbtn" onclick={() => step(1)} title="Next page" aria-label="Next page"><ChevronRight size={24} strokeWidth={1.75} /></button>
      </div>
    </div>
  {/if}
</div>

<style>
  .viewer { position: fixed; inset: 0; z-index: 40; background: var(--backdrop); display: flex; flex-direction: column;
    user-select: none; -webkit-user-select: none; }
  .stage { position: relative; flex: 1; min-height: 0; overflow: hidden; touch-action: none; }
  .stage.drawing { cursor: crosshair; }
  .screen { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; gap: 8px;
    visibility: hidden; pointer-events: none; }
  .screen.shown { visibility: visible; pointer-events: auto; }
  .zoomer { flex: 1; min-width: 0; align-self: stretch; display: flex; align-items: center; justify-content: center; gap: 8px; transform-origin: 0 0; }
  .scrolls .zoomer { align-self: flex-start; align-items: flex-start; }
  .screen.scrolls { align-items: flex-start; overflow-y: auto; overscroll-behavior: contain; scrollbar-width: none; }
  /* The top half of the next page, over the top of this one. */
  .screen.over { visibility: visible; clip-path: inset(0 0 var(--fold, 50%) 0); z-index: 2; }
  .fold { position: absolute; left: 0; right: 0; top: 50%; height: 0; border-top: 2px dashed var(--accent); z-index: 3; opacity: .7; pointer-events: none; }
  .fold.trying { border-top-width: 3px; opacity: 1; }
  .levels { align-self: stretch; display: flex; }
  .levels button { flex: 1; }
  .gate { position: absolute; inset: 0; margin: 0; display: grid; place-content: center; justify-items: center; gap: var(--s3);
    color: var(--text-muted); font-size: var(--text-page); padding: var(--s5); text-align: center; }

  .between { width: min(92%, 720px); padding: var(--s6) var(--s5); background: var(--chrome); border: 1px solid var(--line);
    border-radius: var(--r-modal); text-align: center; }
  .between h2 { margin: var(--s2) 0 var(--s3); font-size: clamp(26px, 5vw, 44px); font-weight: 700; color: var(--text-strong); line-height: 1.15; }
  .between .say { font-size: clamp(17px, 2.6vw, 24px); color: var(--text); margin: 0 0 var(--s4); white-space: pre-wrap; }
  .between .hint { color: var(--text-dim); margin: 0; }
  .between .eyebrow { margin: 0; font-size: 12px; }

  .bar { position: absolute; top: 0; left: 0; right: 0; z-index: 10; display: flex; align-items: center; gap: 6px;
    padding: calc(6px + var(--hole, 0px)) max(8px, env(safe-area-inset-right)) 6px max(8px, env(safe-area-inset-left)); background: var(--chrome);
    border-bottom: 1px solid var(--line); min-height: 60px; }
  .names { flex: 1; min-width: 0; padding: 0 6px; }
  .title { color: var(--text-strong); font-size: var(--text-page); font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sub { color: var(--text-dim); font-size: var(--text-small); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .doubts { display: inline-flex; align-items: center; gap: 5px; padding: 6px 10px; font-size: var(--text-small); text-decoration: none; flex: none; }

  .vbtn { flex: none; min-width: 48px; height: 48px; padding: 0 10px; border: 1px solid transparent; border-radius: var(--r-tool);
    background: transparent; color: var(--text); display: inline-flex; align-items: center; justify-content: center; gap: 8px;
    font: 600 var(--text-body) var(--font-ui); cursor: pointer; text-decoration: none; }
  .vbtn:hover { background: var(--control-hover); }
  .vbtn.on { background: var(--control-active); color: var(--text-strong); border-color: var(--accent-dim); }
  .vbtn.solid { background: var(--accent); color: var(--accent-ink); padding: 0 18px; }
  .vbtn.text { padding: 0 14px; border-color: var(--line); font-weight: 500; }
  .vbtn.danger { color: var(--critical); }
  .vbtn.small { min-width: 44px; height: 44px; }
  .vbtn:disabled { opacity: .35; cursor: not-allowed; }
  .seg.big { flex: none; }
  .seg.big button { height: 40px; padding: 0 14px; font-size: var(--text-control); }
  .seg.big button:disabled { opacity: .4; cursor: not-allowed; }

  .sheet { position: absolute; top: 68px; right: 8px; z-index: 12; width: min(380px, calc(100% - 16px)); max-height: calc(100% - 84px);
    overflow-y: auto; background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-modal);
    box-shadow: var(--shadow-float); padding: var(--s3); display: flex; flex-direction: column; gap: var(--s3); }
  .sheet.low { top: auto; bottom: 132px; max-height: calc(100% - 148px); }
  .sheethead { display: flex; align-items: center; gap: var(--s2); }
  .sheethead h3 { flex: 1; margin: 0; font-size: var(--text-heading); color: var(--text-strong); }
  .hint { color: var(--text-dim); font-size: var(--text-small); margin: 0; }
  .check { display: flex; align-items: flex-start; gap: 12px; min-height: 44px; color: var(--text); font-size: var(--text-body); cursor: pointer; }
  .check input { width: 22px; height: 22px; margin: 2px 0 0; accent-color: var(--accent); flex: none; }
  .check small { display: block; color: var(--text-dim); font-size: var(--text-small); }
  .check.grow { flex: 1; align-items: center; }
  .goto { display: flex; gap: var(--s2); align-items: flex-end; }
  .goto .stack { flex: 1; min-width: 0; }
  .field.tall { height: 48px; font-size: 18px; }
  .row2 { display: flex; gap: var(--s2); }
  .row2 .vbtn { flex: 1; }
  .jump { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
  .jump button { width: 100%; min-height: 52px; display: flex; align-items: center; gap: 12px; padding: 6px 10px; border: 1px solid transparent;
    border-radius: var(--r-tool); background: transparent; color: var(--text); font: var(--text-body) var(--font-ui); text-align: left; cursor: pointer; }
  .jump button.on { background: var(--control-active); border-color: var(--accent-dim); color: var(--text-strong); }
  .jump .n { width: 24px; color: var(--text-dim); font-variant-numeric: tabular-nums; flex: none; }
  .jump .t { flex: 1; min-width: 0; }
  .jump small { display: block; color: var(--text-dim); font-size: var(--text-small); }
  .jump .p { color: var(--text-dim); font-size: var(--text-small); flex: none; }
  .layer { display: flex; align-items: center; gap: var(--s2); }
  .past { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; overflow-y: auto; max-height: 46vh; }
  .was { width: 100%; min-height: 48px; display: flex; align-items: center; gap: 10px; padding: 4px 10px; border: 1px solid transparent;
    border-radius: var(--r-tool); background: transparent; color: var(--text); font: var(--text-body) var(--font-ui); text-align: left; cursor: pointer; }
  .was:hover { background: var(--control-hover); }
  .was.now { background: var(--control-active); border-color: var(--accent-dim); color: var(--text-strong); }
  .was.grey { color: var(--text-dim); }
  .was.grey .t { text-decoration: line-through; text-decoration-color: var(--line); }
  .was .ic { width: 22px; flex: none; display: grid; place-items: center; }
  .was .t { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .was small { display: block; color: var(--text-dim); font-size: var(--text-small); }
  .was .p { color: var(--text-dim); font-size: var(--text-small); flex: none; font-variant-numeric: tabular-nums; }
  .lost { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
  .lost li { display: flex; align-items: center; gap: var(--s2); border-top: 1px solid var(--line-soft); min-height: 48px; }
  .lost span { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
  .lost small { display: block; color: var(--text-dim); font-size: var(--text-small); }

  .pill { position: absolute; left: 50%; transform: translateX(-50%); bottom: 14px; z-index: 9; margin: 0; max-width: calc(100% - 24px);
    padding: 10px 16px; border-radius: 999px; border: 1px solid var(--caution-line); background: var(--caution-bg); color: var(--caution);
    font: var(--text-control) var(--font-ui); cursor: pointer; text-align: center; }
  .pill.back { border-color: var(--line-popover); background: var(--popover); color: var(--text); min-height: 44px; }
  .pill.quiet { bottom: auto; top: 72px; cursor: default; }
  .annotating .pill.quiet { top: 10px; }

  :global(html.tablet) .mouse { display: none; }  /* two fingers do it */
  /* An upright tablet has room for the tools and the page buttons and no more. */
  @media (max-width: 900px) { .tray .tools .sep, .tray .tools .lbl { display: none; } }
  .tray { flex: none; background: var(--chrome); border-top: 1px solid var(--line); display: flex; flex-direction: column;
    padding-bottom: env(safe-area-inset-bottom); z-index: 11; max-height: 70%; }
  .stamps { padding: var(--s2) var(--s3); border-bottom: 1px solid var(--line-soft); max-height: 44vh; display: flex; min-height: 0; }
  .stamps :global(.picker) { flex: 1; }
  .options, .tools { display: flex; align-items: center; gap: 4px; padding: 6px 8px; overflow-x: auto; scrollbar-width: none; }
  .options { border-bottom: 1px solid var(--line-soft); min-height: 60px; }
  .sep { width: 1px; height: 28px; background: var(--line); flex: none; margin: 0 4px; }
  .grow { flex: 1; }
  .lbl { color: var(--text-dim); font-size: var(--text-small); padding: 0 6px; white-space: nowrap; }
  .swatch { flex: none; width: 48px; height: 48px; border-radius: 50%; border: 0; background: transparent; cursor: pointer; display: grid; place-items: center; }
  .swatch::after { content: ""; width: 30px; height: 30px; border-radius: 50%; background: var(--c); box-shadow: 0 0 0 1px var(--line); }
  .swatch.on::after { box-shadow: 0 0 0 3px var(--chrome), 0 0 0 5px var(--accent); }
  .nib { border-radius: 50%; background: var(--text-strong); display: block; }
  .recent { padding: 4px; }
  .recent svg { width: 36px; height: 36px; overflow: visible; }
  .recent .word { font-size: var(--text-tiny); }

  .typing { position: absolute; z-index: 8; min-width: 160px; max-width: 70%; padding: 2px 6px; margin: -3px 0 0 -7px; border: 1px dashed var(--accent);
    border-radius: 4px; background: rgba(255, 255, 255, .92); font-family: var(--font-ui); font-weight: 600; line-height: 1.25; resize: none;
    outline: none; field-sizing: content; user-select: text; -webkit-user-select: text; }

  @media (max-width: 700px) {
    .wideonly { display: none; }
    .bar { flex-wrap: wrap; }
    .names { flex-basis: calc(100% - 70px); }
    .sheet { top: 124px; }
  }
</style>
