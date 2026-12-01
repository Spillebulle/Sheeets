<script lang="ts">
  // The app's first screen: which server.  A browser never sees it, because
  // there the server is the one that served the page.
  import { server, useServer } from "../lib/client.svelte";
  import { probe, tidy } from "../lib/server";

  let typed = $state(server.base);
  let error = $state("");
  let busy = $state(false);

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    error = "";
    const tidied = tidy(typed);
    if ("error" in tidied) { error = tidied.error; return; }
    busy = true;
    try {
      const found = await probe(tidied.url);
      if (!found.ok) { error = found.why; return; }
      useServer(tidied.url);
    } finally {
      busy = false;
    }
  }
</script>

<main class="gate">
  <form class="card panel" onsubmit={submit}>
    <div class="head"><span class="mark"></span><h1>Connect to your server</h1></div>
    <p class="lede">Sheeets reads and keeps your music on a server of your own. This app shows what is there.</p>
    <label class="stack">Server address
      <input class="field" bind:value={typed} placeholder="https://sheeets.example.com" inputmode="url"
        autocomplete="url" autocapitalize="off" autocorrect="off" spellcheck="false" required />
    </label>
    <p class="hint">The address you open Sheeets at in a browser. It is kept on this device and can be changed in Settings.</p>
    {#if error}<p class="error">{error}</p>{/if}
    <button class="btn primary" disabled={busy}>{busy ? "Connecting" : "Connect"}</button>
  </form>
</main>

<style>
  .gate { min-height: 100%; display: grid; place-items: center; padding: var(--s4); }
  .panel { width: min(440px, 100%); padding: var(--s5); display: flex; flex-direction: column; gap: var(--s3); }
  .head { display: flex; align-items: center; gap: 10px; }
  .mark { width: var(--mark); height: var(--mark); border-radius: 3px; background: var(--accent); }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-dim); }
  .btn { align-self: flex-start; }
</style>
