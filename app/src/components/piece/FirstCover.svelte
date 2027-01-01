<script lang="ts">
  // The first page of a piece over everything, from the frame of the press until
  // the piece's own screen shows it (`lib/piece/firstcover.svelte.ts`).  Laid beside
  // the screen as the finger lands, so that the press only moves it in.
  import MarkCanvas from "../viewer/MarkCanvas.svelte";
  import { emptyCanvas, putPicture } from "../../lib/piece/pictures";
  import type { Plan } from "../../lib/piece/firstlook";
  import { step } from "../../lib/timing";
  import type { Placed } from "../../lib/marks";

  let { plan, bitmaps, items, on }: { plan: Plan; bitmaps: ImageBitmap[]; items: Placed[][];
    /** `in`: seen; `caught`: no longer seen, a finger that came down on it is still down. */
    on: { state: "aside" | "in" | "caught"; laid: number } } = $props();
  const picture = (canvas: HTMLCanvasElement, bitmap: ImageBitmap) => {
    let here = true;
    void putPicture(canvas, bitmap, () => here).then(() => { on.laid += 1; step("first: laid"); }, () => {});
    return { destroy() { here = false; emptyCanvas(canvas); } };
  };
</script>

<div class="cover {on.state}" data-first-cover={on.state} aria-hidden="true">
  <div class="sheet" style:background={plan.surround}>
    {#each plan.pages as p, k (p.page)}
      <div class="paper {plan.paper}" class:scan={plan.surface === "scan"} style:left={`${p.left}px`} style:top={`${p.top}px`} style:width={`${p.width}px`} style:height={`${p.height}px`}>
        <canvas class="ink" use:picture={bitmaps[k]}></canvas>
        {#if items[k].length}<MarkCanvas items={items[k]} night={plan.paper === "night"} paper={plan.paper} aspect={p.aspect} waiting={on.state === "aside"} width={p.width} height={Math.round(p.width * p.aspect)} />{/if}
      </div>
    {/each}
  </div>
</div>

<style>
  /* (beside the screen while it waits, not invisible on top of it: that would take its presses) */
  .cover { position: fixed; inset: 0; z-index: 45; overflow: hidden; touch-action: none; }
  .aside { translate: 100vw 0; pointer-events: none; }
  .sheet { position: absolute; inset: 0; background: var(--backdrop); }
  .caught .sheet { translate: 100vw 0; }
  /* (a layer of its own as the stand's page is, or the paper's edge falls half a pixel beside) */
  .paper { position: absolute; will-change: transform; background: #FFFFFF; box-shadow: 0 1px 8px rgba(0, 0, 0, .35); overflow: hidden; }
  .paper.warm { background: #F4ECD8; }
  .paper.night { background: #0E0F12; box-shadow: 0 0 0 1px rgba(255, 255, 255, .08); }
  .ink { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
  .warm .ink { mix-blend-mode: multiply; }
  .night .ink { filter: invert(1) hue-rotate(180deg); }
  .night.scan .ink { mix-blend-mode: screen; }
</style>
