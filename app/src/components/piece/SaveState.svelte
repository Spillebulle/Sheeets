<script lang="ts">
  // Whether what was changed is saved, in the bar: quiet, never over the
  // music.  The words are autosave's (`Line`): "Saved", "Saving", "Not sent
  // yet: no connection", and when the server is the reason, "Not sent yet:
  // waiting for the server" or "Saving failed: " and why.
  import type { Line } from "../../lib/piece/autosave.svelte";

  let { line, changes }: { line: Line; changes: number } = $props();
  const trouble = $derived(line.startsWith("Not sent") || line.startsWith("Saving failed"));
</script>

<span class="saved" class:trouble role="status" data-save-state={line} title={changes ? `${changes} ${changes === 1 ? "change" : "changes"} not in a version yet.` : "Every change is in a version."}>{line}</span>

<style>
  .saved { flex: 0 1 auto; min-width: 0; max-width: 260px; padding: 0 8px; color: var(--text-dim); font: var(--text-small) var(--font-ui);
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .saved.trouble { color: var(--caution); }
</style>
