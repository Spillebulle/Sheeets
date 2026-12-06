<script lang="ts" module>
  import type { Snippet } from "svelte";
  import type { Drawing } from "../../lib/piece/drawing.svelte";
  import type { Rect as PageRect } from "../../lib/marks";
  import type { Picture } from "../../lib/pages";
  import type { Paper } from "../../lib/viewer";
  import type { PageMarks, PageTones, SheetEditProps } from "./Page.svelte";
  import type { Span } from "../desk/Reading.svelte";

  /** What the mode puts on one leaf, and how large it is. */
  export type PageExtras = {
    /** The leaf's size on the stand: from its shape (height over width) and
     *  how many leaves share its screen.  The desk shows it at this width too. */
    size: (aspect: number, count: number) => { width: number; height: number };
    paper: Paper;
    edit?: SheetEditProps | null;
    marks?: PageMarks | null;
    tones?: PageTones | null;
    doubts?: PageRect[];
    heard?: PageRect | null;
    ontapbar?: (bars: Span, staff: number) => void;
    onpresented?: () => void;
    /** A page of the original: its picture, drawn into a canvas, instead of the reading. */
    scan?: { picture: Picture | null; problem?: string };
    /** A set list's card, instead of a page: given the entry it is the card of. */
    card?: Snippet<[number]>;
    /** The drawing this page is of, where it is not the stack's (another piece of a set list);
     *  null for a piece whose drawing is not made yet (`Entries.reach`). */
    drawing?: Drawing | null;
  };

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
</script>

<script lang="ts">
  // The ready pages of a piece in one of two arrangements.  Play's stand: one
  // or two pages a screen, the screens either side waiting where a turn will
  // show them, half turns, held closer as a picture.  Edit's and Check's desk:
  // the page Play showed, alone, at the same width, in a box that scrolls.
  //
  // Every ready page is in one keyed list (by leaf), so changing arrangement
  // changes where each stands and which are seen, and nothing is mounted or
  // drawn again: on the owner's tablet a mode change that drew its page took
  // 536 ms (2026-12-05).  Only the pages a turn can reach are in the document
  // (`stack.readyPages`); the drawing is asked for those and no others.
  import { untrack } from "svelte";
  import { ANIMATION_MS } from "../../lib/prefs";
  import { off } from "../../lib/measure.svelte";
  import type { Preview } from "../../lib/editor";
  import { aspectOf, readyPages, spots, type Arrangement, type Ready, type Spot } from "../../lib/piece/stack";
  import { pinches, swipeTurns } from "../../lib/touch";
  import type { Leaf, Zoom } from "../../lib/viewer";
  import ScanLeaf from "./ScanLeaf.svelte";
  import Page from "./Page.svelte";

  let { drawing, arrangement, leaves, list, screen, half, fold, zoom, deskZoom = $bindable(1), perPage, onturn }: {
    /** The drawing of the entry shown; none for a piece not read yet (its pages are the original's). */
    drawing: Drawing | null; arrangement: Arrangement; leaves: Leaf[]; list: number[][]; screen: number; half: boolean;
    /** How far down the stage a half turn cuts, in px; null while no page is half turned. */
    fold: number | null;
    /** The stand's page held closer (a transform; it is never laid out again for it). */
    zoom: Zoom;
    /** How many times larger the desk's page is; set once when a pinch is let go. */
    deskZoom?: number;
    perPage: (leaf: number) => PageExtras;
    /** A finger swept sideways over the desk's page where it cannot move sideways. */
    onturn?: (by: 1 | -1) => void;
  } = $props();

  let box: HTMLDivElement | undefined = $state();
  let stageW = $state(0), stageH = $state(0);
  const pages: Record<number, ReturnType<typeof Page> | null | undefined> = {};
  const desk = $derived(arrangement === "desk");

  const shown = $derived(list[screen] ?? []);
  const ready = $derived(readyPages(list, leaves, screen, half, off["no-neighbours"]));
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

  // A page not drawn yet takes the shape of a ready page that is.
  const sizes = $derived.by(() => {
    const out = new Map<number, { width: number; height: number }>();
    const own = new Map<number, number | null>();
    for (const r of ready) {
      const found = r.kind === "page" && !extras.get(r.leaf)?.scan ? previewOf(r.leaf) : null;
      own.set(r.leaf, found ? aspectOf(found.svg) : null);
    }
    const anyAspect = [...own.values()].find((a) => a !== null) ?? 1.414;
    for (const r of ready) {
      const ex = extras.get(r.leaf);
      if (!ex) continue;
      let aspect = 1.414;
      if (ex.scan) aspect = ex.scan.picture?.aspect ?? 1.414;
      else if (r.kind === "page") {
        aspect = own.get(r.leaf) ?? anyAspect;
      }
      const s = ex.size(aspect, list[r.screen]?.length ?? 1);
      out.set(r.leaf, desk ? { width: Math.floor(s.width * deskZoom), height: Math.round(s.height * deskZoom) } : s);
    }
    return out;
  });
  const placed = $derived(spots(arrangement, ready, shown, sizes, { width: stageW, height: stageH }, half ? fold : null));
  const seen = $derived(placed.find((p) => p.visible && p.clip === null) ?? null);
  /** How far down what is seen goes: the box scrolls to it. */
  const room = $derived(Math.max(0, ...placed.filter((p) => p.visible).map((p) => p.top + p.height)));
  /** A page taller than the stage on the stand (fit to width): read by scrolling. */
  const tall = $derived(!desk && room > stageH + 1);
  /** The desk's page is no wider than its box: a sideways sweep turns it. */
  const fits = $derived(desk && !!seen && seen.width <= stageW + 1);

  // The drawing asks for the pages a turn can reach and no others, the one
  // shown first; asked again only when which pages those are changes.
  // (which drawing and whether a page of the original are part of it: a set
  // list moving on to the next piece asks another drawing for the same pages)
  const readyKey = $derived(ready.map((r) => {
    const ex = extras.get(r.leaf);
    const d = theirs(ex);
    return r.kind === "page" ? `${r.entry}/${r.page}/${d ? idOf(d) : 0}/${ex?.scan ? "scan" : ""}` : "card";
  }).join());
  /** The drawings last asked for pages: one asked for none now lets its pages go. */
  let asking = new Set<Drawing>();
  $effect(() => {
    void readyKey;
    untrack(() => {
      const asked = new Map<Drawing, number[]>();
      for (const r of ready) {
        const ex = extras.get(r.leaf);
        if (r.kind !== "page" || !ex || ex.scan) continue;
        const d = theirs(ex);
        if (d) asked.set(d, [...(asked.get(d) ?? []), r.page]);
      }
      for (const d of asking) if (!asked.has(d)) d.keepReady([]);
      for (const [d, wanted] of asked) d.keepReady(wanted);
      asking = new Set(asked.keys());
    });
  });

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
  const rows = $derived<Row[]>([...ready.map((r) => ({ r, at: placed.find((p) => p.leaf === r.leaf), ex: extras.get(r.leaf),
    preview: r.kind === "page" ? drawingOf(r.leaf)?.now(r.page) ?? null : null })), ...leaving]
    // In the document by leaf, whatever order they are wanted in: the keyed
    // list moved a page's element out and back in when the order changed,
    // and every turn changed it (shown first): a whole page restyled.
    .sort((x, y) => x.r.leaf - y.r.leaf));
  $effect.pre(() => { held = rows.filter((g) => !g.leaving); });
  $effect(() => {
    void readyKey;
    const leaves = untrack(() => ready.map((r) => r.leaf));
    untrack(() => { built = new Set(leaves.filter((l) => built.has(l))); });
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
  let running: { stop(): void } | null = null;
  const shift = (x: number) => `translateX(${x}px)`;
  const screenEls = (s: number): HTMLElement[] => box ? [...box.querySelectorAll<HTMLElement>(`.spot[data-screen="${s}"]`)] : [];
  function unstyle(els: HTMLElement[]) {
    for (const el of els) { el.style.visibility = ""; el.style.translate = ""; el.style.transform = ""; el.style.zIndex = ""; }
  }

  /** Move the screen `from` out and the screen `to` in, as the viewer's
   *  `settle`; `startX` is how far a finger has already dragged them.  `to`
   *  null: back to where it was. */
  export function settle(from: number, to: number | null, direction: 1 | -1, startX = 0, kind: "slide" | "fade" | "none" = "slide") {
    running?.stop();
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

  const page = () => (seen ? pages[seen.leaf] ?? null : null);
  $effect(() => {
    const el = box;
    if (!el || !desk) return;
    const still = (e: TouchEvent) => { if (page()?.holding()) e.preventDefault(); };
    const offPinch = pinches(el, () => pageEl() ?? undefined, { get: () => deskZoom, set: (to) => (deskZoom = to) }, () => page()?.drop());
    const offSwipe = swipeTurns(el, { busy: () => !!page()?.busy(), fits: () => el.scrollWidth <= el.clientWidth + 2,
      turn: (by) => (onturn ?? (seen ? extras.get(seen.leaf)?.edit?.onturn : undefined))?.(by) });
    el.addEventListener("touchstart", still, { passive: false });
    el.addEventListener("touchmove", still, { passive: false });
    return () => { offPinch(); offSwipe(); el.removeEventListener("touchstart", still); el.removeEventListener("touchmove", still); };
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
    return seen ? element(seen.leaf)?.querySelector<HTMLElement>(".page, .paper") ?? null : null;
  }
  /** The box the pages scroll in: the desk's, and the stand's for a page fit to width. */
  export function scrollBox(): HTMLElement | null { return box ?? null; }
  /** The page component of a leaf (the one seen where none is named): to
   *  foretell an edit, bring a bar into sight, or ask where the bars are. */
  export function sheet(leaf?: number): ReturnType<typeof Page> | null {
    const at = leaf ?? seen?.leaf;
    return at === undefined ? null : pages[at] ?? null;
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="stage" class:desk class:fits class:tall bind:this={box} bind:clientWidth={stageW} bind:clientHeight={stageH} data-scroll-box
  data-arrangement={arrangement} onpointerdown={handOn("down")} onpointermove={handOn("move")} onpointerup={handOn("up")}
  onpointercancel={handOn("cancel")} onpointerleave={() => { if (desk) page()?.leave(); }}>
  <div class="zoomer" style:height={`${Math.max(desk ? 0 : stageH, room + (desk ? 24 : 0))}px`}
    style:width={desk && seen ? `${Math.max(stageW, seen.left + seen.width)}px` : null}
    style:transform={!desk && zoom.z > 1 ? `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.z})` : null}>
    {#each rows as g (g.r.leaf)}
      {@const r = g.r}{@const at = g.at}{@const ex = g.ex}
      {@const edit = ex?.edit ?? null}{@const marks = ex?.marks ?? null}{@const tones = ex?.tones ?? null}
      {@const doubts = ex?.doubts ?? NONE}{@const heard = ex?.heard ?? null}{@const ontapbar = ex?.ontapbar}{@const paper = ex?.paper ?? "white"}
      {#if at && ex}
        <div class="spot" class:seen={at.visible} class:over={at.clip !== null} data-leaf={r.leaf} data-screen={r.screen}
          aria-hidden={!at.visible} style:left={`${at.left}px`} style:top={`${at.top}px`} style:width={`${at.width}px`} style:height={`${at.height}px`}
          style:clip-path={at.clip !== null ? `inset(0 0 ${Math.max(0, at.height - at.clip)}px 0)` : null}>
          {#if r.kind === "card"}
            {#if ex.card}{@render ex.card(r.entry)}{/if}
          {:else if ex.scan}
            <ScanLeaf leaf={r.leaf} picture={ex.scan.picture} problem={ex.scan.problem ?? ""} width={at.width} height={at.height} {paper}
              items={marks?.items ?? NONE} hide={marks?.hide ?? null} ghost={marks?.ghost ?? NONE} live={marks?.live ?? null}
              picked={marks?.picked ?? null} {doubts} {heard} wait={at.visible ? 0 : r.screen > screen ? 1 : 40} />
          {:else}
            {@const preview = g.preview}
            {#if preview && (at.visible || g.leaving || built.has(r.leaf))}
              <Page bind:this={pages[r.leaf]} {preview} width={at.width} {paper} presentation={off["pictures"] ? "picture" : "dom"}
                {edit} {marks} {tones} {doubts} {heard} onpresented={toldOf(r.leaf)} {ontapbar} />
            {:else}
              <div class="paper waiting {paper}" data-page={r.page} style:width={`${at.width}px`} style:height={`${at.height}px`}></div>
            {/if}
          {/if}
        </div>
      {/if}
    {/each}
  </div>
</div>

<style>
  .stage { position: absolute; inset: 0; overflow: hidden; touch-action: none; user-select: none; -webkit-user-select: none; }
  /* a page fit to the stand's width is read by scrolling down it */
  .stage.tall { overflow-y: auto; overscroll-behavior: contain; scrollbar-width: none; }
  .stage.desk { overflow: auto; touch-action: pan-x pan-y; overscroll-behavior: contain; }
  /* nothing to move sideways: a sideways sweep is the page's to turn */
  .stage.desk.fits { touch-action: pan-y; }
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
  .stage:not(.desk) .spot:not(.seen) { translate: 0 -300vh; }
  .desk .spot:not(.seen) { visibility: hidden; pointer-events: none; }
  /* The top of the next page, over the bottom of this one. */
  .spot.over { z-index: 2; }
  .paper.waiting { background: #FFFFFF; box-shadow: 0 1px 8px rgba(0, 0, 0, .35); }
  .paper.waiting.warm { background: #F4ECD8; }
  .paper.waiting.night { background: #0E0F12; box-shadow: 0 0 0 1px rgba(255, 255, 255, .08); }
</style>
