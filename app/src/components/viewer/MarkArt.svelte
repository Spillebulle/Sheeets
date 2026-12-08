<svelte:options namespace="svg" />
<script lang="ts">
  // Markings drawn where they have been placed.  Goes inside the page's
  // overlay <svg>, whose width is K units.
  import { storedStroke } from "../../lib/ink";
  import type { Placed } from "../../lib/marks";
  import { spanPath, stampDef, UNKNOWN } from "../../lib/stamps";
  import { inkColour, type Paper } from "../../lib/viewer";
  import StampArt from "./StampArt.svelte";

  let { items, night = false, paper, hide = null, K = 1000, faint = false }:
    { items: Placed[]; night?: boolean; paper?: Paper; hide?: Set<string> | null; K?: number; faint?: boolean } = $props();
</script>

<g opacity={faint ? 0.6 : 1}>
  {#each items as p (p.m.id)}
    {@const m = p.m}
    {#if !hide?.has(m.id)}
      {#if m.kind === "ink"}
        {@const drawn = storedStroke(m.points, m.width)}
        {@const colour = inkColour(m.colour, night, m.tool === "highlighter", paper)}
        <path class={m.tool} class:night d={drawn.d} data-id={m.id}
          transform={`translate(${p.x * K} ${p.y * K}) scale(${p.unit * K})`}
          fill={drawn.fill ? colour : "none"} stroke={drawn.fill ? "none" : colour}
          stroke-width={m.width} stroke-linecap="round" stroke-linejoin="round" />
      {:else if m.kind === "stamp"}
        <g class="stamp" data-id={m.id} data-stamp={m.stamp} color={inkColour(m.colour, night, false, paper)}
          transform={`translate(${p.x * K} ${p.y * K}) scale(${p.unit * K * m.size})`}>
          <StampArt def={stampDef(m.stamp) ?? UNKNOWN} />
        </g>
      {:else if m.kind === "span"}
        {@const drawn = spanPath(m.stamp, p.x * K, p.y * K, p.x2 * K, p.y2 * K, m.size * p.unit * K)}
        <path class="span" data-id={m.id} data-stamp={m.stamp} d={drawn.d} fill="none" stroke={inkColour(m.colour, night, false, paper)}
          stroke-width={0.055 * p.unit * K} stroke-linecap="round" stroke-linejoin="round"
          stroke-dasharray={drawn.dashed ? `${0.25 * p.unit * K} ${0.2 * p.unit * K}` : undefined} />
      {:else}
        <text class="note" data-id={m.id} fill={inkColour(m.colour, night, false, paper)} font-size={m.size * p.unit * K}>
          {#each m.text.split("\n") as line, i}
            <tspan x={p.x * K} y={(p.y + (i * 1.25 + 0.95) * m.size * p.unit) * K}>{line}</tspan>
          {/each}
        </text>
      {/if}
    {/if}
  {/each}
</g>

<style>
  .highlighter { opacity: 0.4; mix-blend-mode: multiply; }
  .highlighter.night { mix-blend-mode: screen; opacity: 0.45; }
  .note { font-family: var(--font-ui); font-weight: 600; }
</style>
