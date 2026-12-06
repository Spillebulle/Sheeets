<script lang="ts">
  // The card between two pieces of a set list on the stand.  Moved from the
  // 0.6.2 viewer.
  import type { Entry } from "../../lib/piece/entries.svelte";

  let { entry, n, count, pages }: { entry: Entry | undefined; n: number; count: number; pages: number } = $props();
</script>

<div class="between" data-card={n}>
  <p class="eyebrow">{n === 0 ? "This set list starts with" : "Next"} · {n + 1} of {count}</p>
  <h2>{entry?.title || "A piece that is no longer in the library"}</h2>
  {#if entry?.note}<p class="say">{entry.note}</p>{/if}
  {#if entry?.problem}<p class="error">{entry.problem}</p>
  {:else if entry && !pages}<p class="error">This piece has no pages to show.</p>
  {:else}<p class="hint">Turn the page to begin.</p>{/if}
</div>

<style>
  .between { width: min(92%, 720px); padding: var(--s6) var(--s5); background: var(--chrome); border: 1px solid var(--line);
    border-radius: var(--r-modal); text-align: center; }
  .between h2 { margin: var(--s2) 0 var(--s3); font-size: clamp(26px, 5vw, 44px); font-weight: 700; color: var(--text-strong); line-height: 1.15; }
  .between .say { font-size: clamp(17px, 2.6vw, 24px); color: var(--text); margin: 0 0 var(--s4); white-space: pre-wrap; }
  .between .hint { color: var(--text-dim); margin: 0; }
  .between .eyebrow { margin: 0; font-size: 12px; }
</style>
