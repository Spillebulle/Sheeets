<script lang="ts">
  // Pads for what is struck: each one a drum of the kit (with the key of
  // General MIDI that plays it), or one big pad for one instrument.  As hard
  // as the finger is far down the pad; several fingers at once.
  import { velocityAt } from "../../lib/playkeys";
  import { noteName } from "../../lib/midi";

  let { pads, down, onpress, onrelease }: {
    pads: { note: number; name: string }[];
    down: ReadonlySet<number>;
    onpress: (id: number, note: number, velocity: number) => void;
    onrelease: (id: number) => void;
  } = $props();

  const fingers = new Set<number>();
  function press(e: PointerEvent, note: number) {
    if (e.button > 0) return;
    e.preventDefault();
    const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    fingers.add(e.pointerId);
    onpress(2000 + e.pointerId, note, velocityAt((e.clientY - box.top) / box.height));
  }
  function lift(e: PointerEvent) {
    if (!fingers.delete(e.pointerId)) return;
    onrelease(2000 + e.pointerId);
  }
</script>

<div class="pads" class:one={pads.length === 1} role="group" aria-label="Pads">
  {#each pads as p (p.note)}
    <button type="button" class="pad" class:on={down.has(p.note)} data-pad={p.note}
      onpointerdown={(e) => press(e, p.note)} onpointerup={lift} onpointercancel={lift} onlostpointercapture={lift}>
      <span class="name">{p.name}</span>{#if pads.length > 1}<span class="key figure">{noteName(p.note)}</span>{/if}
    </button>
  {/each}
</div>

<style>
  .pads { display: grid; grid-template-columns: repeat(auto-fill, minmax(96px, 1fr)); gap: var(--s2); }
  .pads.one { grid-template-columns: minmax(0, 320px); }
  .pad { min-height: 72px; display: flex; flex-direction: column; justify-content: space-between; align-items: flex-start; gap: var(--s1);
    padding: var(--s2); border: 1px solid var(--line); border-radius: var(--r-card); background: var(--field); color: var(--text);
    font: var(--text-small) var(--font-ui); text-align: left; cursor: pointer; touch-action: none; user-select: none; -webkit-user-select: none; }
  .one .pad { min-height: 160px; font-size: var(--text-body); }
  .pad.on { background: var(--control-active); border-color: var(--accent-dim); }
  .key { color: var(--text-dim); }
</style>
