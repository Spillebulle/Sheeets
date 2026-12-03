<script lang="ts">
  // The same page with other tools: where each of them is.
  let { pieceId, now, scanned }: { pieceId: string; now: "view" | "edit" | "review" | "proof"; scanned: boolean } = $props();
  const all = $derived([["view", "Play"], ["edit", "Edit"], ...(scanned ? [["review", "Doubts"], ["proof", "Proofread"]] : [])]);
</script>

<nav class="modes" aria-label="What to do with the page">
  {#each all as [id, name] (id)}
    <a href={`#/${id}/${pieceId}`} class:on={now === id} aria-current={now === id ? "page" : undefined} data-mode={id}>{name}</a>
  {/each}
</nav>

<style>
  .modes { flex: none; display: inline-flex; border: 1px solid var(--line); border-radius: var(--r-ctl); padding: 2px; gap: 2px; }
  a { display: grid; place-content: center; height: 38px; padding: 0 12px; border-radius: calc(var(--r-ctl) - 2px); color: var(--text-muted); font: var(--text-control) var(--font-ui); white-space: nowrap; }
  a:hover { background: var(--control-hover); text-decoration: none; }
  a.on { background: var(--control); color: var(--text-strong); }
</style>
