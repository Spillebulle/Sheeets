<script lang="ts">
  // A page's markings as pictures (`lib/markcanvas.ts`): one canvas for the
  // highlighter, blended with the page as `MarkArt`'s strokes are, one for the
  // rest.  Laid over the page as the `.marks` overlay is, and as large.
  import { isHighlight, paintMarks, type Fonts, type Pass } from "../../lib/markcanvas";
  import type { Placed } from "../../lib/marks";
  import type { Paper } from "../../lib/viewer";

  let { items, night = false, paper, hide = null, K = 1000, aspect }:
    { items: Placed[]; night?: boolean; paper?: Paper; hide?: Set<string> | null; K?: number; aspect: number } = $props();

  let box: HTMLDivElement | undefined = $state();
  let w = $state(0), h = $state(0);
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

  function fontsNow(): Fonts {
    const ui = getComputedStyle(box ?? document.documentElement).getPropertyValue("--font-ui").trim();
    return { ui: ui || "sans-serif" };
  }
  function paint(canvas: HTMLCanvasElement | undefined, pass: Pass) {
    if (!canvas || !w || !h) return;
    const k = devicePixelRatio || 1, cw = Math.round(w * k), ch = Math.round(h * k);
    if (canvas.width !== cw || canvas.height !== ch) { canvas.width = cw; canvas.height = ch; }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, cw, ch);
    paintMarks(ctx, items, { K, sx: cw / K, sy: ch / (K * aspect), night, paper, pass, hide, fonts: fontsNow() });
  }
  $effect(() => {
    void fontsIn;
    paint(ink, "ink");
    if (highlights) paint(glow, "highlight");
  });
</script>

<!-- (`marks`: what hides the markings' overlay hides this too, as Check does: PageStack) -->
<div class="drawn marks" bind:this={box} bind:clientWidth={w} bind:clientHeight={h} aria-hidden="true">
  {#if highlights}<canvas class="glow" class:night bind:this={glow}></canvas>{/if}
  <canvas bind:this={ink}></canvas>
</div>

<style>
  .drawn { position: absolute; inset: 0; pointer-events: none; }
  canvas { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
  .glow { mix-blend-mode: multiply; }
  .glow.night { mix-blend-mode: screen; }
</style>
