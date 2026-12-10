<script lang="ts">
  // One excerpt of the reading, engraved: content, so paper-white in both
  // themes like the original, and the paper the size of the music, never a
  // strip of white either side of a short bar (the owner, 2026-12-10: "it
  // should be cropped nicely around the bar").  As tall as `most` at most; a
  // wide excerpt is made narrower to fit, never cut.
  import { musicRatio } from "../lib/choices";

  let { svg, most = 124 }: { svg: string; most?: number } = $props();
  const ratio = $derived(musicRatio(svg));
</script>

<span class="music" class:free={ratio === null} style:--ar={ratio ?? undefined} style:--most={`${most}px`}>{@html svg}</span>

<style>
  /* (the padding is inside the width: 8 px across, 4 px down) */
  .music { display: block; box-sizing: border-box; width: min(100%, calc(var(--most) * var(--ar) + 8px)); margin: 0 auto;
    background: #ffffff; border-radius: var(--r-ctl); padding: 2px 4px; overflow: hidden; }
  .music :global(svg) { display: block; width: 100%; height: auto; color: #000; }
  /* No shape known: the width of its place, its height held. */
  .music.free { width: 100%; }
  .music.free :global(svg) { max-height: var(--most); }
  .music :global(g.differs) { fill: var(--differs, oklch(0.56 0.22 350)); color: var(--differs, oklch(0.56 0.22 350)); }
</style>
