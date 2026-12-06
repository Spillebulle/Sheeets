<script lang="ts">
  // A page of the reading as it is played from: the viewer's own pictures at
  // the viewer's size on the viewer's paper, so with no network too.  Over it,
  // a colour on the bars something is said about and an outline on the one
  // chosen.  A tap says which bar it fell on.
  import { tick, untrack } from "svelte";
  import { ChevronLeft, ChevronRight, ZoomIn, ZoomOut } from "@lucide/svelte";
  import { api } from "../../lib/client.svelte";
  import { anchorAt, barRect, firstBarOn, pageOfBar, spansOf, type PageIndex } from "../../lib/marks";
  import { indexPath, picture, remembered, type Picture } from "../../lib/pages";
  import { inForce, NOTHING, paperWidth, placeOf, printOf, surroundOf, type AllPrefs } from "../../lib/prefs";
  import { loadPrefs } from "../../lib/prefstore";
  import { pinches } from "../../lib/touch";
  import { loadBookmark, saveBookmark } from "../../lib/viewer";

  export type Tone = "good" | "critical" | "unclear" | "doubt" | null;
  /** A page the server drew (`drawn`: how, so a page drawn better now has
   *  another address).  Play no longer asks for these (Task 9); Check's own
   *  reading does until Task 14 puts the live drawing here too. */
  function scorePath(version: string, print: string, page: number, drawn = ""): string {
    const [profile, query] = print.split("?");
    const asked = [query, drawn && `drawn=${drawn}`].filter(Boolean).join("&");
    return `/api/versions/${version}/view/${profile}/${page}.svg${asked ? `?${asked}` : ""}`;
  }
  /** The bars drawn as one: a multi-bar rest is several. */
  export type Span = { first: number; last: number };

  let { pieceId, versionId, look, chosen = null, ontap, onerror }: {
    pieceId: string; versionId: string;
    look: (bars: Span) => { tone: Tone; noted?: boolean };
    chosen?: number | null;
    ontap?: (bars: Span, staff: number) => void; onerror: (said: string) => void;
  } = $props();

  let prefs = $state.raw<AllPrefs | null>(null);
  let size = $state.raw({ width: innerWidth, height: innerHeight });
  let room = $state(0);
  let zoom = $state(1);
  let box: HTMLDivElement | undefined = $state();
  let paper: HTMLDivElement | undefined = $state();
  // What is on the screen; the page before stays until the next one is here.
  let shown = $state.raw<{ version: string; print: string; index: PageIndex; page: number; pic: Picture } | null>(null);

  const values = $derived(inForce(prefs ?? NOTHING, null, pieceId).values);
  const print = $derived(printOf(values, placeOf(values, size.width, size.height)));
  const aspect = $derived(shown?.pic.aspect ?? 1.414);
  const w = $derived(Math.floor(paperWidth(values, aspect, size, room) * zoom));

  loadPrefs(api).then((found) => (prefs = found), () => (prefs = NOTHING));

  function resized() { if (innerWidth !== size.width) size = { width: innerWidth, height: innerHeight }; }

  let asked = 0;
  async function open(index: PageIndex, version: string, as: string, page: number): Promise<void> {
    const mine = ++asked;
    const at = Math.min(Math.max(page, 1), index.pages);
    const path = (p: number) => scorePath(version, as, p, index.drawn);
    try {
      const pic = await picture(api, path(at));
      if (mine !== asked) return;
      shown = { version, print: as, index, page: at, pic };
      for (const near of [at + 1, at - 1]) if (near >= 1 && near <= index.pages) picture(api, path(near)).catch(() => {});
    } catch (e) { if (mine === asked) onerror((e as Error).message); }
  }

  $effect(() => {
    if (!prefs) return;
    const version = versionId, as = print;
    untrack(async () => {
      const mine = ++asked;
      try {
        const index = await remembered<PageIndex>(api, indexPath(version, as));
        if (mine !== asked) return;
        const left = loadBookmark(pieceId);
        const bar = chosen ?? (shown ? firstBarOn(shown.index, shown.page) : left?.surface === "score" ? left.bar : null);
        await open(index, version, as, bar === null ? 1 : pageOfBar(index, bar) ?? 1);
        if (chosen !== null) await show(chosen);
      } catch (e) { if (mine === asked) onerror((e as Error).message); }
    });
  });

  $effect(() => { const bar = chosen; if (bar !== null) untrack(() => { show(bar); }); });
  $effect(() => { if (box) return pinches(box, () => paper, { get: () => zoom, set: (to) => (zoom = to) }); });

  function keep(bar: number | null) {
    if (shown) saveBookmark(pieceId, { surface: "score", page: shown.page, bar, hidden: loadBookmark(pieceId)?.hidden ?? [] });
  }
  async function turn(by: number) {
    if (!shown) return;
    await open(shown.index, shown.version, shown.print, shown.page + by);
    box?.scrollTo({ top: 0 });
    if (shown) keep(firstBarOn(shown.index, shown.page));
  }

  /** Turn to a bar and bring it into sight. */
  export async function show(bar: number): Promise<void> {
    if (!shown) return;
    const page = pageOfBar(shown.index, bar);
    if (page === null) return;
    if (page !== shown.page) await open(shown.index, shown.version, shown.print, page);
    keep(bar);
    await tick();
    const span = spans.find((s) => s.first <= bar && bar <= s.last), rect = span && barRect(shown.index, span.first);
    if (!rect || !box || !paper) return;
    const r = paper.getBoundingClientRect(), b = box.getBoundingClientRect(), pad = 0.05 * r.width;
    const top = r.top - b.top + rect.y0 * r.width - pad, bottom = r.top - b.top + rect.y1 * r.width + pad;
    if (top < 0) box.scrollTop += top; else if (bottom > box.clientHeight) box.scrollTop += Math.min(top, bottom - box.clientHeight);
    const left = r.left - b.left + rect.x0 * r.width, right = r.left - b.left + rect.x1 * r.width;
    if (left < 0) box.scrollLeft += left - 20; else if (right > box.clientWidth) box.scrollLeft += right - box.clientWidth + 20;
  }

  const spans = $derived(shown ? spansOf(shown.index, shown.page) : []);
  const marks = $derived(shown ? spans.map((span) => {
    const rect = barRect(shown!.index, span.first)!, unit = shown!.index.unit;
    return { span, ...look(span), on: chosen !== null && span.first <= chosen && chosen <= span.last,
      x: rect.x0, y: rect.y0 - unit * 0.45, w: rect.x1 - rect.x0, h: rect.y1 - rect.y0 + unit * 0.9 };
  }) : []);

  function tap(e: MouseEvent) {
    if (!shown || !paper || !ontap) return;
    const r = paper.getBoundingClientRect();
    const at = anchorAt({ surface: "score", version: shown.version, index: shown.index, maps: {} }, shown.page, (e.clientX - r.left) / r.width, (e.clientY - r.top) / r.width);
    if (at?.surface !== "score") return;
    const span = spans.find((s) => s.first === at.measure);
    if (span) ontap(span, at.staff);
  }
</script>

<svelte:window onresize={resized} />

<div class="reading" bind:clientWidth={room} style:background={surroundOf(values) ?? "var(--backdrop)"} data-reading data-page={shown?.page ?? 0} data-pages={shown?.index.pages ?? 0} data-version={shown?.version ?? ""}>
  <div class="scroll" bind:this={box}>
    {#if shown}
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
      <div class="paper {values.paper}" class:taps={!!ontap} bind:this={paper} style:width={`${w}px`} style:height={`${Math.round(w * aspect)}px`} onclick={tap}>
        <img src={shown.pic.image.src} alt={`Page ${shown.page} of the reading`} draggable="false" />
        <svg viewBox={`0 0 1 ${aspect}`} aria-hidden="true">
          {#each marks as m (m.span.first)}
            <rect class={`bar ${m.tone ?? ""}`} class:noted={m.noted} class:on={m.on} data-bar={m.span.first} data-upto={m.span.last} data-tone={m.tone ?? ""}
              x={m.x} y={m.y} width={m.w} height={m.h} rx="0.004" />
          {/each}
        </svg>
      </div>
    {:else}<p class="gate">Opening…</p>{/if}
  </div>
  {#if shown}
    <div class="pages">
      <button disabled={shown.page <= 1} onclick={() => turn(-1)} title="Previous page" aria-label="Previous page"><ChevronLeft size={20} strokeWidth={1.75} /></button>
      <span class="figure">{shown.page} of {shown.index.pages}</span>
      <button disabled={shown.page >= shown.index.pages} onclick={() => turn(1)} title="Next page" aria-label="Next page"><ChevronRight size={20} strokeWidth={1.75} /></button>
      <button disabled={zoom <= 1} onclick={() => (zoom = Math.max(1, zoom - 0.25))} title="Smaller" aria-label="Page smaller"><ZoomOut size={18} strokeWidth={1.75} /></button>
      <button disabled={zoom >= 4} onclick={() => (zoom = Math.min(4, zoom + 0.25))} title="Larger" aria-label="Page larger"><ZoomIn size={18} strokeWidth={1.75} /></button>
    </div>
  {/if}
</div>

<style>
  .reading { position: relative; flex: 1; min-width: 0; min-height: 0; }
  .scroll { position: absolute; inset: 0; overflow: auto; display: grid; justify-content: safe center; align-content: start; touch-action: pan-x pan-y; overscroll-behavior: contain; }
  .paper { position: relative; background: #FFFFFF; box-shadow: 0 1px 8px rgba(0, 0, 0, .35); margin-bottom: 70px; user-select: none; -webkit-user-select: none; }
  .paper.warm { background: #F4ECD8; }
  .paper.night { background: #0E0F12; box-shadow: 0 0 0 1px rgba(255, 255, 255, .08); }
  .paper.taps { cursor: pointer; }
  .paper img { display: block; width: 100%; height: 100%; }
  .night img { filter: invert(1) hue-rotate(180deg); }
  .paper svg { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
  .bar { fill: transparent; stroke: none; vector-effect: non-scaling-stroke; }
  .good { fill: var(--good); fill-opacity: .2; }
  .critical { fill: var(--critical); fill-opacity: .24; }
  .unclear { fill: #6b7280; fill-opacity: .26; }
  .doubt { fill: oklch(0.693 0.096 38 / .12); stroke: oklch(0.6 0.12 38); stroke-width: 1px; stroke-dasharray: 5 4; }
  .noted { stroke: #4b5563; stroke-width: 1.5px; stroke-dasharray: 6 4; }
  .on { stroke: var(--accent); stroke-width: 2.5px; stroke-dasharray: none; }
  .bar.on:not(.good, .critical, .unclear) { fill: var(--accent); fill-opacity: .13; }
  .gate { margin: 0; height: 60vh; display: grid; place-content: center; color: var(--text-muted); }
  .pages { position: absolute; right: 14px; bottom: 12px; z-index: 9; display: flex; align-items: center; gap: 2px; padding: 3px 5px; border-radius: 999px;
    background: var(--popover); border: 1px solid var(--line-popover); box-shadow: var(--shadow-float); color: var(--text-muted); }
  .pages button { width: 40px; height: 40px; padding: 0; border: 0; border-radius: var(--r-tool); background: transparent; color: var(--text); display: grid; place-content: center; cursor: pointer; }
  .pages button:hover:not(:disabled) { background: var(--control-hover); }
  .pages button:disabled { opacity: .35; cursor: not-allowed; }
</style>
