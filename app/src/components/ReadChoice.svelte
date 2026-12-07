<script lang="ts">
  // What is done with what comes in: read the music, read only the titles,
  // or keep the original.  One control for an upload and for an import.
  import { READ_CHOICES, type ReadChoice } from "../lib/uploads";

  let { value, disabled = false, onchange }: {
    value: ReadChoice; disabled?: boolean; onchange: (choice: ReadChoice) => void;
  } = $props();
  const hint = $derived(READ_CHOICES.find((c) => c.id === value)?.hint ?? "");
</script>

<div class="choice">
  <div class="seg" role="group" aria-label="What to do with them">
    {#each READ_CHOICES as c (c.id)}
      <button class:on={value === c.id} aria-pressed={value === c.id} {disabled} onclick={() => onchange(c.id)}>{c.label}</button>
    {/each}
  </div>
  <span class="hint">{hint}</span>
</div>

<style>
  .choice { display: flex; flex-direction: column; gap: 6px; min-width: 0; container-type: inline-size; }
  .seg { align-self: flex-start; max-width: 100%; }
  .hint { font-size: var(--text-small); color: var(--text-dim); }
  /* Three labels do not fit side by side on a phone: one under another. */
  @container (max-width: 420px) {
    .seg { flex-direction: column; align-self: stretch; }
  }
</style>
