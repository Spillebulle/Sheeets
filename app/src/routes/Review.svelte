<script lang="ts">
  // The pieces to check: each read from an original, opened in Check on its
  // own screen (`routes/Piece.svelte`), where its doubts and proofreading are.
  import { api } from "../lib/client.svelte";
  import { deviceFirst } from "../lib/first";
  import { listed } from "../lib/library";
  import { relative } from "../lib/time";
  import type { Piece } from "../lib/types";

  let pieces = $state<Piece[]>([]);
  let error = $state("");

  $effect(() => {
    const show = (all: Piece[]) => { pieces = listed(all).filter((p) => p.current_version_id && (p.scan_pages ?? 0) > 0); };
    deviceFirst<Piece[]>(api, "/api/pieces")
      .then((got) => { show(got.value); got.later.then((now) => { if (now) show(now); }, () => {}); })
      .catch((e) => { error = (e as Error).message; });
  });
</script>

<h1>Review</h1>
<p class="lede">Choose a piece to check against its original.</p>
{#if error}<p class="error">{error}</p>{/if}
<div class="card list">
  {#each pieces as p (p.id)}
    <a class="pick" href={`#/piece/${p.id}/check`}>
      <span class="title">{p.title}</span><span class="dim">{relative(p.created)}</span>
    </a>
  {:else}
    <p class="empty">Nothing has been read yet. Upload an original first.</p>
  {/each}
</div>

<style>
  .list { max-width: 720px; margin-top: var(--s4); overflow: hidden; }
  .pick { display: flex; justify-content: space-between; padding: 12px var(--s3); border-bottom: 1px solid var(--line-soft); color: var(--text); }
  :global(:where(html:not(.tablet))) .pick:hover { background: var(--control-hover); text-decoration: none; }
  .title { color: var(--text-strong); }
  .dim { color: var(--text-dim); font-size: var(--text-small); }
  .empty { color: var(--text-dim); padding: var(--s3); margin: 0; }
</style>
