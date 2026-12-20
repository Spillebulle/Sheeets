<script lang="ts">
  // A keyboard on the screen: as many fingers as the screen takes, each key
  // as hard as the finger is far down it, and a finger slid along the keys
  // plays each one it reaches.  It scrolls sideways inside its own strip,
  // never the page; the strip opens on the middle of what the instrument
  // reaches.
  import { layout, velocityAt } from "../../lib/playkeys";
  import { noteName } from "../../lib/midi";

  let { low, high, reach = null, down, onpress, onrelease }: {
    low: number; high: number;
    /** The keys that play, or null: all; the others are drawn greyed and play nothing. */
    reach?: [number, number] | null;
    /** The notes sounding now, from anywhere (a MIDI keyboard too). */
    down: ReadonlySet<number>;
    onpress: (id: number, note: number, velocity: number) => void;
    onrelease: (id: number) => void;
  } = $props();

  const keys = $derived(layout(low, high));
  const whites = $derived(keys.filter((k) => !k.black).length);
  let strip: HTMLDivElement | undefined = $state();
  let seen = $state(0);
  // more keys than fit: a finger on the keys plays, so these move along them
  const wide = $derived(!!strip && seen > 0 && seen < strip.scrollWidth - 2);
  function slide(by: number) {
    const w = strip!.scrollWidth / whites;
    strip!.scrollBy({ left: by * 7 * w, behavior: "smooth" });
  }
  // which note each finger is on
  const fingers = new Map<number, number>();

  $effect(() => {
    void low; void high;
    if (!strip) return;
    // the middle of the range in sight
    strip.scrollLeft = (strip.scrollWidth - strip.clientWidth) / 2;
  });

  function noteAt(x: number, y: number): { note: number; velocity: number } | null {
    const el = document.elementFromPoint(x, y)?.closest<HTMLElement>("[data-note]");
    if (!el || !strip?.contains(el) || el.dataset.out !== undefined) return null;
    const box = el.getBoundingClientRect();
    return { note: Number(el.dataset.note), velocity: velocityAt((y - box.top) / box.height) };
  }

  function press(e: PointerEvent) {
    if (e.button > 0) return;
    const at = noteAt(e.clientX, e.clientY);
    if (!at) return;
    e.preventDefault();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    fingers.set(e.pointerId, at.note);
    onpress(2000 + e.pointerId, at.note, at.velocity);
  }
  function move(e: PointerEvent) {
    const was = fingers.get(e.pointerId);
    if (was === undefined) return;
    const at = noteAt(e.clientX, e.clientY);
    if (!at || at.note === was) return;
    onrelease(2000 + e.pointerId);
    fingers.set(e.pointerId, at.note);
    onpress(2000 + e.pointerId, at.note, at.velocity);
  }
  function lift(e: PointerEvent) {
    if (!fingers.has(e.pointerId)) return;
    fingers.delete(e.pointerId);
    onrelease(2000 + e.pointerId);
  }
</script>

{#if wide}
  <div class="ends">
    <button class="btn ghost" type="button" onclick={() => slide(-1)}>Lower keys</button>
    <button class="btn ghost" type="button" onclick={() => slide(1)}>Higher keys</button>
  </div>
{/if}
<div class="strip" bind:this={strip} bind:clientWidth={seen} data-keys>
  <div class="keys" style:--whites={whites} role="group" aria-label="Keyboard"
    onpointerdown={press} onpointermove={move} onpointerup={lift} onpointercancel={lift} onlostpointercapture={lift}>
    {#each keys as k (k.note)}
      {@const out = !!reach && (k.note < reach[0] || k.note > reach[1])}
      <div class="key" class:black={k.black} class:on={down.has(k.note)} class:out style:--at={k.at} data-note={k.note} data-out={out ? "" : undefined}
        aria-label={out ? `${noteName(k.note)}, out of range` : noteName(k.note)} aria-disabled={out || undefined}>
        {#if !k.black && k.note % 12 === 0}<span class="name">{noteName(k.note)}</span>{/if}
      </div>
    {/each}
  </div>
</div>

<style>
  .ends { display: flex; justify-content: space-between; margin-bottom: var(--s1); }
  .strip { overflow-x: auto; overflow-y: hidden; border: 1px solid var(--line); border-radius: var(--r-card); background: var(--chrome);
    overscroll-behavior-x: contain; scrollbar-width: thin; }
  .keys { --w: 34px; position: relative; height: 180px; width: calc(var(--whites) * var(--w)); touch-action: pan-x; user-select: none; -webkit-user-select: none; }
  :global(html.tablet) .keys { --w: 44px; height: 220px; touch-action: none; }
  @media (max-width: 599px) { .keys { --w: 30px; height: 150px; } }
  /* A keyboard is drawn as one, in either theme: white and black keys, as the
     music is drawn on white paper whatever the theme (Music.svelte, Page.svelte). */
  .key { position: absolute; top: 0; left: calc(var(--at) * var(--w)); width: var(--w); height: 100%;
    background: #FFFFFF; border: 1px solid var(--line); border-radius: 0 0 var(--r-tight) var(--r-tight); }
  .key.black { width: calc(var(--w) * 0.6); height: 60%; background: #1C1D21; border-color: #1C1D21; z-index: 1; }
  .key.on { background: color-mix(in oklab, var(--accent) 35%, #FFFFFF); }
  /* past what the instrument has: there, and plays nothing */
  .key.out { background: #D9DADD; }
  .key.black.out { background: #6B6E76; border-color: #6B6E76; }
  .key.black.on { background: var(--accent); border-color: var(--accent); }
  .name { position: absolute; bottom: 6px; left: 0; right: 0; text-align: center; font: var(--text-tiny) var(--font-figure); color: #6B6E76; pointer-events: none; }
</style>
