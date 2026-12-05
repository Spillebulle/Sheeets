<script module lang="ts">
  // Held outside the component: the run leaves Settings to open its piece and
  // comes back, and what it said must still be here when it does.
  const status = $state({ busy: false, line: "", results: "", cancel: false, copied: false });
</script>

<script lang="ts">
  import { api } from "../../lib/client.svelte";
  import { offer, run } from "../../lib/measure.svelte";

  // Settings is a screen too: it offers the empty press, so that a run can
  // begin from here.  The piece the run opens offers the rest.
  $effect(() => offer({ noop: async () => {} }));

  async function measure() {
    if (status.busy) return;
    Object.assign(status, { busy: true, line: "", results: "", cancel: false, copied: false });
    try {
      status.results = await run(api, (line) => (status.line = line), () => status.cancel);
    } finally {
      status.busy = false; status.line = "";
    }
  }

  async function copy() {
    try { await navigator.clipboard.writeText(status.results); status.copied = true; }
    catch { status.copied = false; }
  }

  function save() {
    const url = URL.createObjectURL(new Blob([status.results], { type: "text/plain" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "sheeets-measure.txt";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
</script>

<div class="setting">
  <div class="grow">
    <div class="title">Timing on this device</div>
    <div class="hint">Makes a piece of its own, turns its pages, changes between Play and Edit, writes and undoes notes and pinches, timing each on this device.
      It takes a few minutes, then deletes the piece. Nothing is sent: copy the figures or save them to send them.</div>
  </div>
  {#if status.busy}
    <button class="btn outline" disabled={status.cancel} onclick={() => (status.cancel = true)}>Cancel</button>
  {:else}
    <button class="btn primary" onclick={measure}>Measure this device</button>
  {/if}
</div>
{#if status.busy}<p class="hint" role="status" data-measuring>{status.cancel ? "Stopping after this step." : status.line || "Starting."}</p>{/if}
{#if status.results}
  <pre class="results" data-measured>{status.results}</pre>
  <div class="actions">
    <button class="btn outline" onclick={copy}>{status.copied ? "Copied" : "Copy"}</button>
    <button class="btn outline" onclick={save}>Save as a file</button>
  </div>
{/if}

<style>
  .setting {
    display: flex; align-items: center; justify-content: space-between; gap: var(--s4);
    padding: var(--s3) 0; border-bottom: 1px solid var(--line-soft);
  }
  .grow { flex: 1; min-width: 0; }
  .title { color: var(--text-strong); font-size: var(--text-control); }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-dim); }
  .results {
    margin: 0; padding: var(--s2) var(--s3); background: var(--field); border: 1px solid var(--line); border-radius: var(--r-ctl);
    font-family: var(--font-figure); font-size: var(--text-small); color: var(--text-strong); overflow-x: auto; white-space: pre;
  }
  .actions { display: flex; gap: var(--s2); }
</style>
