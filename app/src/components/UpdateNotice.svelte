<script lang="ts">
  // "There is a newer Sheeets", in the app only.  A strip over the page and
  // never over a piece on the stand: `App.svelte` does not draw it there.
  import { external } from "../lib/external";
  import { percent } from "../lib/update";
  import { install, notNow, start, update } from "../lib/updater.svelte";

  /** In Settings the offer stays, and can not be put off. */
  let { kept = false }: { kept?: boolean } = $props();

  const how = $derived(update.means?.how ?? "page");
  const done = $derived(percent(update.done, update.total));
</script>

{#if update.release && update.means && (kept || !update.later || update.stage !== "offered")}
  <div class="notice" class:kept role="status" data-update={update.stage}>
    <div class="words">
      <div class="title">
        {#if update.stage === "downloading"}Downloading Sheeets {update.release.version}{done === null ? "" : `, ${done}%`}
        {:else if update.stage === "ready"}Sheeets {update.release.version} is downloaded
        {:else if update.stage === "installing"}Installing Sheeets {update.release.version}
        {:else}Sheeets {update.release.version} is available{/if}
      </div>
      {#if update.error}<div class="hint error">{update.error}</div>
      {:else if update.stage === "offered" && how === "file"}<div class="hint">Download {update.means.file} and install it over this one.</div>{/if}
      {#if update.stage === "downloading"}
        <div class="track" aria-hidden="true">{#if done !== null}<div class="fill" style={`width:${done}%`}></div>{/if}</div>
      {/if}
    </div>
    <div class="actions">
    {#if update.stage === "offered"}
      <a class="btn ghost" href={update.release.page} target="_blank" rel="noreferrer noopener" use:external>What is new</a>
      {#if !kept}<button class="btn ghost" onclick={notNow} title="Ask again in a week. It stays in Settings.">Not now</button>{/if}
      {#if how === "install"}
        <button class="btn primary" onclick={start}>Update</button>
      {:else}
        <a class="btn primary" href={update.means.url} target="_blank" rel="noreferrer noopener" use:external>{how === "file" ? "Download" : "Open the download page"}</a>
      {/if}
    {:else if update.stage === "ready"}
      <button class="btn primary" onclick={install}>Install</button>
    {/if}
    </div>
  </div>
{/if}

<style>
  .notice {
    flex: none; display: flex; align-items: center; flex-wrap: wrap; gap: var(--s2);
    padding: var(--s2) var(--pad-strip); background: var(--control); border-bottom: 1px solid var(--line);
  }
  .notice.kept { border: 1px solid var(--line); border-radius: var(--r-card); padding: var(--s3); }
  .words { flex: 1 1 220px; min-width: 0; }
  .title { color: var(--text-strong); font-size: var(--text-control); }
  .hint { font-size: var(--text-small); color: var(--text-muted); overflow-wrap: anywhere; }
  .hint.error { color: var(--critical); margin: 0; }
  .actions { display: flex; gap: var(--s2); margin-left: auto; }
  .track { height: 4px; margin-top: 6px; border-radius: 2px; background: var(--line); overflow: hidden; }
  .fill { height: 100%; background: var(--accent); }
  .btn { min-height: 40px; }
</style>
