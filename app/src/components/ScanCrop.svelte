<script lang="ts">
  // One part of the scan: the page picture shown through a frame the size of
  // its box, and the very words in question outlined where there are any.
  // The page is content, so the frame is paper in both themes.
  import { cropStyle, wholePage, within, type Box } from "../lib/choices";

  let { url, box, mark = null, label = "The bar on the original", tall = false, low = false }: {
    url: string; box: Box; mark?: Box | null; label?: string; tall?: boolean;
    /** Lower: readings to choose between stand under it, and every answer is to stay in sight. */
    low?: boolean;
  } = $props();

  let ratio = $state(0.707);     // the page's width over its height, until the picture says
  const shape = $derived(cropStyle(box, ratio));
  const at = $derived(mark ? within(mark, box).map((v) => `${(v * 100).toFixed(3)}%`) : null);
  const size = $derived(mark ? within(mark, box) : null);

  function measured(event: Event) {
    const img = event.currentTarget as HTMLImageElement;
    if (img.naturalWidth && img.naturalHeight) ratio = img.naturalWidth / img.naturalHeight;
  }
</script>

<!-- The frame keeps the box's shape; a tall box is made narrower, never cut. -->
<div class="crop" class:tall class:low class:page={wholePage(box)} style:aspect-ratio={shape.aspect} style:--shape={shape.shape} role="img" aria-label={label}>
  {#if url}
    <img src={url} alt="" onload={measured} style:width={shape.width} style:left={shape.left} style:top={shape.top} />
    {#if at && size}
      <i class="mark" style:left={at[0]} style:top={at[1]} style:width={`${((size[2] - size[0]) * 100).toFixed(3)}%`} style:height={`${((size[3] - size[1]) * 100).toFixed(3)}%`}></i>
    {/if}
  {/if}
</div>

<style>
  /* An outline, not a border: a border is inside the shape, and everything
     placed by it would sit a hundredth of the page too high. */
  .crop {
    --most: 180px;
    position: relative; overflow: hidden; width: 100%; max-width: calc(var(--most) * var(--shape));
    margin: 0 auto; background: #ffffff; outline: 1px solid var(--line); border-radius: var(--r-ctl);
  }
  .crop.tall { --most: min(34vh, 360px); }
  /* (at 1440 x 900 and 800 x 1280 "Reading is wrong" under two readings is then in sight) */
  .crop.low { --most: 130px; }
  .crop.page { --most: min(56vh, 520px); }
  .crop.page.tall { --most: min(70vh, 900px); }
  .mark { position: absolute; border: 2px solid var(--accent); border-radius: 3px; margin: -4px; padding: 2px; box-sizing: content-box; pointer-events: none; }
  .crop img { position: absolute; height: auto; max-width: none; display: block; }
</style>
