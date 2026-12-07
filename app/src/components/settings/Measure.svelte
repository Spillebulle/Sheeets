<script module lang="ts">
  // Held outside the component: the run leaves Settings to open its piece and
  // comes back, and what it said must still be here when it does.
  const status = $state({ busy: false, line: "", results: "", cancel: false, copied: false, asked: "", problems: [] as string[] });
  // The address a run was started from, once: the page is mounted again when
  // the run comes back to Settings, and must not start it a second time.
  let startedFrom = "";
</script>

<script lang="ts">
  import { api } from "../../lib/client.svelte";
  import { describe, measure, offer, parseOptions, SMALL_RUN, WHOLE_RUN, type Options } from "../../lib/measure.svelte";

  // `ask`: the query of `#/settings/measure?...` (`parseOptions`), "" from the page itself.
  let { ask = "" }: { ask?: string } = $props();

  // Settings is a screen too: it offers the empty press, so that a run can
  // begin from here.  The piece the run opens offers the rest.
  $effect(() => offer({ noop: async () => {} }));

  async function go(options: Options) {
    if (status.busy) return;
    Object.assign(status, { busy: true, line: "", results: "", cancel: false, copied: false, asked: describe(options) });
    try {
      status.results = (await measure(api, (line) => (status.line = line), () => status.cancel, options)).text;
    } finally {
      status.busy = false; status.line = "";
    }
  }

  // Started by an address: the developer's tools open
  // `#/settings/measure?actions=mode&rounds=1&start=1` and read the results
  // from the server (`/api/measurements/latest`).
  const asked = $derived(ask ? parseOptions(ask) : null);
  $effect(() => {
    const a = asked;
    if (!a) return;
    status.problems = a.problems;
    if (!a.start || a.problems.length || status.busy || startedFrom === location.hash) return;
    startedFrom = location.hash;
    void go(a.options);
  });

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
    <div class="hint">A stress test on two large pieces of its own, one after the other: a percussionist's part that changes instrument all the time,
      and a score for eleven players with every kind of note and sign, each with markings and an original. On each it opens the piece, turns its pages,
      changes between Play, Edit and Check, writes and undoes notes and pinches, timing each on this device and where the time goes.
      It takes a long while, then deletes the pieces. The figures are kept on your server, and can be copied or saved here.</div>
  </div>
  {#if status.busy}
    <button class="btn outline" disabled={status.cancel} onclick={() => (status.cancel = true)}>Cancel</button>
  {:else}
    <button class="btn primary" onclick={() => go(asked?.options ?? WHOLE_RUN)} data-measure>Measure this device</button>
  {/if}
</div>
{#if !status.busy}
  <div class="setting">
    <div class="grow">
      <div class="title">Against 0.6.2</div>
      <div class="hint">The same measuring on the small piece the 0.6.2 figures were taken on, 160 bars for one marimba, to read beside them.</div>
    </div>
    <button class="btn outline" onclick={() => go(SMALL_RUN)} data-measure-small>Measure the small piece</button>
  </div>
{/if}
{#if asked && !status.busy}<p class="hint" data-measure-asked>Asked for by the address: {describe(asked.options)}.</p>{/if}
{#each status.problems as problem}<p class="error">{problem}</p>{/each}
{#if status.busy}<p class="hint" role="status" data-measuring>{status.cancel ? "Stopping after this step." : status.line || "Starting."}<br />{status.asked}</p>{/if}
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
