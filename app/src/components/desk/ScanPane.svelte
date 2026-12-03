<script lang="ts">
  // The scan beside the reading: page by page, larger and smaller, with what
  // is marked on it.  A tap on it says where, as fractions of the page.
  import type { Snippet } from "svelte";
  import { ChevronLeft, ChevronRight, ZoomIn, ZoomOut } from "@lucide/svelte";
  import { pinches } from "../../lib/touch";

  let { url, page, count, onpage, onplace, over, tools }: {
    url: string; page: number; count: number; onpage: (page: number) => void;
    onplace?: (at: { x: number; y: number }) => void; over?: Snippet; tools?: Snippet;
  } = $props();

  let zoom = $state(1);
  let box: HTMLDivElement | undefined = $state();
  let sheet: HTMLDivElement | undefined = $state();
  $effect(() => { if (box) return pinches(box, () => sheet, { get: () => zoom, set: (to) => (zoom = to) }); });

  function place(e: MouseEvent) {
    if (!onplace || !sheet) return;
    const r = sheet.getBoundingClientRect();
    onplace({ x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height });
  }
  /** Bring what is marked on the page into sight. */
  export function showMark() { sheet?.querySelector("[data-mark]")?.scrollIntoView?.({ block: "center", inline: "nearest" }); }
</script>

<section class="pane" data-scan>
  <div class="head">
    <span class="eyebrow">Scan</span>
    <span class="pager">
      <button class="btn ghost" disabled={zoom <= 1} onclick={() => (zoom = Math.max(1, zoom - 0.5))} title="Smaller" aria-label="Scan smaller"><ZoomOut size={16} strokeWidth={1.5} /></button>
      <button class="btn ghost" disabled={zoom >= 4} onclick={() => (zoom = Math.min(4, zoom + 0.5))} title="Larger" aria-label="Scan larger"><ZoomIn size={16} strokeWidth={1.5} /></button>
      <button class="btn ghost" disabled={page <= 1} onclick={() => onpage(page - 1)} title="Previous page" aria-label="Previous page of the scan"><ChevronLeft size={16} strokeWidth={1.5} /></button>
      <span class="figure">{page} of {count}</span>
      <button class="btn ghost" disabled={page >= count} onclick={() => onpage(page + 1)} title="Next page" aria-label="Next page of the scan"><ChevronRight size={16} strokeWidth={1.5} /></button>
      {@render tools?.()}
    </span>
  </div>
  <div class="box" bind:this={box}>
    {#if url}
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
      <div class="sheet" class:taps={!!onplace} bind:this={sheet} style:width={`${zoom * 100}%`} onclick={place}>
        <img src={url} alt={`Scan, page ${page}`} draggable="false" />
        {@render over?.()}
      </div>
    {/if}
  </div>
</section>

<style>
  .pane { display: flex; flex-direction: column; min-width: 0; min-height: 0; background: var(--chrome); }
  .head { flex: none; min-height: 44px; display: flex; align-items: center; justify-content: space-between; padding: 4px var(--s3); border-bottom: 1px solid var(--line); }
  .pager { display: flex; align-items: center; gap: 2px; color: var(--text-muted); }
  .pager .btn { height: 36px; min-width: 36px; padding: 0 8px; justify-content: center; }
  /* The scan is content, not chrome: paper-white in both themes. */
  .box { flex: 1; min-height: 0; overflow: auto; background: #ffffff; touch-action: pan-x pan-y; overscroll-behavior: contain; }
  .sheet { position: relative; }
  .sheet.taps { cursor: crosshair; }
  .sheet img { display: block; width: 100%; height: auto; }
</style>
