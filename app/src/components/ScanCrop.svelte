<script lang="ts">
  // One bar of the scan: the page picture shown through a frame the size of
  // the bar's box.  The page is content, so the frame is paper in both themes.
  import { cropStyle, type Box } from "../lib/choices";

  let { url, box, label = "The bar on the page", tall = false }: {
    url: string; box: Box; label?: string; tall?: boolean;
  } = $props();

  let ratio = $state(0.707);     // the page's width over its height, until the picture says
  const shape = $derived(cropStyle(box, ratio));

  function measured(event: Event) {
    const img = event.currentTarget as HTMLImageElement;
    if (img.naturalWidth && img.naturalHeight) ratio = img.naturalWidth / img.naturalHeight;
  }
</script>

<!-- The frame keeps the box's shape; a tall box is made narrower, never cut. -->
<div class="crop" class:tall style:aspect-ratio={shape.aspect} style:--shape={shape.shape} role="img" aria-label={label}>
  {#if url}
    <img src={url} alt="" onload={measured} style:width={shape.width} style:left={shape.left} style:top={shape.top} />
  {/if}
</div>

<style>
  .crop {
    --most: 180px;
    position: relative; overflow: hidden; width: 100%; max-width: calc(var(--most) * var(--shape));
    margin: 0 auto; background: #ffffff; border: 1px solid var(--line); border-radius: var(--r-ctl);
  }
  .crop.tall { --most: min(34vh, 360px); }
  .crop img { position: absolute; height: auto; max-width: none; display: block; }
</style>
