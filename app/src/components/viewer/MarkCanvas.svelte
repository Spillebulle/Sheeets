<script lang="ts">
  // A page's markings as pictures (`lib/markcanvas.ts`): one canvas for the
  // highlighter, blended with the page as `MarkArt`'s strokes are, one for the
  // rest.  Laid over the page as the `.marks` overlay is, and as large.
  //
  // While the page is drawn on too: a marking put on is painted on top, and
  // where one is taken off, moved or hidden only that place is painted again
  // (`changed`).  (Until 2026-12-22 a tool in hand made every marking an SVG
  // element instead, on every page in reach: a frame of 1,020 ms at x6.)
  //
  // Many markings new to the page (a piece opening, its bars only just
  // measured) and those of a page waiting for its turn (`waiting`) are painted
  // a few at a time (`inSlices`), so that a press never waits for all of them.
  import { untrack } from "svelte";
  import { changed, isHighlight, markSteps, type Change, type Fonts, type Pass } from "../../lib/markcanvas";
  import { inSlices } from "../../lib/quiet";
  import type { Placed } from "../../lib/marks";
  import type { Paper } from "../../lib/viewer";

  let { items, width, height, night = false, paper, hide = null, K = 1000, aspect, waiting = false }:
    { items: Placed[]; width: number; height: number; night?: boolean; paper?: Paper; hide?: Set<string> | null; K?: number; aspect: number;
      waiting?: boolean } = $props();

  /** As few as this are painted at once: less than putting it off costs. */
  const FEW = 12;
  /** How long after a press a waiting page's go on: before the next turn of somebody turning four pages a second (at 400 ms
   *  each such page came with its markings about 70 ms after its music, 2026-12-22). */
  const SOON = 130;
  let box: HTMLDivElement | undefined = $state();
  /** Said on the page for `tools/turn-rate.mjs`: its markings are all there. */
  const whole = (on: boolean) => { if (box) box.dataset.whole = on ? "1" : "0"; };
  let ink: HTMLCanvasElement | undefined = $state(), glow: HTMLCanvasElement | undefined = $state();
  // Painted again once the fonts the words are set in have come.
  let fontsIn = $state(0);
  $effect(() => {
    const fonts = typeof document !== "undefined" ? document.fonts : undefined;
    if (!fonts) return;
    let gone = false;
    const again = () => { if (!gone) fontsIn++; };
    // (once the fonts are in, a page brought in by a turn is painted once, not twice)
    if (fonts.status !== "loaded") void fonts.ready.then(again);
    fonts.addEventListener?.("loadingdone", again);
    return () => { gone = true; fonts.removeEventListener?.("loadingdone", again); };
  });
  const highlights = $derived(items.some(isHighlight));
  // (taken out, a canvas keeps its 9 MB until the garbage is next collected, which an idle app does not do)
  $effect(() => { const all = [ink, glow]; return () => { for (const c of all) if (c && !c.isConnected) c.width = c.height = 0; }; });
  const shown = $derived(hide?.size ? items.filter((p) => !hide!.has(p.m.id)) : items);

  /** What the canvases hold, whole: how it was painted, and what. */
  let held: { how: string; items: Placed[]; glow: HTMLCanvasElement | undefined } | null = null;

  function* paint(canvas: HTMLCanvasElement | undefined, pass: Pass, all: Placed[], only: Change | null) {
    if (!canvas || !width || !height) return;
    const k = devicePixelRatio || 1, cw = Math.round(width * k), ch = Math.round(height * k);
    if (canvas.width !== cw || canvas.height !== ch) { canvas.width = cw; canvas.height = ch; }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const at = { K, sx: cw / K, sy: ch / (K * aspect), night, paper, pass, fonts: fontsNow() };
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    if (only?.over) {
      const r = only.over, x = Math.floor(r.x0 * cw), y = Math.floor(r.y0 * K * at.sy), x1 = Math.ceil(r.x1 * cw), y1 = Math.ceil(r.y1 * K * at.sy);
      ctx.save();
      ctx.beginPath();
      ctx.rect(x, y, x1 - x, y1 - y);
      ctx.clip();
      ctx.clearRect(x, y, x1 - x, y1 - y);
    } else if (!only) ctx.clearRect(0, 0, cw, ch);
    yield* markSteps(ctx, only ? only.items : all, at);
    if (only?.over) ctx.restore();
  }
  $effect(() => {
    // (what the steps read is read here: they run after the effect)
    const how = [fontsIn, width, height, night, paper, K, aspect, typeof devicePixelRatio === "number" ? devicePixelRatio : 1].join(), all = shown;
    const canvases = [ink, highlights ? glow : undefined] as const;
    return untrack(() => {
      if (!canvases[0]) return;
      const only = held && held.how === how && held.glow === canvases[1] ? changed(held.items, all) : null;
      if (only && !only.items.length && !only.over) { held = { how, items: all, glow: canvases[1] }; return; }
      const now = !waiting && (only ? only.items.length <= 4 * FEW : all.length <= FEW);
      held = null;
      const steps = (function* () {
        yield* paint(canvases[0], "ink", all, now ? only : null);
        yield* paint(canvases[1], "highlight", all, now ? only : null);
        held = { how, items: all, glow: canvases[1] };
        whole(true);
      })();
      if (!only) whole(false);
      if (now) { for (const _ of steps) { /* now */ } return; }
      const run = inSlices(steps, { quiet: () => (waiting ? SOON : -1) });
      return () => run.stop();
    });
  });
</script>

<script lang="ts" module>
  // The interface's font, asked once: asking lays out what has changed since (17 ms at x6).
  let ui = "";
  function fontsNow(): Fonts {
    ui ||= getComputedStyle(document.documentElement).getPropertyValue("--font-ui").trim();
    return { ui: ui || "sans-serif" };
  }
</script>

<!-- (`marks`: what hides the markings' overlay hides this too, as Check does: PageStack) -->
<div class="drawn marks" aria-hidden="true" bind:this={box}>
  {#if highlights}<canvas class="glow" class:night bind:this={glow}></canvas>{/if}
  <canvas bind:this={ink}></canvas>
</div>

<style>
  .drawn { position: absolute; inset: 0; pointer-events: none; }
  canvas { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
  .glow { mix-blend-mode: multiply; }
  .glow.night { mix-blend-mode: screen; }
</style>
