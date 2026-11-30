<script lang="ts">
  // The doubts list beside the editor: for finding the bar a doubt names.
  // Answering a doubt (right, wrong) and taking what it offers stay on the
  // Review screen, which owns them.
  import { groupLabel, reviewOrder, type Doubt } from "../lib/doubts";
  import { draftIndex } from "../lib/editor";

  let { doubts, origins, onpick }: {
    doubts: Doubt[]; origins: (number | null)[]; onpick: (doubt: Doubt) => void;
  } = $props();
  let picked = $state<number | null>(null);
  let openOnly = $state(true);
  const shown = $derived(reviewOrder(doubts).filter((d) => !openOnly || (d.state === "open" || d.state === "wrong") && !d.resolved));
</script>

<div class="bar">
  <div class="seg" role="group" aria-label="Which doubts">
    <button class:on={openOnly} onclick={() => (openOnly = true)}>To look at</button>
    <button class:on={!openOnly} onclick={() => (openOnly = false)}>All</button>
  </div>
</div>
<div class="rows">
  {#each shown as doubt (doubt.index)}
    {@const gone = doubt.measure !== null && draftIndex(origins, doubt.measure) === null}
    <button class="row" class:selected={picked === doubt.index} onclick={() => { picked = doubt.index; onpick(doubt); }}>
      <span class="dot" class:caution={doubt.state === "open"} class:critical={doubt.state === "wrong"}
        class:good={doubt.state === "right" || doubt.state === "taken"}></span>
      <span class="grow">
        <span class="where">{doubt.number ? `Bar ${doubt.number}` : doubt.page ? `Page ${doubt.page}` : "The whole piece"}
          {#if doubt.resolved}<span class="badge">Handled</span>{/if}
          {#if gone}<span class="badge">Bar taken out</span>{/if}</span>
        <span class="what">{groupLabel(doubt.kind)}</span>
        {#if picked === doubt.index}
          <span class="detail">{doubt.detail}</span>
          {#each doubt.suggestions as suggestion}<span class="suggestion">{suggestion}</span>{/each}
        {/if}
      </span>
    </button>
  {:else}
    <p class="empty">{doubts.length ? "Every doubt has been answered or handled." : "This version lists no doubts."} Still put the reading beside the scan.</p>
  {/each}
</div>

<style>
  .bar { padding: var(--s2) var(--s3); border-bottom: 1px solid var(--line-soft); flex: none; }
  .rows { overflow: auto; flex: 1; }
  .row {
    position: relative; display: flex; align-items: flex-start; gap: var(--s2); width: 100%;
    padding: 10px var(--s3); border: 0; border-bottom: 1px solid var(--line-soft);
    background: transparent; color: var(--text); font: inherit; text-align: left; cursor: pointer;
  }
  .row:hover { background: var(--control-hover); }
  .row.selected { background: var(--control); }
  .dot { margin-top: 7px; }
  .grow { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .where { color: var(--text-strong); font-size: var(--text-control); display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .what { color: var(--text-muted); font-size: var(--text-small); }
  .detail, .suggestion { margin-top: 6px; font-size: var(--text-small); overflow-wrap: anywhere; }
  .suggestion { font-family: var(--font-figure); font-size: var(--text-tiny); color: var(--text-muted); }
  .empty { color: var(--text-dim); padding: var(--s3); margin: 0; }
</style>
