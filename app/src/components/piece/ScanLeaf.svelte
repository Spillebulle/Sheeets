<script lang="ts">
  // A page of the original on the stand: its picture drawn once into a canvas at the size
  // it is shown, and the markings over it.  A page waiting to be turned to is
  // drawn already, so the turn itself only shows it.
  import type { Placed, Rect } from "../../lib/marks";
  import { canvasSize, type Live, type Picked, type Picture } from "../../lib/pages";
  import type { Paper } from "../../lib/viewer";
  import MarkArt from "../viewer/MarkArt.svelte";
  import MarkCanvas from "../viewer/MarkCanvas.svelte";

  let { leaf, picture, problem = "", width, height, paper, items, hide = null, ghost = [], live = null,
        picked = null, doubts = [], heard = null, wait = 0, closer = 1, still = false }:
    { leaf: number; picture: Picture | null; problem?: string; width: number; height: number; paper: Paper;
      items: Placed[]; hide?: Set<string> | null; ghost?: Placed[]; live?: Live | null; picked?: Picked | null;
      doubts?: Rect[]; heard?: Rect | null; wait?: number;
      /** How many times larger than its size the page is shown: it is drawn that much finer. */
      closer?: number;
      /** The markings are one picture (`MarkCanvas`), not SVG laid out sharp. */
      still?: boolean } = $props();

  const K = 1000;
  let canvas: HTMLCanvasElement | undefined = $state();
  let drawnFor = "";
  let timer: ReturnType<typeof setTimeout> | undefined;

  function draw(image: HTMLImageElement, w: number, h: number, z: number) {
    if (!canvas || w <= 0 || h <= 0) return;
    const size = canvasSize(w * z, h * z, window.devicePixelRatio);
    canvas.width = size.width;
    canvas.height = size.height;
    const context = canvas.getContext("2d");
    if (!context) return;
    context.imageSmoothingQuality = "high";
    context.drawImage(image, 0, 0, size.width, size.height);
    drawnFor = `${image.src}/${w}/${h}/${z}`;
    canvas.parentElement?.removeAttribute("data-bare");         // (what is written on it is not seen before it)
  }

  $effect(() => {
    const image = picture?.image, w = width, h = height, later = wait, z = closer;
    if (!image || !canvas) return;
    if (drawnFor === `${image.src}/${w}/${h}/${z}`) return;
    clearTimeout(timer);
    const fresh = !drawnFor || !drawnFor.startsWith(image.src + "/");
    // The page on show is drawn at once.  A page waiting to be turned to
    // is drawn in a turn of its own (`wait` ms from now), so that a pedal
    // pressed meanwhile is heard between two pages being drawn and not
    // after all of them.  While the screen is being resized, a page is
    // drawn again once the size has settled.
    if (fresh && later <= 0) draw(image, w, h, z);
    else timer = setTimeout(() => draw(image, w, h, z), fresh ? later : 140);
    return () => clearTimeout(timer);
  });

  // Its markings too are a turn's work when there are many: the page after
  // the next one is made in the same task as the turn, and twenty pen strokes
  // are twenty outlines to work out.  So a page that is only waiting gets them
  // once the turned page has been shown, and at once if it is turned to first.
  let marked = $state(false);
  $effect(() => {
    if (marked) return;
    if (wait <= 0) { marked = true; return; }
    let later: ReturnType<typeof setTimeout> | undefined;
    const frame = requestAnimationFrame(() => { later = setTimeout(() => (marked = true), wait); });
    return () => { cancelAnimationFrame(frame); clearTimeout(later); };
  });

  const aspect = $derived(width > 0 ? height / width : 1.414);
  const night = $derived(paper === "night");
  // (held closer, a picture of the markings would be stretched with the page)
  const markPicture = $derived(still && closer <= 1 && items.length > 0);
  const handle = $derived(width > 0 ? (11 / (width * closer)) * K : 10);
</script>

<div class="paper {paper}" data-leaf={leaf} data-bare data-unmarked={picture && items.length && !marked && wait > 0 ? "" : undefined} style:width={`${width}px`} style:height={`${height}px`}>
  <canvas bind:this={canvas} aria-hidden="true"></canvas>
  {#if !picture}
    <p class="wait" class:error={!!problem}>{problem || "Fetching this page…"}</p>
  {/if}
  {#if markPicture && (marked || wait <= 0)}<MarkCanvas {items} {night} {paper} {K} {aspect} {hide} {width} {height} waiting={wait > 0} />{/if}
  <svg class="marks" viewBox={`0 0 ${K} ${K * aspect}`} preserveAspectRatio="none" aria-hidden="true">
    {#each doubts as r}
      <rect class="doubt" x={r.x0 * K} y={r.y0 * K - 6} width={(r.x1 - r.x0) * K} height={(r.y1 - r.y0) * K + 12} rx="3" />
    {/each}
    {#if heard}<rect class="heard" data-heard x={heard.x0 * K} y={heard.y0 * K - 4} width={(heard.x1 - heard.x0) * K} height={(heard.y1 - heard.y0) * K + 8} rx="4" />{/if}
    {#if !markPicture && (marked || wait <= 0)}<MarkArt {items} {night} {paper} {hide} {K} />{/if}
    {#if ghost.length}<MarkArt items={ghost} {night} {paper} {K} faint />{/if}
    {#if live}
      <path class:highlighter={live.highlighter} class:night d={live.d} fill={live.fill ? live.colour : "none"}
        stroke={live.fill ? "none" : live.colour} stroke-width={live.width} stroke-linecap="round" stroke-linejoin="round" />
    {/if}
    {#if picked}
      <rect class="picked" x={picked.rect.x0 * K} y={picked.rect.y0 * K} width={(picked.rect.x1 - picked.rect.x0) * K}
        height={(picked.rect.y1 - picked.rect.y0) * K} rx="2" />
      {#each picked.handles as h}
        <circle class="handle" data-handle={h.kind} cx={h.x * K} cy={h.y * K} r={handle} />
      {/each}
    {/if}
  </svg>
</div>

<style>
  .paper { position: relative; flex: none; background: #FFFFFF; box-shadow: 0 1px 8px rgba(0, 0, 0, .35); overflow: hidden; }
  .paper.warm { background: #F4ECD8; }
  .paper.night { background: #0E0F12; box-shadow: 0 0 0 1px rgba(255, 255, 255, .08); }
  canvas { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
  .warm canvas { mix-blend-mode: multiply; }
  .night canvas { filter: invert(1) hue-rotate(180deg); mix-blend-mode: screen; }
  .marks { position: absolute; inset: 0; width: 100%; height: 100%; display: block; overflow: hidden; }
  [data-bare] > .marks { visibility: hidden; }
  .wait { position: absolute; inset: 0; margin: 0; display: grid; place-items: center; text-align: center; padding: 24px;
    color: #6B6E73; font-size: 15px; }
  .wait.error { color: #B3261E; }
  .doubt { fill: oklch(0.693 0.096 38 / .16); stroke: oklch(0.6 0.12 38); stroke-width: 1.5; stroke-dasharray: 5 4; vector-effect: non-scaling-stroke; }
  .heard { fill: var(--accent); opacity: .2; }
  .night .heard { opacity: .38; }
  .picked { fill: none; stroke: var(--accent); stroke-width: 1.5; stroke-dasharray: 5 4; vector-effect: non-scaling-stroke; }
  .handle { fill: #FFFFFF; stroke: var(--accent); stroke-width: 2.5; vector-effect: non-scaling-stroke; }
  .highlighter { opacity: 0.4; mix-blend-mode: multiply; }
  .highlighter.night { mix-blend-mode: screen; opacity: 0.45; }
</style>
