<script lang="ts" module>
  /** How far in from each side of the screen the music's room is, in px. */
  export type Hole = { top: number; bottom: number; left: number; right: number };
</script>

<script lang="ts">
  // Check on the piece screen: the original, the music and one sidebar
  // around the shared pages (`PageStack`, which the screen lays under this,
  // in the room left for it: `hole`).  Nothing of the music is here: the
  // room is a hole a finger reaches the pages through.
  //
  // Mounted ahead and moved aside while another mode shows (as Edit is,
  // Task 12): entering Check only shows it.  Moved, not hidden, so that
  // nothing inherited changes under it: `inert` is inherited, and turning it
  // off restyled the whole of Check at the entry (1.8 ms at full speed on the
  // PC with 150 doubts, 1,395 elements; review I4), where `aria-hidden` cost
  // nothing measurable.  So resting it is hidden from screen readers, and
  // focus that Tab brings into it is moved on past it (`pastlayer.keepOut`).
  //
  // Sizes: at every size the original and the reading share one place, one
  // of them shown at a time, with the "Original" / "Reading" swap above it
  // (the owner on beta.5: "I want both portrait and landscape to have the
  // original/reading toggle instead of showing both at the same time").
  // Lying down (700 px wide and more) the sidebar is right of it; upright it
  // is under the music, and under 700 px it folds to one line naming the bar.
  // Correcting upright or under 700 px, the sidebar folds to its top part
  // (the bar, its doubt's choices, the bar's facts) with the list behind the
  // fold control, and takes at most what leaves the music half the screen
  // (42 % at most, the list opened): the controller's ruling on review I3.
  import type { Snippet } from "svelte";
  import { ChevronDown, ChevronUp, ZoomIn, ZoomOut } from "@lucide/svelte";
  import type { PageIndex } from "../../lib/marks";
  import type { Span } from "../../lib/piece/stack";
  import { keepOut } from "../../lib/piece/pastlayer";
  import { pinches } from "../../lib/touch";
  import { wheelZooms } from "../../lib/pc";
  import { holds } from "../../lib/hold";
  import { clampSide, loadSide, saveSide } from "../../lib/sidesize";
  import ResizeHandle from "../ResizeHandle.svelte";

  let { active, editing = false, head, scan, tools, sidebar, boxes, page, named = "", ontapbar, onplace, hole = $bindable(null),
    readingZoom = $bindable(1), fitWidth = 0 }: {
    active: boolean;
    /** Correcting the reading in the music's room. */
    editing?: boolean;
    /** The screen's bar. */
    head: Snippet;
    /** The original's page shown (its picture and what is marked on it), or null where there is none to show yet. */
    scan: Snippet | null;
    /** Beside the original's name: its pages. */
    tools?: Snippet;
    sidebar: Snippet;
    /** Where the bars are on the original: [page, bar, staff, left, right, top, bottom], left and right in
     *  fractions of the page's width, top and bottom of its height (`/api/versions/<id>/bars`). */
    boxes: PageIndex["boxes"] | null;
    /** The original's page shown. */
    page: number;
    /** The bar selected, in a few words: the sidebar folded on a phone says it. */
    named?: string;
    /** A tap on a bar of the original. */
    ontapbar: (bars: Span, staff: number, extend?: boolean) => void;
    /** A tap on the original away from its bars, as fractions of the page. */
    onplace?: (at: { x: number; y: number }) => void;
    hole?: Hole | null;
    /** How many times larger the reading is shown than fitted to the room
     *  (the page stack's `checkZoom`): the zoom buttons work on what is shown. */
    readingZoom?: number;
    /** How wide the reading's page is shown fitted to the room, in px: the
     *  original's page is fitted to the same width, no wider than its room
     *  (the owner, 2026-12-08: "scaled to fit in the view better like the
     *  reading"); 0 while not known, and the whole page is fitted in its room. */
    fitWidth?: number;
  } = $props();

  let root: HTMLDivElement | undefined = $state();
  let room: HTMLDivElement | undefined = $state();
  let box: HTMLDivElement | undefined = $state();
  let sheet: HTMLDivElement | undefined = $state();
  let zoom = $state(1);
  let swap = $state<"original" | "reading">("reading");
  // The original's room and the page's shape, for its width at the whole page.
  let boxW = $state(0), boxH = $state(0), aspect = $state(0);
  $effect(() => {
    if (!box) return;
    const el = box;
    // (sizes as the observer hands them, once laid out: read here they forced
    // the layout of the whole of Check in the task that made it, 337 ms of a
    // 1,011 ms task behind Play on the tablet, 2026-12-11)
    const read = () => { boxW = el.clientWidth; boxH = el.clientHeight; };
    const watch = new ResizeObserver(read);
    watch.observe(el);
    // the picture's own shape once it is in (a load does not bubble: caught on the way down)
    const loaded = (e: Event) => { const img = e.target as HTMLImageElement; if (img?.naturalWidth) aspect = img.naturalHeight / img.naturalWidth; };
    el.addEventListener("load", loaded, true);
    return () => { watch.disconnect(); el.removeEventListener("load", loaded, true); };
  });
  /** The original's width at the whole page: the reading's, no wider than its room;
   *  before that is known, the whole page in its room. */
  const fitted = $derived(boxW <= 0 ? 0 : fitWidth > 0 ? Math.min(fitWidth, boxW)
    : aspect > 0 && boxH > 0 ? Math.min(boxW, Math.floor(boxH / aspect)) : boxW);
  /** The zoom of what is shown, and how to set it. */
  const shownZoom = $derived(swap === "original" ? zoom : readingZoom);
  function setZoom(to: number) {
    const z = Math.min(4, Math.max(1, Math.round(to * 100) / 100));
    if (swap === "original") zoom = z; else readingZoom = z;
  }
  let folded = $state(false);
  let listOpen = $state(false);
  $effect(() => { if (!editing) listOpen = false; });

  // The sidebar's size, dragged by its inner edge (the left one lying down, the top one upright on a
  // tablet) and kept on this device, one size for each way.  Set once on release (`ResizeHandle`):
  // setting it moves the music's room, which lays the pages out again.  Under 700 px it is folded to
  // a line and has no edge to drag; correcting upright it takes what its top part needs.
  let wide = $state(loadSide("check-w")), tall = $state(loadSide("check-h"));
  let edge = $state<"left" | "top" | null>(null);
  $effect(() => {
    const lying = matchMedia("(min-width: 700px) and (orientation: landscape)"), upright = matchMedia("(min-width: 700px) and (orientation: portrait)");
    const read = () => (edge = lying.matches ? "left" : upright.matches ? "top" : null);
    read();
    lying.addEventListener("change", read); upright.addEventListener("change", read);
    return () => { lying.removeEventListener("change", read); upright.removeEventListener("change", read); };
  });
  let side: HTMLElement | undefined = $state();
  const limits = () => edge === "top"
    ? { min: 160, max: Math.round((side?.parentElement?.getBoundingClientRect().height ?? innerHeight) * 0.7) }
    : { min: 320, max: Math.min(720, Math.round((root?.getBoundingClientRect().width ?? innerWidth) * 0.6)) };
  function setSide(px: number | null) {
    const at = edge === "top" ? "check-h" : "check-w", l = limits(), to = px === null ? null : clampSide(px, l.min, l.max);
    if (edge === "top") tall = to; else wide = to;
    saveSide(at, to);
  }

  // The music's room, measured whenever it changes size, resting too, so that
  // the pages stand in it from the frame Check is entered.
  $effect(() => {
    if (!root || !room) return;
    const measure = () => {
      const r = root!.getBoundingClientRect(), h = room!.getBoundingClientRect();
      const next = { top: Math.round(h.top - r.top), left: Math.round(h.left - r.left), right: Math.round(r.right - h.right), bottom: Math.round(r.bottom - h.bottom) };
      if (!hole || next.top !== hole.top || next.left !== hole.left || next.right !== hole.right || next.bottom !== hole.bottom) hole = next;
    };
    // (first measured when the observer first reports, after the frame lays it out: not forced here)
    const watch = new ResizeObserver(measure);
    watch.observe(root); watch.observe(room);
    return () => watch.disconnect();
  });
  $effect(() => {
    if (!box) return;
    const sized = { get: () => zoom, set: (to: number) => (zoom = to) };
    const offPinch = pinches(box, () => sheet, sized), offWheel = wheelZooms(box, () => sheet, sized);
    return () => { offPinch(); offWheel(); };
  });

  /** The bar under a point of the original's page, if any: the smallest box holding it. */
  function barAt(x: number, y: number): PageIndex["boxes"][number] | null {
    let best: PageIndex["boxes"][number] | null = null, area = Infinity;
    for (const b of boxes ?? []) {
      if (b[0] !== page || x < b[3] || x > b[4] || y < b[5] - 0.01 || y > b[6] + 0.01) continue;
      const a = (b[4] - b[3]) * (b[6] - b[5]);
      if (a < area) { area = a; best = b; }
    }
    return best;
  }
  function tap(e: MouseEvent) {
    if (!sheet) return;
    const r = sheet.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
    const b = barAt(x, y);
    if (b) ontapbar({ first: b[1], last: b[1] }, b[2], e.shiftKey);
    else onplace?.({ x, y });
  }
  // A bar of the original held reaches the selection up to it, as Shift and a click does.
  $effect(() => {
    if (!sheet) return;
    const el = sheet;
    return holds(el, (cx, cy) => {
      const r = el.getBoundingClientRect(), b = barAt((cx - r.left) / r.width, (cy - r.top) / r.height);
      if (b) ontapbar({ first: b[1], last: b[1] }, b[2], true);
    });
  });
  /** Resting, a control of Check reached by the keyboard passes the focus on
   *  past Check, the way it was going, as `inert` would have (`pastlayer.ts`). */
  function rest(e: FocusEvent) { if (!active && root) keepOut(e, root); }
  /** Bring what is marked on the original into sight. */
  export function showMark() { sheet?.querySelector("[data-mark]")?.scrollIntoView?.({ block: "center", inline: "nearest" }); }
  /** Show the original where it and the reading share one place. */
  export function toOriginal() { swap = "original"; }
  /** Which of the two is shown. */
  export function showing(): "original" | "reading" { return swap; }
  /** Ctrl and plus, minus or nought (`pc.zoomKey`) on the original: larger, smaller, the whole page. */
  export function zoomStep(dir: 1 | -1 | 0) { setZoom(dir === 0 ? 1 : zoom + dir * 0.25); }
</script>

<div class="check" style:--side-w={wide === null ? null : `clamp(320px, ${wide}px, 60%)`} style:--side-h={tall === null ? null : `clamp(160px, ${tall}px, 70%)`}
  class:resting={!active} class:folded={folded && !editing} class:editing class:list-open={listOpen} bind:this={root} data-check data-swap={swap} aria-hidden={!active} onfocusin={rest}>
  <div class="head">{@render head()}</div>
  <div class="body">
    <!-- The swap, and the original's own tools beside it while it is shown: one row, where the
         original had a head of its own under the swap saying "Original" again (Task 22). -->
    <div class="swap-row">
      <div class="swap seg" role="group" aria-label="Shown here">
        <button class:on={swap === "original"} aria-pressed={swap === "original"} onclick={() => (swap = "original")} data-swap-to="original">Original</button>
        <button class:on={swap === "reading"} aria-pressed={swap === "reading"} onclick={() => (swap = "reading")} data-swap-to="reading">Reading</button>
      </div>
      <span class="o-tools">
        <!-- Zoom, on whichever is shown: two fingers and Ctrl with the wheel do it too, as in Play and Edit. -->
        <button class="btn ghost" disabled={shownZoom <= 1} onclick={() => setZoom(shownZoom - 0.25)} data-zoom-out
          title={`Further away. Two fingers, or Ctrl and the wheel, do it too.`} aria-label={`The ${swap} smaller`}><ZoomOut size={16} strokeWidth={1.5} /></button>
        <button class="btn ghost figure pct" disabled={shownZoom <= 1} onclick={() => setZoom(1)} data-zoom
          title="The whole page." aria-label={`The ${swap} at the whole page`}>{Math.round(shownZoom * 100)}%</button>
        <button class="btn ghost" disabled={shownZoom >= 4} onclick={() => setZoom(shownZoom + 0.25)} data-zoom-in
          title="Closer. Two fingers, or Ctrl and the wheel, do it too." aria-label={`The ${swap} larger`}><ZoomIn size={16} strokeWidth={1.5} /></button>
        {#if scan}
          <span class="pages" class:off={swap !== "original"} aria-hidden={swap !== "original"}>{@render tools?.()}</span>
        {/if}
      </span>
    </div>
    <div class="room" bind:this={room} aria-hidden="true"></div>
    {#if scan}
      <section class="original" data-scan aria-label="The original">
        <div class="o-box" bind:this={box}>
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
          <div class="sheet" bind:this={sheet} style:width={fitted ? `${Math.round(fitted * zoom)}px` : `${zoom * 100}%`} onclick={tap}>{@render scan()}</div>
        </div>
      </section>
    {/if}
    <aside class="side" bind:this={side}>
      {#if edge && !(edge === "top" && editing && !listOpen)}
        <ResizeHandle {edge} label="Check sidebar" measure={() => (edge === "top" ? side?.getBoundingClientRect().height : side?.getBoundingClientRect().width) ?? 0} {limits} onset={setSide} />
      {/if}
      {#if editing}
        <button class="fold" onclick={() => (listOpen = !listOpen)} aria-expanded={listOpen} data-list-fold
          title={listOpen ? "Fold the list away: the music gets the room." : "Show the list of doubts under the bar."}>
          {#if listOpen}<ChevronDown size={18} strokeWidth={1.75} />{:else}<ChevronUp size={18} strokeWidth={1.75} />{/if}
          <span>{named || "Nothing selected"}</span>
        </button>
      {:else}
      <button class="fold" onclick={() => (folded = !folded)} aria-expanded={!folded} title={folded ? "Show the bar and the doubts." : "Fold the sidebar to one line."}>
        {#if folded}<ChevronUp size={18} strokeWidth={1.75} />{:else}<ChevronDown size={18} strokeWidth={1.75} />{/if}
        <span>{named || "Nothing selected"}</span>
      </button>
      {/if}
      <div class="side-body">{@render sidebar()}</div>
    </aside>
  </div>
</div>

<style>
  /* Over the pages, which are the screen's: only what is drawn here takes a
     press, the room for the music lets every press through to the pages. */
  .check { position: absolute; inset: 0; z-index: 25; display: flex; flex-direction: column; pointer-events: none; }
  /* (Just off the screen, not far: what comes in is then drawn already, `ahead.ts`.) */
  .check.resting { translate: 0 -110vh; }
  /* (above the row under it: its animation makes it a layer of its own, and the
     dimmed zoom buttons of that row were then drawn over More's menu) */
  .head { flex: none; position: relative; z-index: 2; pointer-events: auto; }
  .body { flex: 1; min-height: 0; display: grid; grid-template: "swap" auto "main" 1fr "side" 45% / 1fr; }
  .folded .body { grid-template-rows: auto 1fr auto; }
  .room { grid-area: main; min-height: 0; }
  .swap-row { grid-area: swap; pointer-events: auto; display: flex; align-items: center; justify-content: space-between; gap: var(--s2);
    min-height: var(--h-toolbar); padding: 0 var(--s2); background: var(--chrome); border-bottom: 1px solid var(--line); }
  .swap button { height: var(--h-button); padding: 0 var(--s3); font-size: var(--text-control); }
  .original { grid-area: main; min-width: 0; min-height: 0; display: flex; flex-direction: column; pointer-events: auto; background: var(--chrome); z-index: 1; }
  .check[data-swap="reading"] .original { visibility: hidden; pointer-events: none; }
  .o-tools { display: flex; align-items: center; gap: 2px; color: var(--text-muted); min-width: 0; }
  .pages { display: flex; align-items: center; gap: 2px; white-space: nowrap; }
  .pages.off { display: none; }
  .pct { min-width: 52px; font-size: var(--text-small); }
  /* A phone's row has no room for the figure beside the page count: the
     two buttons stay, and the figure goes (measured: "1 of 2" broke into
     three lines at 390 px). */
  .swap-row { container-type: inline-size; }
  @container (max-width: 440px) { .pct { display: none; } }
  /* The page is fitted to the room and stands at the top in the middle of
     it, on the reading's backdrop, as the reading's page does; held closer
     it scrolls from its top left. */
  .o-box { display: flex; align-items: flex-start; }
  .sheet { flex: none; margin: 0 auto; }
  .o-tools :global(.btn) { height: var(--h-button); min-width: var(--h-button); padding: 0 8px; justify-content: center; }
  :global(html.tablet) .swap button, :global(html.tablet) .o-tools :global(.btn) { height: var(--h-nav); min-width: var(--h-nav); }
  /* The original is content, not chrome: its page paper-white in both themes. */
  .o-box { flex: 1; min-height: 0; overflow: auto; background: var(--backdrop); touch-action: pan-x pan-y; overscroll-behavior: contain; }
  .sheet { position: relative; cursor: pointer; background: #FFFFFF; }
  .side { position: relative; grid-area: side; min-width: 0; min-height: 0; display: flex; flex-direction: column; pointer-events: auto; background: var(--chrome); border-top: 1px solid var(--line); }
  .side-body { flex: 1; min-height: 0; display: flex; flex-direction: column; }
  .folded .side-body { display: none; }
  .fold { flex: none; display: flex; align-items: center; gap: var(--s2); min-height: var(--h-panelhead); padding: 0 var(--s3); border: 0; border-bottom: 1px solid var(--line-soft);
    background: transparent; color: var(--text-strong); font: 600 var(--text-control) var(--font-ui); cursor: pointer; text-align: left; }
  .fold span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  /* Correcting upright, the list folded: the top part alone, scrolling in
     what it is given (the swap's row, 44 px, above the music). */
  @media (orientation: portrait), (max-width: 699px) {
    .check.editing:not(.list-open) .body { grid-template-rows: auto 1fr fit-content(min(42%, calc(100% - 50vh - 50px))); }
    .editing:not(.list-open) .side-body :global(section.list) { display: none; }
    .editing:not(.list-open) .side-body :global(section.top) { flex: 1 1 auto; max-height: none; border-bottom: 0; }
  }

  /* Upright on a tablet: the sidebar under the music, never folded to a line
     (there is room for it); correcting, it folds as on a phone. */
  @media (min-width: 700px) and (orientation: portrait) {
    .body, .folded .body { grid-template-rows: auto 1fr var(--side-h, 42%); }
    .fold { display: none; }
    .editing .fold { display: flex; }
    .folded .side-body { display: flex; }
  }
  /* Lying down: the sidebar right. */
  @media (min-width: 700px) and (orientation: landscape) {
    .body, .folded .body { grid-template: "swap side" auto "main side" 1fr / 1fr var(--side-w, clamp(320px, 34vw, 440px)); }
    .side { border-top: 0; border-left: 1px solid var(--line); }
    .fold { display: none; }
    .folded .side-body { display: flex; }
  }
</style>
