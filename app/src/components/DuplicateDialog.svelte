<script lang="ts">
  // Asked when a piece being duplicated has markings on it: whether the copy
  // starts with them.  Closing it (the cross, Escape, the backdrop) makes no copy.
  import { X } from "@lucide/svelte";
  import { markingsLine } from "../lib/duplicate";

  let { title, count, onchoose }: {
    title: string; count: number;
    /** true: with the markings; false: without; null: no copy. */
    onchoose: (markings: boolean | null) => void;
  } = $props();

  let box: HTMLDialogElement | undefined = $state();
  let chosen: boolean | null = null;
  $effect(() => { box?.showModal(); });

  function choose(markings: boolean | null) { chosen = markings; box?.close(); }
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
<!-- (keys stay in the dialog: the editor behind it writes a note for a letter) -->
<dialog bind:this={box} onclose={() => onchoose(chosen)} onclick={(e) => { if (e.target === box) choose(null); }} onkeydown={(e) => e.stopPropagation()}
  aria-labelledby="duplicate-title" aria-describedby="duplicate-line" data-duplicate-dialog>
  <div class="hd">
    <div>
      <h2 id="duplicate-title">Copy the markings too?</h2>
      <p id="duplicate-line">{markingsLine(title, count)}</p>
    </div>
    <button type="button" class="btn ghost close" onclick={() => choose(null)} aria-label="Close without making a copy" title="Close without making a copy"><X size={16} strokeWidth={1.5} /></button>
  </div>
  <div class="bd">The copy is a piece of its own. What is drawn on either afterwards stays off the other.</div>
  <div class="ft">
    <button type="button" class="btn outline" onclick={() => choose(false)}>Copy without</button>
    <!-- svelte-ignore a11y_autofocus -->
    <button type="button" class="btn primary" onclick={() => choose(true)} autofocus>Copy with markings</button>
  </div>
</dialog>

<style>
  dialog { width: min(430px, 92vw); padding: 0; border: 1px solid var(--line-popover); border-radius: var(--r-modal);
    background: var(--chrome); color: var(--text); box-shadow: var(--shadow-modal); }
  dialog::backdrop { background: color-mix(in oklab, var(--backdrop) 60%, transparent); }
  .hd { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--s3); padding: 20px var(--s5) var(--s3); }
  h2 { margin: 0; font-size: var(--text-page); font-weight: 600; color: var(--text-strong); }
  .hd p { margin: 4px 0 0; color: var(--text-muted); font-size: var(--text-body); }
  .close { flex: none; padding: 0 8px; color: var(--text-dim); }
  .bd { padding: var(--s1) var(--s5) 20px; font-size: var(--text-body); color: var(--text); }
  .ft { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: var(--s2); padding: var(--s3) var(--s5); border-top: 1px solid var(--line); }
</style>
