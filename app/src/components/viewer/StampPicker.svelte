<script lang="ts">
  // Every stamp, by group, and the ones last used.
  import { GROUPS, SPANS, spanPath, stampDef, STAMPS, type StampDef } from "../../lib/stamps";
  import { untrack } from "svelte";
  import StampArt from "./StampArt.svelte";

  let { current, recent, onpick }: { current: string; recent: string[]; onpick: (id: string) => void } = $props();

  let group = $state<string>(untrack(() => recent.length) ? "Recent" : "Notes");
  const tabs = $derived(["Recent", "Lines", ...GROUPS]);
  const shown = $derived(
    group === "Recent" ? recent : group === "Lines" ? SPANS.map((s) => s.id) : STAMPS.filter((s) => s.group === group).map((s) => s.id));

  function viewBox(def: StampDef): string {
    const [x, y, w, h] = def.box;
    const pad = 0.12, side = Math.max(w, h, 0.9) + 2 * pad;
    return `${x + w / 2 - side / 2} ${y + h / 2 - side / 2} ${side} ${side}`;
  }
  function label(id: string): string {
    return stampDef(id)?.label ?? SPANS.find((s) => s.id === id)?.label ?? id;
  }
</script>

<div class="picker">
  <div class="tabs" role="tablist" aria-label="Kinds of stamp">
    {#each tabs as tab}
      <button role="tab" aria-selected={group === tab} class:on={group === tab} onclick={() => (group = tab)}>{tab}</button>
    {/each}
  </div>
  <div class="grid">
    {#each shown as id (id)}
      {@const def = stampDef(id)}
      <button class="stamp" class:on={current === id} title={label(id)} aria-label={label(id)} data-stamp={id} onclick={() => onpick(id)}>
        {#if def}
          <svg viewBox={viewBox(def)}><StampArt {def} /></svg>
        {:else}
          <svg viewBox="0 0 40 24"><path d={spanPath(id, 5, 12, 35, 12, 10).d} fill="none" stroke="currentColor" stroke-width="1.6"
            stroke-linecap="round" stroke-linejoin="round" stroke-dasharray={id === "dashed" ? "4 3" : undefined} /></svg>
        {/if}
      </button>
    {:else}
      <p class="none">Stamps you use will be kept here, one tap away.</p>
    {/each}
  </div>
  {#if group === "Lines"}<p class="hint">Press where it starts, drag to where it ends. Its ends can be moved afterwards.</p>{/if}
</div>

<style>
  .picker { display: flex; flex-direction: column; gap: var(--s2); min-height: 0; }
  .tabs { display: flex; gap: 4px; overflow-x: auto; flex: none; padding-bottom: 2px; scrollbar-width: none; }
  .tabs button {
    flex: none; height: 40px; padding: 0 14px; border: 0; border-radius: var(--r-ctl); background: transparent;
    color: var(--text-muted); font: var(--text-control) var(--font-ui); cursor: pointer;
  }
  .tabs button.on { background: var(--control-active); color: var(--text-strong); }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(56px, 1fr)); gap: 6px; overflow-y: auto; min-height: 0; }
  .stamp {
    aspect-ratio: 1; min-height: 56px; border: 1px solid var(--line); border-radius: var(--r-tool); background: var(--field);
    color: var(--text-strong); display: grid; place-items: center; padding: 6px; cursor: pointer;
  }
  .stamp.on { border-color: var(--accent); background: var(--control-active); }
  .stamp svg { width: 100%; height: 100%; display: block; overflow: visible; }
  .none, .hint { color: var(--text-dim); font-size: var(--text-small); margin: 0; grid-column: 1 / -1; }
</style>
