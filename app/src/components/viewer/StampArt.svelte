<svelte:options namespace="svg" />
<script lang="ts">
  // A stamp's drawing, in staff heights with (0, 0) at its point: goes inside
  // an <svg> or a <g> that sets the size and `color`.
  import { GLYPHS } from "../../lib/glyphs";
  import type { StampDef } from "../../lib/stamps";

  let { def }: { def: StampDef } = $props();
</script>

{#each def.parts as part}
  {#if "g" in part}
    <path d={GLYPHS[part.g].d} fill="currentColor" stroke="none"
      transform={`translate(${part.x} ${part.y}) scale(${(part.turned ? -1 : 1) * part.s / 1000} ${(part.turned ? 1 : -1) * part.s / 1000})`} />
  {:else if "t" in part}
    <text x={part.x} y={part.y} font-size={part.size} text-anchor="middle" dominant-baseline="central"
      fill="currentColor" stroke="none" class={part.style}>{part.t}</text>
  {:else if part.fill}
    <path d={part.d} fill="currentColor" stroke="none" />
  {:else}
    <path d={part.d} fill="none" stroke="currentColor" stroke-width={part.sw ?? 0.06} stroke-linecap="round" stroke-linejoin="round" />
  {/if}
{/each}

<style>
  .word { font-family: var(--font-ui); font-weight: 700; }
  .digit { font-family: var(--font-ui); font-weight: 800; }
  .italic { font-family: Georgia, "Times New Roman", serif; font-style: italic; font-weight: 700; }
</style>
