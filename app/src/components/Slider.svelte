<script lang="ts">
  // A setting that is a number in steps (house style 7.10): a 3 px rail with
  // the part up to the knob in the accent, a knob, and the figure beside it
  // from the caller.  `mark` is the built-in value: a tick under the rail
  // with its name, so the default can be found again by eye.
  //
  // Nothing is asked of the caller while the knob is moving: `onmove` says
  // the figure it is at (the readout and a preview follow it), and `onchange`
  // comes once it is let go.  A key sends a change for every press, so a
  // change that is not from a pointer waits until the keys have stopped; this
  // is what keeps a print being drawn once, not once a step.
  let { value, min, max, step = 1, mark, markWord = "Built-in", format = String, labelledby, onmove, onchange, wait = 350 }: {
    value: number; min: number; max: number; step?: number;
    mark?: number; markWord?: string;
    /** The figure beside the rail, in words (mono, house style 7.10). */
    format?: (value: number) => string;
    labelledby?: string;
    onmove?: (value: number) => void;
    onchange: (value: number) => void;
    /** How long after the last key press a change is sent, in milliseconds. */
    wait?: number;
  } = $props();

  // What the knob shows while it is moving, and until the setting it set has
  // come back as `value`.
  let draft = $state<number | null>(null);
  let pointerAt = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  $effect(() => { value; draft = null; });
  $effect(() => () => clearTimeout(timer));

  const shown = $derived(draft ?? value);
  const at = (v: number) => ((v - min) / (max - min)) * 100;
  const fill = $derived(at(shown));

  function moved(e: Event & { currentTarget: HTMLInputElement }) {
    draft = Number(e.currentTarget.value);
    onmove?.(draft);
  }
  function released(e: Event & { currentTarget: HTMLInputElement }) {
    const v = Number(e.currentTarget.value);
    draft = v;
    clearTimeout(timer);
    // The pointer was down a moment ago: it was let go.  Otherwise a key.
    if (performance.now() - pointerAt < 600) onchange(v);
    else timer = setTimeout(() => onchange(v), wait);
  }
  const pointer = () => { pointerAt = performance.now(); };
</script>

<div class="slider" class:marked={mark !== undefined} style:--fill="{fill}%" style:--mark="{mark === undefined ? 0 : at(mark)}">
  <input type="range" {min} {max} {step} value={shown} aria-labelledby={labelledby} aria-valuetext={format(shown)}
    onpointerdown={pointer} onpointerup={pointer} onpointercancel={pointer} oninput={moved} onchange={released} />
  {#if mark !== undefined}
    <span class="tick" aria-hidden="true"><span class="word">{markWord}</span></span>
  {/if}
</div>
<output class="figure" data-figure>{format(shown)}</output>

<style>
  .slider { position: relative; flex: 1; min-width: 0; max-width: calc(6 * var(--h-nav)); --thumb: 12px; }
  :global(html.tablet) .slider { --thumb: 20px; }
  .figure { font-family: var(--font-figure); font-size: var(--text-small); color: var(--text-strong); min-width: 4ch; text-align: right;
    align-self: flex-start; display: flex; align-items: center; height: var(--h-button); }
  :global(html.tablet) .figure { height: var(--h-nav); }
  .slider.marked { padding-bottom: calc(var(--text-small) + var(--s2)); }
  input { display: block; width: 100%; margin: 0; height: var(--h-button); background: transparent; cursor: pointer; -webkit-appearance: none; appearance: none; }
  :global(html.tablet) input { height: var(--h-nav); }
  input::-webkit-slider-runnable-track { height: 3px; border-radius: 2px;
    background: linear-gradient(to right, var(--accent) var(--fill), var(--rail) var(--fill)); }
  input::-moz-range-track { height: 3px; border-radius: 2px; background: var(--rail); }
  input::-moz-range-progress { height: 3px; border-radius: 2px; background: var(--accent); }
  input::-webkit-slider-thumb { -webkit-appearance: none; width: var(--thumb); height: var(--thumb); margin-top: calc((3px - var(--thumb)) / 2);
    border: 0; border-radius: 50%; background: var(--knob); box-shadow: var(--shadow-knob); }
  input::-moz-range-thumb { width: var(--thumb); height: var(--thumb); border: 0; border-radius: 50%; background: var(--knob); box-shadow: var(--shadow-knob); }
  /* Held down: round the knob, not the whole control (app.css has the look). */
  input:global(.pressed) { box-shadow: none; }
  input:global(.pressed)::-webkit-slider-thumb { box-shadow: var(--shadow-knob), 0 0 0 7px color-mix(in srgb, var(--text) 18%, transparent); }
  /* The ring is round the knob, not the whole control, which would take in the built-in value's name. */
  input:focus-visible { outline: none; }
  input:focus-visible::-webkit-slider-thumb { outline: 2px solid var(--accent); outline-offset: 2px; }
  input:focus-visible::-moz-range-thumb { outline: 2px solid var(--accent); outline-offset: 2px; }

  /* The built-in value: a tick under the rail where the knob's centre is when
     it is there, and its name under the tick, kept inside the rail's ends. */
  .tick { position: absolute; top: calc(var(--h-button) / 2 + 6px); left: calc(var(--thumb) / 2 + (100% - var(--thumb)) * var(--mark) / 100);
    width: 1px; height: 6px; background: var(--text-dim); pointer-events: none; }
  :global(html.tablet) .tick { top: calc(var(--h-nav) / 2 + 6px); }
  .word { position: absolute; top: 7px; left: 0; transform: translateX(calc(-1 * var(--mark) * 1%)); white-space: nowrap;
    font: var(--text-small) var(--font-ui); color: var(--text-dim); }
</style>
