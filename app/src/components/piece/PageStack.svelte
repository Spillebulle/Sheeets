<script lang="ts" module>
  import type { Snippet } from "svelte";
  import type { Drawing } from "../../lib/piece/drawing.svelte";
  import type { Rect as PageRect } from "../../lib/marks";
  import type { Picture } from "../../lib/pages";
  import type { Paper } from "../../lib/viewer";
  import type { Preview } from "../../lib/editor";
  import type { PageMarks, PageTones, SheetEditProps } from "./Page.svelte";
  import type { Span } from "../../lib/piece/stack";

  /** What the mode puts on one leaf, and how large it is. */
  export type PageExtras = {
    /** The desk's page under Play: Edit may be pressed in a moment (`Page.svelte`). */
    soon?: boolean;
    /** The leaf's size on the stand: from its shape (height over width) and
     *  how many leaves share its screen.  The desk shows it at this width too. */
    size: (aspect: number, count: number) => { width: number; height: number };
    paper: Paper;
    edit?: SheetEditProps | null;
    marks?: PageMarks | null;
    tones?: PageTones | null;
    doubts?: PageRect[];
    heard?: PageRect | null;
    ontapbar?: (bars: Span, staff: number, extend?: boolean, page?: number) => void;
    onpresented?: () => void;
    /** Its drawing or picture goes on now: what stands on it is to be known. */
    onputting?: () => void;
    /** A page of the original: its picture, drawn into a canvas, instead of the reading. */
    scan?: { picture: Picture | null; problem?: string };
    /** A set list's card, instead of a page: given the entry it is the card of. */
    card?: Snippet<[number]>;
    /** The drawing this page is of, where it is not the stack's (another piece of a set list);
     *  null for a piece whose drawing is not made yet (`Entries.reach`). */
    drawing?: Drawing | null;
  };

  /** The page of the reading Edit (and later Check) shows on the desk: one
   *  page, always laid out, kept in the document and hidden while Play shows
   *  the stand, so that changing mode draws nothing.  `preview` is what to
   *  show: Edit's own while it edits, else the drawing's page. */
  export type DeskPage = { page: number; drawing: Drawing | null; preview: Preview | null; extras: PageExtras };

  /** Two leaves' extras that say the same, field by field. */
  function sameExtras(a: PageExtras, b: PageExtras): boolean {
    const keys = Object.keys(a) as (keyof PageExtras)[];
    return keys.length === Object.keys(b).length && keys.every((k) => a[k] === b[k]);
  }
  const ids = new WeakMap<object, number>();
  let nextId = 0;
  const idOf = (o: object): number => { let id = ids.get(o); if (id === undefined) ids.set(o, (id = ++nextId)); return id; };
  /** Nothing, the same nothing every time. */
  const NONE: never[] = Object.freeze([]) as never[];
  const noop = () => {};
</script>

<script lang="ts">
  // The ready pages of a piece in one of two arrangements.  Play's stand: one
  // or two pages a screen, the screens either side waiting where a turn will
  // show them, half turns, held closer as a picture.  Edit's and Check's desk:
  // one page of the reading (`desk`), alone, at the width Play shows a page,
  // in a box that scrolls.
  //
  // Every ready page is in one keyed list (by leaf), and the desk's page is
  // in the document beside them, hidden, so changing arrangement changes
  // where each stands and which are seen, and nothing is mounted or drawn
  // again: on the owner's tablet a mode change that drew its page took 536 ms
  // (2026-12-05).  Only the pages a turn can reach and the desk's are in the
  // document (`stack.readyPages`); the drawing is asked for those and no others.
  //
  // The stand's pages are flat pictures and the desk's is laid out (the
  // owner's tablet, 0.6.3-beta.3: a turn of laid-out pages 49 ms median, of
  // pictures 27, 0.6.2's 24).  The measuring switch "Pages laid out, not
  // pictures" lays the stand's out too, to compare.
  import { untrack } from "svelte";
  import { ANIMATION_MS } from "../../lib/prefs";
  import { off } from "../../lib/measure.svelte";
  import { density } from "../../lib/density.svelte";
  import { pictureCoarse, pictureSize } from "../../lib/pages";
  import { aheadPages, aspectOf, readyPages, spots, type Arrangement, type Ready, type Spot } from "../../lib/piece/stack";
  import { nameOf, Nearby, SETTLED, type Near } from "../../lib/piece/nearby";
  import { stock } from "../../lib/piece/drawing.svelte";
  import { flatPicture, glancesOf, loadPictures, pictureReady, renewPictures, wholePicture } from "../../lib/piece/flatpic";
  import { dropPicture, emptyCanvas, forgetPictures, keepBitmap, keepOnly, keptPicture, putPicture, watchChip } from "../../lib/piece/pictures";
  import { sincePress } from "../../lib/quiet";
  import { pinches, swipeTurns } from "../../lib/touch";
  import { wheelZooms } from "../../lib/pc";
  import type { Leaf, Zoom } from "../../lib/viewer";
  import ScanLeaf from "./ScanLeaf.svelte";
  import Page from "./Page.svelte";
  import MarkCanvas from "../viewer/MarkCanvas.svelte";
  import { forgetMarks } from "../../lib/markpics";

  let { drawing, arrangement, leaves, list, screen, half, fold, zoom, deskZoom = $bindable(1), checkZoom = $bindable(1), checkWidth = $bindable(0),
    perPage, drawingAt = null, onturn, desk: deskPage = null, inset = null, check = false }: {
    /** The drawing of the entry shown; none for a piece not read yet (its pages are the original's). */
    drawing: Drawing | null; arrangement: Arrangement; leaves: Leaf[]; list: number[][]; screen: number; half: boolean;
    /** How far down the stage a half turn cuts, in px; null while no page is half turned. */
    fold: number | null;
    /** The stand's page held closer (a transform; it is never laid out again for it). */
    zoom: Zoom;
    /** How many times larger the desk's page is; set once when a pinch is let go. */
    deskZoom?: number;
    /** How many times larger Check shows its page than fitted to its room; set
     *  once when a pinch or the wheel is let go, as the desk's. */
    checkZoom?: number;
    /** How wide Check's page is shown fitted to its room, in px: the original
     *  is fitted to the same width (the owner, 2026-12-08). */
    checkWidth?: number;
    perPage: (leaf: number) => PageExtras;
    /** The drawing any leaf is a page of, however far: none for a card, the original or a piece with no drawing yet. */
    drawingAt?: ((leaf: number) => Drawing | null) | null;
    /** A finger swept sideways over the desk's page where it cannot move sideways. */
    onturn?: (by: 1 | -1) => void;
    /** The desk's page, in the document in both arrangements (see above). */
    desk?: DeskPage | null;
    /** How far in from each side of the stage the box is: the desk's (Edit's
     *  bar and tools), and in Check the room between the original and the
     *  sidebar, in both arrangements. */
    inset?: { top: number; bottom: number; left?: number; right?: number } | null;
    /** Check: the stand's pages, one a screen, in the room it leaves the
     *  music, scrolled by a finger, with Play's markings not shown. */
    check?: boolean;
  } = $props();

  let box: HTMLDivElement | undefined = $state();
  let stageW = $state(0), stageH = $state(0), stageOuter = $state(0);
  const pages: Record<number, ReturnType<typeof Page> | null | undefined> = {};
  let deskSheet: ReturnType<typeof Page> | undefined = $state();
  const desk = $derived(arrangement === "desk");

  const shown = $derived(list[screen] ?? []);
  const ready = $derived(readyPages(list, leaves, screen, half, off["no-neighbours"]));
  // Held closer, the page in sight is drawn as the drawing itself, not as its
  // picture, so the music stays sharp at any size (the owner, 2026-12-07: "if I
  // zoom in it gets pixelated, it shouldn't do that, it should work like an
  // SVG").  Only once the zoom has rested: while fingers or the wheel move it
  // stays the picture, scaled, which costs nothing.  Back at the whole page,
  // the picture again, which is kept, so turning stays as quick as before.
  let sharp = $state(1);
  $effect(() => {
    const z = zoom.z;
    // (Check is handed the whole page; settled in Play alone, or the way back
    // drew the page as its picture and, 200 ms on, sharp again: 8 drawn)
    if (desk || check) return;
    if (z <= 1) { sharp = 1; return; }
    const t = setTimeout(() => (sharp = z), 200);
    return () => clearTimeout(t);
  });
  /** The zoom has rested: what is held closer is drawn at that size, with
   *  nothing kept as a layer at the old one (`will-change` would). */
  const rested = $derived(sharp > 1 && (desk || check || sharp === zoom.z));
  // A page larger than a picture may be (fit to the width of a large or
  // high-density screen: `pictureCoarse`) is laid out, or it is shown
  // stretched.  Never on the tablet at the whole page (1200 x 1920 pixels).
  const coarse = (at: Spot) => pictureCoarse(at.width, at.height, density.now);
  // Which of the stand's pages are drawn sharp is settled in Play alone.  In
  // Edit and Check they keep what they had: a mode change taken while held
  // closer otherwise drew the page as its picture and back again (4 pages
  // drawn each way, mode-switch at 150 %), and the gate is that a mode change
  // draws nothing.
  let sharpLeaves = $state.raw<ReadonlySet<number>>(new Set());
  $effect(() => {
    if (desk || check) return;
    const now = new Set(sharp > 1 ? placed.filter((p) => p.visible).map((p) => p.leaf) : []);
    const was = untrack(() => sharpLeaves);
    if (now.size !== was.size || [...now].some((l) => !was.has(l))) sharpLeaves = now;
  });
  // A turn must not hand the pages that stay anything new: on the tablet a
  // turn is 24 ms (2026-12-05), and a new object or array in a page's props
  // works out its overlays again.  So a leaf's extras that say the same as
  // last time are last time's object, and each prop is passed through a
  // `{@const}` of its own below, which stops at an equal value.
  let lastExtras = new Map<number, PageExtras>();
  const extras = $derived.by(() => {
    const out = new Map<number, PageExtras>();
    for (const r of ready) {
      const got = perPage(r.leaf), was = lastExtras.get(r.leaf);
      out.set(r.leaf, was && sameExtras(was, got) ? was : got);
    }
    return out;
  });
  $effect.pre(() => { lastExtras = extras; });
  /** A leaf's own drawing, or else the stack's. */
  const theirs = (ex: PageExtras | undefined): Drawing | null => (ex?.drawing !== undefined ? ex.drawing : drawing);
  const drawingOf = (leaf: number): Drawing | null => theirs(extras.get(leaf));
  const previewOf = (leaf: number) => {
    const r = ready.find((one) => one.leaf === leaf);
    return r?.kind === "page" && !extras.get(leaf)?.scan ? drawingOf(leaf)?.now(r.page) ?? null : null;
  };

  // Pages flicked by: a turn that comes this soon after the last.  The page
  // turned to is then only its picture, put up in a millisecond; its own page
  // (its markings, what is tapped on it, the drawing it is built from) is made
  // once the flicking stops.  Built for each page on the way, they took longer
  // than the turns did, and the next page was there without its music (the
  // owner, 2026-12-22: "I can still page turn faster than it loads").
  const FLICK = 320;
  let quick = $state(false), turnedAt = NaN, gap = Infinity, slow: ReturnType<typeof setTimeout> | undefined;
  $effect.pre(() => {
    void screen;
    untrack(() => {
      const now = performance.now();
      if (now - turnedAt < FLICK) { quick = true; gap = now - turnedAt; }
      turnedAt = Number.isNaN(turnedAt) ? -Infinity : now;      // (the screen opened on is not a turn)
      clearTimeout(slow);
      // (a page with no picture is built later, once the next turn would have come: built between two turns 280 ms
      // apart it was drawn as it was left, and the next had to wait for it)
      const built = () => { const r = ready.find((one) => one.screen === screen), at = placed.find((p) => p.leaf === r?.leaf), left = gap * 1.4 - (performance.now() - turnedAt);
        if (left > 0 && r && at && known(r) && !glanceAt(r, at)) slow = setTimeout(built, left); else quick = false; };
      if (quick) slow = setTimeout(built, SETTLED);
    });
  });
  $effect(() => () => clearTimeout(slow));
  /** Counts the pictures that came, for the pages shown by theirs. */
  let pictured = $state(0);
  /** What there is to show of a page before it is built: its picture.  (Never one of fewer pixels, stretched:
   *  the owner, 2026-12-24, "The half resolution stuff looks horrible".) */
  function glanceAt(r: Ready, at: Spot): ImageBitmap | null {
    void pictured;
    const d = r.kind === "page" && !extras.get(r.leaf)?.scan ? drawingOf(r.leaf) : null, id = d?.pictureId?.(r.page!) ?? null;
    if (!id) return null;
    const { width, height } = pictureSize(at.width, shapes.get(r.leaf) ?? lastAspect, density.now);
    return keptPicture(nameOf(id, ""), width, height);
  }

  /** The device has its drawing: its picture comes without the page being built. */
  const known = (r: Ready): boolean => r.kind === "page" && !extras.get(r.leaf)?.scan && !!drawingOf(r.leaf)?.pictureId?.(r.page!);

  // A page not drawn yet takes the shape of a ready page that is.
  let lastAspect = 1.414;
  const shapes = new Map<number, number>();
  const sizes = $derived.by(() => {
    const out = new Map<number, { width: number; height: number }>();
    const own = new Map<number, number | null>();
    for (const r of ready) {
      const found = r.kind === "page" && !extras.get(r.leaf)?.scan ? previewOf(r.leaf) : null;
      own.set(r.leaf, found ? aspectOf(found.svg) : null);
    }
    // (while pages are flicked by none of them is read: the shape of the last that was)
    const anyAspect = [...own.values()].find((a) => a !== null) ?? lastAspect;
    lastAspect = anyAspect;
    for (const r of ready) {
      const ex = extras.get(r.leaf);
      if (!ex) continue;
      let aspect = 1.414;
      if (ex.scan) aspect = ex.scan.picture?.aspect ?? 1.414;
      else if (r.kind === "page") {
        aspect = own.get(r.leaf) ?? anyAspect;
      }
      shapes.set(r.leaf, aspect);
      const s = ex.size(aspect, list[r.screen]?.length ?? 1);
      out.set(r.leaf, s);
    }
    return out;
  });
  // On the desk no page of the stand is seen: the desk's page is.  The
  // stand's stay where and as large as they were, hidden: sized again at the
  // change, their pictures were painted again in its frame (Task 12).
  // The stand's own box: the stage as last measured off the desk.  On the desk
  // the stage is inset for Edit's bars, so its measured height changes a step
  // after the press (the size watcher), and the stand's pages, unseen there,
  // were placed again from it: a second style, layout and prepaint in the
  // change's frame on the tablet, both ways (traced 2026-12-07).  A size read
  // while on the desk is the desk's and is not the stand's.
  let standW = $state(untrack(() => stageW)), standH = $state(untrack(() => stageH));
  let roomHeld = $state(false);
  /** The stand's room is about to change and its pages are not to follow yet. */
  export function holdRoom(on: boolean) { roomHeld = on; }
  $effect.pre(() => {
    const w = stageW, h = stageH;
    if (roomHeld || untrack(() => desk)) return;
    if (w !== standW) standW = w;
    if (h !== standH) standH = h;
  });
  const placed = $derived(spots("stand", ready, desk ? [] : shown, sizes, { width: standW, height: standH }, half ? fold : null));

  // The desk's page: the last drawing of its page while the drawing has
  // none (a reload lets the old one go before the new one is here), so it is
  // not taken out and built again with its undo layers lost (carried from Task 8).
  let deskHeld: Preview | null = null;
  const deskPreview = $derived.by(() => {
    const p = deskPage ? deskPage.preview ?? deskPage.drawing?.now(deskPage.page) ?? null : null;
    if (p) return p;
    return deskPage && deskHeld?.page === deskPage.page ? deskHeld : null;
  });
  $effect.pre(() => { deskHeld = deskPreview; });
  const deskAspect = $derived(deskPreview ? aspectOf(deskPreview.svg) ?? 1.414 : 1.414);
  const deskSpot = $derived.by((): Spot | null => {
    if (!deskPage) return null;
    const s = deskPage.extras.size(deskAspect, 1);
    const width = Math.floor(s.width * deskZoom), height = Math.round(s.height * deskZoom);
    return { leaf: -1, left: desk ? Math.max(0, Math.round((stageW - width) / 2)) : 0, top: 0, width, height, visible: desk, clip: null };
  });
  const seen = $derived(desk ? deskSpot : placed.find((p) => p.visible && p.clip === null) ?? null);
  /** How far down what is seen goes: the box scrolls to it. */
  const room = $derived(desk ? deskSpot?.height ?? 0 : Math.max(0, ...placed.filter((p) => p.visible).map((p) => p.top + p.height)));
  /** A page taller than the stage on the stand (fit to width): read by scrolling. */
  const tall = $derived(!desk && room > standH + 1);
  // Check's room can be narrower than the screen the stand's pages were sized
  // for (the wide layout, the original and the sidebar either side: review
  // M12).  The pages are not drawn again for it: the room is scaled down to
  // fit them, worked out once as Check is entered (and again only if its room
  // changes size), from the room Check leaves, not the stage's width, which
  // the browser reports a frame later.
  let checkFit = $state(1);
  $effect.pre(() => {
    const on = check && !desk, l = inset?.left ?? 0, r = inset?.right ?? 0;
    untrack(() => {
      let fit = 1;
      if (on) {
        const vis = placed.filter((p) => p.visible && p.clip === null);
        const across = vis.length ? Math.max(...vis.map((p) => p.left + p.width)) - Math.min(...vis.map((p) => p.left)) : 0;
        const width = (box?.parentElement?.clientWidth ?? stageW) - l - r;
        if (across > 0 && width > 0 && across > width + 1) fit = Math.max(0.3, width / across);
      }
      if (fit !== checkFit) checkFit = fit;
    });
  });
  // Check's page held closer: the room scaled by `checkZoom` on top of its fit,
  // and made as large as what is in it, so that the box scrolls to every part
  // of it (a finger, the wheel, the bars).  At 1 nothing is set: entering Check
  // at the whole page restyles and lays out nothing new.
  const checkScale = $derived(check && !desk ? checkFit * Math.max(1, checkZoom) : 1);
  const checkHeld = $derived(check && !desk && checkZoom > 1);
  $effect.pre(() => {
    const seenNow = check && !desk ? placed.find((p) => p.visible && p.clip === null) : null;
    const w = seenNow ? Math.round(seenNow.width * checkFit) : 0;
    if (w !== untrack(() => checkWidth)) checkWidth = w;
  });
  // Held closer, the page in sight is laid out, not its picture, so the music
  // stays sharp (the owner, 2026-12-07: "it should work like an SVG"); only
  // once the zoom has rested, and only in Check, whose pages are its own: the
  // set is kept when Check is left, so leaving it draws nothing, and is let go
  // when Check's zoom is back at the whole page.
  let checkSharp = $state.raw<ReadonlySet<number>>(new Set());
  $effect(() => {
    if (!check || desk) return;
    const z = checkZoom, leaf = seen?.leaf;
    if (z <= 1) { if (untrack(() => checkSharp).size) checkSharp = new Set(); return; }
    if (leaf === undefined) return;
    const t = setTimeout(() => {
      const was = untrack(() => checkSharp);
      if (!was.has(leaf)) checkSharp = new Set([...was].filter((l) => ready.some((r) => r.leaf === l)).concat(leaf));
    }, 200);
    return () => clearTimeout(t);
  });
  const sharpAt = (leaf: number) => sharpLeaves.has(leaf) || checkSharp.has(leaf);
  /** The desk's page is no wider than its box: a sideways sweep turns it. */
  const fits = $derived(desk && !!seen && seen.width <= stageW + 1);
  /** The same, said on the desk's page in both arrangements (its touch-action: see the style).
   *  Held against the stage's outer width: on the tablet the desk's stage has a 6 px scrollbar
   *  (cw 794 of 800), so against its inner width the 800-wide page stopped fitting on every
   *  entry to Edit and fitted again on the way back. touch-action is inherited inside Chrome
   *  (the effective value), so each flip restyled the page's 4,150 elements: 32 ms of a 115 ms
   *  mode change, traced on the tablet 2026-12-07. A 6 px overhang should not take the
   *  sideways sweep from the page turn either. */
  const deskFits = $derived(!!deskSpot && deskSpot.width <= Math.max(stageW, stageOuter) + 1);

  // The drawing asks for the pages a turn can reach and no others, the one
  // shown first; asked again only when which pages those are changes.
  // (which drawing and whether a page of the original are part of it: a set
  // list moving on to the next piece asks another drawing for the same pages)
  const readyKey = $derived(ready.map((r) => {
    const ex = extras.get(r.leaf);
    const d = theirs(ex);
    return r.kind === "page" ? `${r.entry}/${r.page}/${d ? idOf(d) : 0}/${ex?.scan ? "scan" : ""}` : "card";
  }).join() + (deskPage?.drawing ? `|desk ${deskPage.page}/${idOf(deskPage.drawing)}/${desk}` : ""));
  /** The drawings last asked for pages: one asked for none now lets its pages go. */
  let asking = new Set<Drawing>();
  $effect(() => {
    void readyKey;
    const flicked = quick;
    untrack(() => {
      const asked = new Map<Drawing, number[]>();
      for (const r of ready) {
        const ex = extras.get(r.leaf);
        if (r.kind !== "page" || !ex || ex.scan) continue;
        // (flicked by: only a page there is no picture of)
        const at = flicked ? placed.find((p) => p.leaf === r.leaf) : undefined;
        if (at && (glanceAt(r, at) || known(r))) continue;
        const d = theirs(ex);
        if (d) asked.set(d, [...(asked.get(d) ?? []), r.page]);
      }
      // The desk's page too: first on the desk, after the stand's on the stand,
      // so that Edit opens on a page drawn before it is asked for.
      const dd = deskPage?.drawing;
      if (dd) {
        const theirs = (asked.get(dd) ?? []).filter((p) => p !== deskPage!.page);
        asked.set(dd, desk ? [deskPage!.page, ...theirs] : [...theirs, deskPage!.page]);
      }
      for (const d of new Set([...asked.keys(), ...asking])) d.editing?.(desk);
      if (flicked && !asked.size) return;
      for (const d of asking) if (!asked.has(d)) d.keepReady([]);
      for (const [d, wanted] of asked) d.keepReady(wanted);
      asking = new Set(asked.keys());
    });
  });

  // The pages past those: got ready the way the pages are being turned, once
  // the turn's own frame is shown (`nearby.ts`).  Looked at again when a turn,
  // the screen, the drawings or what is on the device change.
  const nearby = new Nearby({
    has: (name, w, h) => !!keptPicture(name, w, h), make: flatPicture, whole: wholePicture, drop: dropPicture, ready: pictureReady,
    hold: (name, w, h, bitmap) => { keepBitmap(name, w, h, bitmap); pictured += 1; }, glances: glancesOf, load: loadPictures, still: sincePress, now: () => performance.now(),
    rest: (names) => { keepOnly(names); return renewPictures(); }, wait: (ms) => new Promise((done) => setTimeout(done, ms)),
  });
  let lookSoon: ReturnType<typeof setTimeout> | undefined;
  // What the graphics chip held is lost: every picture is had again and every page built anew, or they stay white.
  let chip = $state(0);
  $effect(() => watchChip(() => { forgetPictures(); forgetMarks(); chip += 1; pictured += 1; }));
  $effect(() => () => { clearTimeout(lookSoon); nearby.stop(); });
  let way: 1 | -1 = 1, lastScreen = -1;
  const farDrawings = $derived(drawingAt ? [...new Set(leaves.map((l, i) => (l.kind === "page" ? drawingAt(i) : null)))].map((d) => (d ? `${idOf(d)}/${d.state}/${d.printed}` : "")).join() : "");
  const seenWide = $derived(placed.find((p) => p.visible)?.width ?? 0);
  $effect(() => {
    void readyKey; void farDrawings; void seenWide; void stock.n; void chip;
    const shown = screen;
    void density.now;
    if (!drawingAt || desk || !standW || off["no-neighbours"] || off["laid-out"]) return;
    if (lastScreen >= 0 && shown !== lastScreen) way = shown > lastScreen ? 1 : -1;
    lastScreen = shown;
    // (one look is on its way: it sees what is there when it comes.  Put off by each change instead, it did not
    // come for 0.85 s while a set list's pieces came in and pages were turned)
    lookSoon ??= setTimeout(() => untrack(() => {
      lookSoon = undefined;
      if (desk || !drawingAt) return;
      const s = screen, d = density.now;
      const size = extras.values().next().value?.size;
      if (!size) return;
      // (those a turn reaches first, so that no page further on is drawn before them)
      const plan = aheadPages(list, leaves, s, way), on = new Map<number, number>();
      for (const one of list) for (const leaf of one) if (!on.has(leaf)) on.set(leaf, one.length);
      const near = (leaf: number): Near[] => {
        const l = leaves[leaf], drawing = drawingAt(leaf);
        return l?.kind === "page" && drawing ? [{ drawing, page: l.page, width: (aspect) => { const { width, height } = size(aspect, on.get(leaf) ?? 1); return pictureCoarse(width, height, d) ? 0 : width; } }] : [];
      };
      // (the screen shown, the next the way they are turned, the one behind)
      const first = [0, way, -way].flatMap((by) => ready.filter((r) => r.screen === s + by)).flatMap((r) => near(r.leaf).map((of) => ({ of, picture: true, by: (r.screen - s) * way })));
      const by = (leaf: number) => (list.findIndex((one) => one.includes(leaf)) - s) * way;
      void nearby.look({ shown: first.length, quick, gap, near: [...first, ...plan.near.flatMap(({ leaf, picture }) => near(leaf).map((of) => ({ of, picture, by: by(leaf) })))], far: plan.far.flatMap(near), density: d });
    }), quick ? 0 : 30);
  });
  /** What the device calls the drawing a page is built from: its picture is found by it. */
  const knownAt = (r: Ready, _: Preview): string | null => (r.kind === "page" ? untrack(() => drawingOf(r.leaf)?.pictureId?.(r.page!) ?? null) : null);
  const glanced = (canvas: HTMLCanvasElement, bitmap: ImageBitmap) => {
    let on: ImageBitmap | null = null;
    const put = (now: ImageBitmap) => { if (now === on) return; on = now; void putPicture(canvas, now, () => on === now).then(() => canvas.parentElement?.removeAttribute("data-bare"), () => {}); };
    put(bitmap);
    return { update: put, destroy() { on = null; emptyCanvas(canvas); } };
  };

  // A turn's frame only changes which page is seen.  The page a turn brings
  // into reach is built, and the page it leaves behind taken out, after the
  // frame that shows the turn and the one after it: putting a page's drawing
  // into the document or taking one out restyled every glyph of the pages
  // that stay, and that was most of a turn (Task 9, turn-latency x6
  // upright: frame median 226 ms against 14 for 0.6.2).  A page that stays
  // ready stays built.
  type Row = { r: Ready; at: Spot | undefined; ex: PageExtras | undefined; preview?: Preview | null; leaving?: boolean };
  let built = $state.raw(new Set<number>());
  let leaving = $state.raw<Row[]>([]);
  let held: Row[] = [];                       // what the last render held, to keep what leaves it
  $effect.pre(() => {
    const now = new Set(ready.map((r) => r.leaf));
    untrack(() => {
      const left = held.filter((g) => !now.has(g.r.leaf) && g.at && g.ex)
        .map((g) => ({ ...g, at: { ...g.at!, visible: false, clip: null }, leaving: true }));
      leaving = [...leaving.filter((g) => !now.has(g.r.leaf) && !left.some((l) => l.r.leaf === g.r.leaf)), ...left].slice(-6);
    });
  });
  // On the desk the stand's pages keep the drawing they had: a press redraws
  // the desk's page, not a hidden picture of it as well.  Back on the stand
  // each takes the drawing's page as it is then.
  let frozen = new Map<number, Preview | null>();
  const nowOf = (r: Ready): Preview | null => {
    if (r.kind !== "page") return null;
    const p = drawingOf(r.leaf)?.now(r.page) ?? null;
    if (!desk) return p;
    // A stand page first drawn while the desk shows (a piece opened straight
    // into Edit: nothing was held when the desk came) keeps its first drawing
    // too.  It was drawn again as a picture at every write: an image of the
    // page decoded and painted, ~160 ms of this thread at x6 (Task 21).
    if (!frozen.has(r.leaf) && p) frozen.set(r.leaf, p);
    return frozen.has(r.leaf) ? frozen.get(r.leaf)! : p;
  };
  $effect.pre(() => {
    const on = desk;
    untrack(() => { frozen = on ? new Map(held.map((g) => [g.r.leaf, g.preview ?? null])) : new Map(); });
  });
  // A row that says what it said last time is last time's object.  A new
  // one, though every part of it was the same, set the list's item anew and
  // Svelte marked all under it, the page's every marking with it (a
  // `{@const}` stops at an equal value only when it is worked out, not when
  // it is marked): about 1,000 marks a turn on the stress part
  // (`tools/marks.mjs`, 2026-12-08).
  let lastRows = new Map<string, Row>();
  const rowKey = (g: Row) => `${g.r.leaf}${g.leaving ? "/left" : ""}`;
  const sameSpot = (a: Spot | undefined, b: Spot | undefined) => a === b || (!!a && !!b && a.leaf === b.leaf && a.left === b.left
    && a.top === b.top && a.width === b.width && a.height === b.height && a.visible === b.visible && a.clip === b.clip);
  const rows = $derived<Row[]>([...ready.map((r) => ({ r, at: placed.find((p) => p.leaf === r.leaf), ex: extras.get(r.leaf),
    preview: nowOf(r) })), ...leaving]
    // In the document by leaf, whatever order they are wanted in: the keyed
    // list moved a page's element out and back in when the order changed,
    // and every turn changed it (shown first): a whole page restyled.
    .sort((x, y) => x.r.leaf - y.r.leaf)
    .map((g) => {
      const was = lastRows.get(rowKey(g));
      return was && was.r === g.r && was.ex === g.ex && was.preview === g.preview && sameSpot(was.at, g.at) ? was : g;
    }));
  $effect.pre(() => { lastRows = new Map(rows.map((g) => [rowKey(g), g])); });
  $effect.pre(() => { held = rows.filter((g) => !g.leaving); });
  $effect(() => {
    void readyKey;
    const flicked = quick, leaves = untrack(() => ready.map((r) => r.leaf));
    untrack(() => { built = new Set(leaves.filter((l) => built.has(l))); });
    if (flicked) { const t = setTimeout(() => { leaving = []; }, 0); return () => clearTimeout(t); }
    // Two frames: the one that shows the turn, and the one after it handed
    // over for drawing, before the page after next is built.
    let later: ReturnType<typeof setTimeout> | undefined, second = 0;
    const frame = requestAnimationFrame(() => { second = requestAnimationFrame(() => { later = setTimeout(() => { built = new Set(leaves); leaving = []; }, 0); }); });
    return () => { cancelAnimationFrame(frame); cancelAnimationFrame(second); clearTimeout(later); };
  });

  // ------------------------------------------------------------- turning

  // A turn that is shown moving.  The page turned to is already in place, and
  // what is on the stand changes at once: the animation only moves pages that
  // exist, on the compositor, and a second turn does not wait for it.
  const calm = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  let running: { stop(): void; turned?: boolean } | null = null;
  const shift = (x: number) => `translateX(${x}px)`;
  const screenEls = (s: number): HTMLElement[] => box ? [...box.querySelectorAll<HTMLElement>(`.spot[data-screen="${s}"]`)] : [];
  function unstyle(els: HTMLElement[]) {
    for (const el of els) { el.style.visibility = ""; el.style.translate = ""; el.style.transform = ""; el.style.zIndex = ""; }
  }

  // The two turns there may be, made ahead: the page shown and the one that
  // would take its place each have their move as an animation that stands
  // paused at its beginning.  A turn then only starts it, which the
  // compositor does alone: no style, layout or paint, and no layers worked
  // out again, which was the most of a turn's frame (23 ms on the owner's
  // tablet, 9 of them that, and drawn 87 ms after the finger lifted,
  // 2026-12-22).  What the turn changes on the stand comes after that frame
  // (`Stand.step`), under the animation, which holds the pages where they are
  // until it is let go.
  type Way = { to: number; kind: "slide" | "fade" | "none"; moves: Animation[]; raised: HTMLElement[] };
  let ahead: { from: number; ways: Map<1 | -1, Way> } | null = null;
  const STEP_MS = 1000;                     // (a turn with no motion: shown from its first instant, held until let go)

  const undrawn = (els: HTMLElement[]) => els.some((el) => !el.isConnected || el.querySelector('.paper.waiting:not([data-music]), [data-drawn="0"], [data-whole="0"], [data-unmarked]') || !el.firstElementChild);
  /** Make the turns from the screen shown ready.  Asked when nothing is
   *  pressed.  False where a page either side is not drawn yet: ask again. */
  export function prepareTurns(kind: "slide" | "fade" | "none"): boolean {
    forgetTurns();
    if (desk || tall || half || fold !== null || zoom.z > 1 || !stageW || off["no-animation"]) return true;
    if (running) return false;
    const wide = stageW + 16, a = screenEls(screen), ways = new Map<1 | -1, Way>(), how = calm ? "none" : kind;
    if (!a.length || typeof a[0].animate !== "function") return true;
    let whole = true, fading: Animation[] | null = null;
    for (const way of [1, -1] as const) {
      const b = screenEls(screen + way), moves: Animation[] = [];
      // (a page not drawn yet is turned to the ordinary way, which says which page it is)
      if (undrawn(b)) whole = false;
      if (!b.length || undrawn(b)) continue;
      const from = `${way * wide}px 0px`, here = "0px 0px";
      const put = (el: HTMLElement, frames: Keyframe[], easing = "linear") => {
        const m = el.animate(frames, { duration: how === "none" ? STEP_MS : ANIMATION_MS[how], easing, fill: "both" });
        m.pause();
        moves.push(m);
      };
      const at = (one: Keyframe, two: Keyframe) => [{ ...one, offset: 0 }, { ...two, offset: 0.0001 }, { ...two, offset: 1 }];
      const ease = "cubic-bezier(.2, .7, .2, 1)";
      if (how === "fade") {
        // The page shown fades out over the other, which stays beside the
        // stand until then: lying over the page shown, not seen, it took its taps.
        fading ??= a.map((el) => { el.style.zIndex = "1"; const m = el.animate([{ opacity: 1, translate: here }, { opacity: 0, translate: here }], { duration: ANIMATION_MS.fade, easing: ease, fill: "both" }); m.pause(); return m; });
        moves.push(...fading);
        for (const el of b) put(el, at({ translate: from }, { translate: here }));
      } else {
        // (the page shown has a move for each way: two of one property would hide each other, so one is
        // its `translate` and the other its `transform`)
        const step = how === "none", out = way === 1 ? [{ translate: here }, { translate: `${-wide}px 0px` }] : [{ transform: "translateX(0px)" }, { transform: `translateX(${wide}px)` }];
        for (const el of a) put(el, step ? at(out[0], out[1]) : out, step ? "linear" : ease);
        for (const el of b) put(el, step ? at({ translate: from }, { translate: here }) : [{ translate: from }, { translate: here }], step ? "linear" : ease);
      }
      ways.set(way, { to: screen + way, kind: how, moves, raised: how === "fade" ? a : [] });
    }
    // (going back, the page shown is held in its place by the other way's move, whatever its class says:
    // with no page after it, there is none, and one is made)
    if (how !== "fade" && ways.has(-1) && !ways.has(1)) for (const el of a) { const m = el.animate([{ translate: "0px 0px" }, { translate: "0px 0px" }], { duration: STEP_MS, fill: "both" }); m.pause(); ways.get(-1)!.moves.unshift(m); }
    if (ways.size) ahead = { from: screen, ways };
    return whole;
  }
  const letGo = (ways: Iterable<Way>) => { for (const w of ways) { for (const m of w.moves) m.cancel(); for (const el of w.raised) el.style.zIndex = ""; } };
  /** The turns made ready are not wanted any more; one being shown is left alone. */
  export function forgetTurns() { const was = ahead; ahead = null; if (was) letGo(was.ways.values()); }
  /** Show a turn made ready, at once.  False where it was not: `settle` then.
   *  `done` is called when it has been let go, after `turned`. */
  export function turnAhead(from: number, to: number, direction: 1 | -1, done: () => void): boolean {
    const way = ahead?.from === from ? ahead.ways.get(direction) : undefined;
    if (!ahead || !way || way.to !== to || undrawn(screenEls(to))) return false;
    const all = [...ahead.ways.values()];
    ahead = null;
    for (const m of way.moves) {
      // (begun a frame in, so that the first frame shows it: the browser draws the first at the time it starts from)
      m.currentTime = way.kind === "none" ? STEP_MS / 2 : 16;
      m.play();
    }
    const mine = { stop() { if (running !== mine) return; running = null; letGo(all); done(); }, turned: way.kind === "none" };
    running = mine;
    if (!mine.turned) Promise.all(way.moves.map((m) => m.finished)).then(() => { if (running === mine) { mine.stop(); performance.mark("sheeets-turn-settled"); } }, () => {});
    return true;
  }
  /** The stand now shows the page turned to: a turn with no motion has nothing left to hold. */
  export function turned() { if (running?.turned) { running.stop(); performance.mark("sheeets-turn-settled"); } }
  $effect.pre(() => { if (desk) untrack(forgetTurns); });
  $effect(() => forgetTurns);

  /** Move the screen `from` out and the screen `to` in, as the viewer's
   *  `settle`; `startX` is how far a finger has already dragged them.  `to`
   *  null: back to where it was. */
  export function settle(from: number, to: number | null, direction: 1 | -1, startX = 0, kind: "slide" | "fade" | "none" = "slide") {
    running?.stop();
    forgetTurns();
    const a = screenEls(from), b = to === null ? screenEls(from + direction) : screenEls(to);
    const wide = stageW + 16;
    if (calm || off["no-animation"] || !a.length || !stageW || (kind === "none" && !startX) || (to !== null && !b.length)) { unstyle([...a, ...b]); return; }
    const timing = { duration: Math.max(60, ANIMATION_MS[kind === "none" ? "slide" : kind] * (1 - Math.min(Math.abs(startX) / wide, 0.7))),
                     easing: "cubic-bezier(.2, .7, .2, 1)" };
    const moves: Animation[] = [];
    for (const el of [...a, ...b]) { el.style.visibility = "visible"; el.style.translate = "none"; }
    if (kind === "fade" && to !== null && b.length) {
      for (const el of b) { el.style.zIndex = "1"; moves.push(el.animate([{ opacity: 0 }, { opacity: 1 }], timing)); }
    } else {
      const end = to === null ? 0 : -direction * wide;
      for (const el of a) moves.push(el.animate([{ transform: shift(startX) }, { transform: shift(end) }], timing));
      for (const el of b) moves.push(el.animate([{ transform: shift(startX + direction * wide) }, { transform: shift(end + direction * wide) }], timing));
    }
    for (const el of [...a, ...b]) el.style.transform = "";
    const mine = { stop() { for (const m of moves) m.cancel(); unstyle([...a, ...b]); if (running === mine) running = null; } };
    running = mine;
    Promise.all(moves.map((m) => m.finished)).then(() => {
      if (running !== mine) return;
      mine.stop();
      performance.mark("sheeets-turn-settled");
    }, () => {});
  }

  /** A finger dragging the shown screen `dx` px, with the screen `to` beside
   *  it; at either end (`to` null) the page gives a little and no more. */
  export function follow(dx: number, to: number | null) {
    const way = dx < 0 ? 1 : -1;
    forgetTurns();
    for (const el of screenEls(screen)) el.style.transform = shift(to === null ? dx * 0.25 : dx);
    if (to !== null) for (const el of screenEls(to)) { el.style.visibility = "visible"; el.style.translate = "none"; el.style.transform = shift(dx + way * (stageW + 16)); }
  }
  $effect(() => () => running?.stop());

  /** What a drag or a turn left on a screen, taken off. */
  export function release(s: number) { unstyle(screenEls(s)); }
  export function stop() { running?.stop(); }
  /** A turn is still being shown moving. */
  export function moving(): boolean { return !!running; }

  // ------------------------------------------------------------- the desk
  //
  // The editor's box rules: two fingers make the page larger round the place
  // between them (drawn scaled until they are lifted, then set once); a sweep
  // sideways over a page that fits turns it; a pen and a held finger select
  // and do not scroll.  Its pointers go to the page shown.

  const page = () => (desk ? deskSheet ?? null : seen ? pages[seen.leaf] ?? null : null);
  $effect(() => {
    const el = box;
    if (!el || !desk) return;
    const still = (e: TouchEvent) => { if (page()?.holding()) e.preventDefault(); };
    const offPinch = pinches(el, () => pageEl() ?? undefined, { get: () => deskZoom, set: (to) => (deskZoom = to) }, () => page()?.drop());
    // Ctrl and the wheel, as two fingers: the editor's page, not the whole app.
    const offWheel = wheelZooms(el, () => pageEl() ?? undefined, { get: () => deskZoom, set: (to) => (deskZoom = to) });
    const offSwipe = swipeTurns(el, { busy: () => !!page()?.busy(), fits: () => el.scrollWidth <= el.clientWidth + 2,
      turn: (by) => (onturn ?? deskPage?.extras.edit?.onturn)?.(by) });
    el.addEventListener("touchstart", still, { passive: false });
    el.addEventListener("touchmove", still, { passive: false });
    return () => { offPinch(); offWheel(); offSwipe(); el.removeEventListener("touchstart", still); el.removeEventListener("touchmove", still); };
  });
  // Check's page: two fingers, or Ctrl and the wheel, make it larger round
  // the place between them, Edit's way (`touch.pinches`, `pc.wheelZooms`):
  // drawn scaled while they move, the room's size set once they rest.
  let roomEl: HTMLDivElement | undefined = $state();
  $effect(() => {
    const el = box;
    if (!el || !check || desk) return;
    const sized = { get: () => checkZoom, set: (to: number) => (checkZoom = Math.round(to * 100) / 100) };
    const offPinch = pinches(el, () => roomEl, sized), offWheel = wheelZooms(el, () => roomEl, sized);
    return () => { offPinch(); offWheel(); };
  });
  /** One closure per leaf for its page's `onpresented`, so a turn passes the same one. */
  const presented = new Map<number, () => void>();
  const toldOf = (leaf: number) => {
    let told = presented.get(leaf);
    if (!told) presented.set(leaf, (told = () => extras.get(leaf)?.onpresented?.()));
    return told;
  };
  const handOn = (what: "down" | "move" | "up" | "cancel") => (e: PointerEvent) => { if (desk) page()?.[what](e); };

  // ------------------------------------------------------------- reaching in

  /** The element a leaf stands in, while it is ready. */
  export function element(leaf: number): HTMLElement | null {
    return box?.querySelector<HTMLElement>(`.spot[data-leaf="${leaf}"]`) ?? null;
  }
  /** The page seen: the desk's, or the stand's first. */
  export function pageEl(): HTMLElement | null {
    if (desk) return box?.querySelector<HTMLElement>(".spot.desk-row .page") ?? null;
    return seen ? element(seen.leaf)?.querySelector<HTMLElement>(".page, .paper") ?? null : null;
  }
  /** Where the stand's first page seen stands before Play's zoom, in the
   *  stage's px less what the box has scrolled: for the place handed to Edit. */
  export function standRect(): { left: number; top: number; width: number; height: number } | null {
    const spot = placed.find((p) => p.visible && p.clip === null);
    if (!spot) return null;
    const el = element(spot.leaf)?.querySelector<HTMLElement>(".page, .paper");
    const w = el?.offsetWidth ?? spot.width, h = el?.offsetHeight ?? spot.height;
    const f = checkScale;
    return { left: (spot.left + (spot.width - w) / 2) * f, top: (spot.top + (spot.height - h) / 2) * f - (box?.scrollTop ?? 0), width: w * f, height: h * f };
  }
  /** The desk's page, laid out, whatever the arrangement. */
  export function deskSheetOf(): ReturnType<typeof Page> | null { return deskSheet ?? null; }
  /** The box the pages scroll in: the desk's, and the stand's for a page fit to width. */
  export function scrollBox(): HTMLElement | null { return box ?? null; }
  /** The page component of a leaf (the one seen where none is named): to
   *  foretell an edit, bring a bar into sight, or ask where the bars are. */
  export function sheet(leaf?: number): ReturnType<typeof Page> | null {
    if (leaf === undefined && desk) return deskSheet ?? null;
    const at = leaf ?? seen?.leaf;
    return at === undefined ? null : pages[at] ?? null;
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="stage" class:desk class:fits class:tall class:check class:held={checkHeld} bind:this={box} bind:clientWidth={stageW} bind:clientHeight={stageH} bind:offsetWidth={stageOuter} data-scroll-box
  style:top={(desk || check) && inset ? `${inset.top}px` : null} style:bottom={(desk || check) && inset ? `${inset.bottom}px` : null}
  style:left={check && inset?.left ? `${inset.left}px` : null} style:right={check && inset?.right ? `${inset.right}px` : null}
  data-arrangement={arrangement} onpointerdown={handOn("down")} onpointermove={handOn("move")} onpointerup={handOn("up")}
  onpointercancel={handOn("cancel")} onpointerleave={() => { if (desk) page()?.leave(); }}>
  <!-- The desk's page, in a room of its own beside the stand's: see the style. -->
  <div class="deskroom" style:height={desk ? `${room + 24}px` : null} style:width={desk && seen ? `${Math.max(stageW, seen.left + seen.width)}px` : null}>
    {#if deskPage && deskSpot}
      {@const dex = deskPage.extras}{@const at = deskSpot}
      <div class="spot desk-row" class:seen={desk} class:fits={deskFits} data-leaf="desk" data-page={deskPage.page} aria-hidden={!desk}
        style:left={`${at.left}px`} style:top={`${at.top}px`} style:width={`${at.width}px`} style:height={`${at.height}px`}>
        {#if deskPreview}
          <Page bind:this={deskSheet} preview={deskPreview} width={at.width} paper={dex.paper} presentation="dom" ahead={!desk} soon={!!dex.soon}
            edit={dex.edit ?? null} marks={dex.marks ?? null} tones={dex.tones ?? null} doubts={dex.doubts ?? NONE} heard={dex.heard ?? null}
            onpresented={dex.onpresented ?? noop} onputting={dex.onputting ?? noop} ontapbar={dex.ontapbar} />
        {:else}
          <div class="paper waiting {dex.paper}" data-page={deskPage.page} style:width={`${at.width}px`} style:height={`${at.height}px`}></div>
        {/if}
      </div>
    {/if}
  </div>
  <div class="room" bind:this={roomEl} style:width={checkHeld ? `${Math.ceil(stageW * checkZoom)}px` : null}
    style:height={checkHeld ? `${Math.ceil(Math.max(standH, room) * checkScale)}px` : null}>
  <!-- (the scale on the pages, not on the room, whose clip it would shrink with them) -->
  <div class="zoomer" style:scale={checkScale !== 1 ? `${checkScale}` : null} style:height={`${desk ? 0 : Math.max(standH, room)}px`}
    style:transform={!desk && zoom.z > 1 ? `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.z})` : null}>
    {#each rows as g (g.r.leaf)}
      {@const r = g.r}{@const at = g.at}{@const ex = g.ex}
      {@const edit = ex?.edit ?? null}{@const marks = ex?.marks ?? null}{@const tones = ex?.tones ?? null}
      {@const doubts = ex?.doubts ?? NONE}{@const heard = ex?.heard ?? null}{@const ontapbar = ex?.ontapbar}{@const paper = ex?.paper ?? "white"}
      {#if at && ex}
        <div class="spot" class:seen={at.visible} class:over={at.clip !== null} class:sharp={(rested && sharpLeaves.has(r.leaf)) || checkSharp.has(r.leaf)} data-leaf={r.leaf} data-screen={r.screen}
          aria-hidden={!at.visible} style:left={`${at.left}px`} style:top={`${at.top}px`} style:width={`${at.width}px`} style:height={`${at.height}px`}
          style:clip-path={at.clip !== null ? `inset(0 0 ${Math.max(0, at.height - at.clip)}px 0)` : null}>
          {#key chip}
          {#if r.kind === "card"}
            {#if ex.card}{@render ex.card(r.entry)}{/if}
          {:else if ex.scan}
            <ScanLeaf leaf={r.leaf} picture={ex.scan.picture} problem={ex.scan.problem ?? ""} width={at.width} height={at.height} {paper}
              items={marks?.items ?? NONE} hide={marks?.hide ?? null} ghost={marks?.ghost ?? NONE} live={marks?.live ?? null}
              picked={marks?.picked ?? null} still={!(rested && sharpLeaves.has(r.leaf))} {doubts} {heard} wait={at.visible ? 0 : r.screen > screen ? 1 : 40} />
          {:else}
            {@const preview = g.preview}
            {@const glance = preview && (g.leaving || built.has(r.leaf)) ? null : glanceAt(r, at)}
            {#if preview && (g.leaving || built.has(r.leaf) || (at.visible && !(quick && (glance || known(r)))))}
              <Page bind:this={pages[r.leaf]} {preview} width={at.width} {paper} presentation={off["laid-out"] || sharpAt(r.leaf) || coarse(at) ? "dom" : "picture"}
                {edit} {marks} {tones} {doubts} {heard} onpresented={toldOf(r.leaf)} onputting={ex.onputting ?? noop} {ontapbar} waiting={!at.visible} known={knownAt(r, preview)} />
            {:else}
              <!-- (its picture while the page is not built, or which page it is: never a bare white page) -->
              <div class="paper waiting {paper}" data-bare data-page={r.page} data-music={glance ? "whole" : undefined} style:width={`${at.width}px`} style:height={`${at.height}px`}>{#if glance}<canvas class="whole" use:glanced={glance}></canvas>{#if marks?.items.length}<MarkCanvas items={marks.items} night={paper === "night"} {paper} aspect={at.width > 0 ? at.height / at.width : 1.414} waiting={!at.visible} hide={marks.hide} width={at.width} height={at.height} />{/if}{:else if at.visible}<span class="which">Page {r.page}</span>{/if}</div>
            {/if}
          {/if}
          {/key}
        </div>
      {/if}
    {/each}
  </div>
  </div>
</div>

<style>
  /* touch-action: what a finger may move natively.  Chrome hands an element's
     down to every element inside it as it is styled, so a change of it on the
     stage restyled every element of every page at the change of mode (5,541
     elements, 110 ms of the frame at x6, Task 12).  It is the same on the
     stage in both arrangements, and set on what is in it, which does not
     change: the stand's room takes no native move (on the desk it is empty),
     the desk's page scrolls. */
  .stage { position: absolute; inset: 0; overflow: auto; touch-action: pan-x pan-y; user-select: none; -webkit-user-select: none; }
  .room { touch-action: none; }
  .spot.desk-row.fits { touch-action: pan-y; }
  /* The desk's page is not inside the stand's room, whose touch-action it
     would take; on the stand it lies under the room, cut to the stage, so
     nothing scrolls and no finger reaches it. */
  .deskroom { position: relative; }
  .stage:not(.desk) > .deskroom { position: absolute; inset: 0; overflow: clip; }
  /* a page fit to the stand's width is read by scrolling down it */
  .stage.tall { overflow-y: auto; overscroll-behavior: contain; scrollbar-width: none; }
  /* The stage scrolls in both arrangements (overflow: auto), and its room
     says what there is to scroll: on the stand nothing, as tall as the stage
     and cut there, or the page fit to width down it.  Chrome resets what a
     finger may do inside a box that scrolls, so a stage scrolling on the
     desk and not on the stand restyled every element in it at the change,
     as touch-action did (Task 12). */
  .stage { scrollbar-width: none; }
  .stage.desk { overscroll-behavior: contain; scrollbar-width: auto; }
  .stage:not(.desk) > .room { height: 100%; overflow: clip; }
  .stage.tall:not(.desk) > .room { height: auto; overflow: visible; overflow-x: clip; }
  /* (.spot.desk-row.fits: nothing to move sideways, a sideways sweep is the page's to turn) */
  /* Pages waiting either side add nothing to what scrolls; they slide in from beside it. */
  .zoomer { position: relative; width: 100%; transform-origin: 0 0; overflow-x: visible; overflow-y: clip; }
  .desk .zoomer { overflow: clip; }
  /* A page waiting is moved aside on a layer of its own, not hidden: the
     visibility and pointer-events the stand used are inherited, so a turn
     restyled every element of the page shown and of the page hidden, 18 ms
     at full speed on a PC (Task 9).  Aside, it is laid out and painted while
     it waits, cannot be pressed, and a turn moves layers.  (The desk, whose
     box scrolls sideways, hides it as before.) */
  .spot { position: absolute; display: flex; align-items: center; justify-content: center; will-change: transform; }
  .spot.sharp { will-change: auto; }
  .stage:not(.desk) .spot:not(.seen) { translate: 0 -300vh; }
  .desk .spot:not(.seen) { visibility: hidden; pointer-events: none; }
  /* The top of the next page, over the bottom of this one. */
  .spot.over { z-index: 2; }
  /* The desk's page on the stand: laid out and transparent, not hidden.
     Hiding it by visibility would restyle every element of it when Edit
     shows it (Task 9: a page restyled was 18 ms at full speed on a PC);
     its opacity is the compositor's.  Out of a finger's way by lying under
     the stand's room, not by pointer-events, which is inherited as well:
     taking it off restyled the 5,541 elements of the page at the change
     (Task 12). */
  .stage:not(.desk) .spot.desk-row { translate: none; opacity: 0; }
  /* Painted while it rests: Chrome rasters no layer at opacity 0 unless its
     opacity may change, so without this the tablet's graphics chip painted
     the whole page at the press into Edit (owner's tablet, beta.16: mode 110
     ms median with it, 127 without; about 9 MB of tiles).  The pages waiting
     painted in place under the page shown did not help a turn (32 against
     29) and slowed entering Check (148 against 44): not kept. */
  .stage:not(.desk) .spot.desk-row { will-change: opacity, transform; }
  /* Rendered while it rests, not `content-visibility: hidden`.  Hidden so, it
     cost the turn a little less (23-24 ms against 25-28 on the owner's
     tablet) and the way back to Play less (30 against 42), but showing it
     again restyled all 5,121 elements and laid the whole document out again
     (5,772 of 6,201 objects) in the press into Edit, whether or not it had
     been measured ahead: into Edit 145-150 ms with it, 75-76 without
     (0.7.1-beta.2, stress part, two runs of five each, 2026-12-09). */
  /* Check: the page shown is read down by a finger in the room it has (its
     pictures hold a handful of elements, so this restyles little), and
     what Play draws over its pages is not shown: kept, so that Play comes
     back with nothing put on its pages. */
  .stage.check:not(.desk) > .room { touch-action: pan-x pan-y; }
  /* Held closer in Check: the room is as large as the page scaled, and the
     stage scrolls over it both ways. */
  .stage.check.held:not(.desk) > .room { overflow: clip; }
  .stage.check.held:not(.desk) { overscroll-behavior: contain; }
  .stage.check :global(.marks) { display: none; }
  .paper.waiting { background: #FFFFFF; box-shadow: 0 1px 8px rgba(0, 0, 0, .35); }
  .whole { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
  .paper.warm > .whole { mix-blend-mode: multiply; }
  .paper.night > .whole { filter: invert(1) hue-rotate(180deg); mix-blend-mode: screen; }
  .which { position: absolute; inset: 0; display: grid; place-items: center; font: 600 var(--text-page) var(--font-ui); color: #7A7A7A; }
  .paper.waiting.warm { background: #F4ECD8; }
  .paper.waiting.night { background: #0E0F12; box-shadow: 0 0 0 1px rgba(255, 255, 255, .08); }
</style>
