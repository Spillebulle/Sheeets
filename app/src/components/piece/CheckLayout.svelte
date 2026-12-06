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
  // nothing measurable.  So resting it is hidden from screen readers, and a
  // key that would move into it is sent back out (`keepOut`).
  //
  // Sizes, from the plan: wider than 1279 and taller than 820 px, the
  // original 31 %, the music, and the sidebar; lying smaller, the original
  // and the reading swapped in one place, the sidebar right; upright, the
  // original 30 % above, the sidebar under the music; under 700 px the swap,
  // and the sidebar under the music, folding to one line naming the bar.
  // Correcting upright or under 700 px, the sidebar folds to its top part
  // (the bar, its doubt's choices, the bar's facts) with the list behind the
  // fold control, and takes at most what leaves the music half the screen
  // (42 % at most, the list opened): the controller's ruling on review I3.
  import type { Snippet } from "svelte";
  import { ChevronDown, ChevronUp, ZoomIn, ZoomOut } from "@lucide/svelte";
  import type { PageIndex } from "../../lib/marks";
  import type { Span } from "../../lib/piece/stack";
  import { pinches } from "../../lib/touch";

  let { active, editing = false, head, scan, tools, sidebar, boxes, page, named = "", ontapbar, onplace, hole = $bindable(null) }: {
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
    ontapbar: (bars: Span, staff: number) => void;
    /** A tap on the original away from its bars, as fractions of the page. */
    onplace?: (at: { x: number; y: number }) => void;
    hole?: Hole | null;
  } = $props();

  let root: HTMLDivElement | undefined = $state();
  let room: HTMLDivElement | undefined = $state();
  let box: HTMLDivElement | undefined = $state();
  let sheet: HTMLDivElement | undefined = $state();
  let zoom = $state(1);
  let swap = $state<"original" | "reading">("reading");
  let folded = $state(false);
  let listOpen = $state(false);
  $effect(() => { if (!editing) listOpen = false; });

  // The music's room, measured whenever it changes size, resting too, so that
  // the pages stand in it from the frame Check is entered.
  $effect(() => {
    if (!root || !room) return;
    const measure = () => {
      const r = root!.getBoundingClientRect(), h = room!.getBoundingClientRect();
      const next = { top: Math.round(h.top - r.top), left: Math.round(h.left - r.left), right: Math.round(r.right - h.right), bottom: Math.round(r.bottom - h.bottom) };
      if (!hole || next.top !== hole.top || next.left !== hole.left || next.right !== hole.right || next.bottom !== hole.bottom) hole = next;
    };
    const watch = new ResizeObserver(measure);
    watch.observe(root); watch.observe(room);
    measure();
    return () => watch.disconnect();
  });
  $effect(() => { if (box) return pinches(box, () => sheet, { get: () => zoom, set: (to) => (zoom = to) }); });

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
    if (b) ontapbar({ first: b[1], last: b[1] }, b[2]);
    else onplace?.({ x, y });
  }
  /** Resting, a control of Check reached by the keyboard gives the focus back
   *  to the screen, as `inert` would have kept it out. */
  function keepOut(e: FocusEvent) {
    if (active) return;
    (e.target as HTMLElement | null)?.blur?.();
    const back = e.relatedTarget as HTMLElement | null;
    if (back && !root?.contains(back)) back.focus({ preventScroll: true });
  }
  /** Bring what is marked on the original into sight. */
  export function showMark() { sheet?.querySelector("[data-mark]")?.scrollIntoView?.({ block: "center", inline: "nearest" }); }
  /** Show the original where it and the reading share one place. */
  export function toOriginal() { swap = "original"; }
</script>

<div class="check" class:resting={!active} class:folded={folded && !editing} class:editing class:list-open={listOpen} bind:this={root} data-check data-swap={swap} aria-hidden={!active} onfocusin={keepOut}>
  <div class="head">{@render head()}</div>
  <div class="body">
    <div class="swap seg" role="group" aria-label="Shown here">
      <button class:on={swap === "original"} aria-pressed={swap === "original"} onclick={() => (swap = "original")} data-swap-to="original">Original</button>
      <button class:on={swap === "reading"} aria-pressed={swap === "reading"} onclick={() => (swap = "reading")} data-swap-to="reading">Reading</button>
    </div>
    <div class="room" bind:this={room} aria-hidden="true"></div>
    {#if scan}
      <section class="original" data-scan>
        <div class="o-head">
          <span class="eyebrow">Original</span>
          <span class="o-tools">
            <button class="btn ghost" disabled={zoom <= 1} onclick={() => (zoom = Math.max(1, zoom - 0.5))} title="Smaller." aria-label="The original smaller"><ZoomOut size={16} strokeWidth={1.5} /></button>
            <button class="btn ghost" disabled={zoom >= 4} onclick={() => (zoom = Math.min(4, zoom + 0.5))} title="Larger." aria-label="The original larger"><ZoomIn size={16} strokeWidth={1.5} /></button>
            {@render tools?.()}
          </span>
        </div>
        <div class="o-box" bind:this={box}>
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
          <div class="sheet" bind:this={sheet} style:width={`${zoom * 100}%`} onclick={tap}>{@render scan()}</div>
        </div>
      </section>
    {/if}
    <aside class="side">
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
  .check.resting { translate: 0 -300vh; }
  .head { flex: none; pointer-events: auto; }
  .body { flex: 1; min-height: 0; display: grid; grid-template: "swap" auto "main" 1fr "side" 45% / 1fr; }
  .folded .body { grid-template-rows: auto 1fr auto; }
  .room { grid-area: main; min-height: 0; }
  .swap { grid-area: swap; pointer-events: auto; justify-self: start; margin: 6px 8px; background: var(--chrome); }
  .swap button { height: 36px; padding: 0 14px; }
  .original { grid-area: main; min-width: 0; min-height: 0; display: flex; flex-direction: column; pointer-events: auto; background: var(--chrome); z-index: 1; }
  .check[data-swap="reading"] .original { visibility: hidden; pointer-events: none; }
  .o-head { flex: none; min-height: 44px; display: flex; align-items: center; justify-content: space-between; padding: 4px var(--s3); border-bottom: 1px solid var(--line); }
  .o-tools { display: flex; align-items: center; gap: 2px; color: var(--text-muted); }
  .o-tools :global(.btn) { height: 36px; min-width: 36px; padding: 0 8px; justify-content: center; }
  /* The original is content, not chrome: paper-white in both themes. */
  .o-box { flex: 1; min-height: 0; overflow: auto; background: #FFFFFF; touch-action: pan-x pan-y; overscroll-behavior: contain; }
  .sheet { position: relative; cursor: pointer; }
  .side { grid-area: side; min-width: 0; min-height: 0; display: flex; flex-direction: column; pointer-events: auto; background: var(--chrome); border-top: 1px solid var(--line); }
  .side-body { flex: 1; min-height: 0; display: flex; flex-direction: column; }
  .folded .side-body { display: none; }
  .fold { flex: none; display: flex; align-items: center; gap: var(--s2); min-height: 44px; padding: 0 var(--s3); border: 0; border-bottom: 1px solid var(--line-soft);
    background: transparent; color: var(--text-strong); font: 600 var(--text-control) var(--font-ui); cursor: pointer; text-align: left; }
  .fold span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  /* Correcting on a phone, the list folded: the top part alone, scrolling in
     what it is given (the swap's row, about 48 px, above the music). */
  @media (max-width: 699px) {
    .check.editing:not(.list-open) .body { grid-template-rows: auto 1fr fit-content(min(42%, calc(100% - 50vh - 50px))); }
    .editing:not(.list-open) .side-body :global(section.list) { display: none; }
    .editing:not(.list-open) .side-body :global(section.top) { flex: 1 1 auto; max-height: none; border-bottom: 0; }
  }

  /* Upright: the original above the music, the sidebar under it. */
  @media (min-width: 700px) and (orientation: portrait) {
    .body { grid-template: "orig" 30% "main" 1fr "side" 42% / 1fr; }
    .swap, .fold { display: none; }
    .original { grid-area: orig; border-bottom: 1px solid var(--line); }
    .check[data-swap] .original { visibility: visible; pointer-events: auto; }
    .folded .side-body { display: flex; }
  }
  /* Correcting upright (not three abreast): the list folded, the music's room
     half the screen; 70 % of the body less half the screen is what is left. */
  @media (min-width: 700px) and (orientation: portrait) and (max-width: 1279px), (min-width: 700px) and (orientation: portrait) and (max-height: 820px) {
    .editing .fold { display: flex; }
    .check.editing:not(.list-open) .body { grid-template-rows: 30% 1fr fit-content(min(42%, calc(70% - 50vh - 2px))); }
    .editing:not(.list-open) .side-body :global(section.list) { display: none; }
    .editing:not(.list-open) .side-body :global(section.top) { flex: 1 1 auto; max-height: none; border-bottom: 0; }
  }
  /* Lying down: the original and the reading in one place, the sidebar right. */
  @media (min-width: 700px) and (orientation: landscape) {
    .body { grid-template: "swap side" auto "main side" 1fr / 1fr clamp(320px, 34vw, 440px); }
    .side { border-top: 0; border-left: 1px solid var(--line); }
    .fold { display: none; }
    .folded .side-body { display: flex; }
  }
  /* Room for all three side by side. */
  @media (min-width: 1280px) and (min-height: 821px) {
    .body { grid-template: "orig main side" 1fr / 31% 1fr clamp(340px, 29vw, 460px); }
    .swap { display: none; }
    .original { grid-area: orig; border-right: 1px solid var(--line); }
    .check[data-swap] .original { visibility: visible; pointer-events: auto; }
  }
</style>
