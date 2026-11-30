<script lang="ts">
  // The viewer's settings at one level, fetched and saved: used for common
  // in Settings, and as a page of its own for one piece or one set list.
  import { api } from "../../lib/client.svelte";
  import { levelOf, NOTHING, withValues, type AllPrefs, type Key, type Overrides, type Prefs, type Scope } from "../../lib/prefs";
  import { loadPrefs, savePrefs } from "../../lib/prefstore";
  import ViewerPrefs from "./ViewerPrefs.svelte";

  let { scope }: { scope: Scope } = $props();

  let all = $state.raw<AllPrefs>(NOTHING);
  let ready = $state(false);
  let error = $state("");
  let said = $state("");

  $effect(() => {
    loadPrefs(api).then((found) => { all = found; ready = true; }, (e) => { error = (e as Error).message; });
  });

  const count = $derived(Object.keys(levelOf(all, scope)).length);

  const set = (key: Key, value: Prefs[Key] | undefined) => setMany({ [key]: value } as Overrides);
  async function setMany(values: Overrides) {
    error = "";
    const before = all;
    const level = withValues(levelOf(before, scope), values);
    try {
      const done = await savePrefs(api, before, scope, level);
      all = done.all;
      said = done.sent ? "" : "Kept on this device. It is sent when the server can be reached.";
    } catch (e) { all = before; error = (e as Error).message; }
  }
  async function clearAll() {
    error = "";
    try { all = (await savePrefs(api, all, scope, {})).all; } catch (e) { error = (e as Error).message; }
  }
</script>

{#if error}<p class="error">{error}</p>{/if}
{#if said}<p class="hint">{said}</p>{/if}
{#if ready}
  {#if scope.level !== "common"}
    <div class="own">
      <span data-own={count}>{count ? `${count} setting${count === 1 ? "" : "s"} of its own.` : "Nothing of its own yet: everything is from common."}</span>
      {#if count}<button class="btn outline" onclick={clearAll}>Use common for everything</button>{/if}
    </div>
  {/if}
  <ViewerPrefs {all} {scope} onset={set} onsetmany={setMany} />
{/if}

<style>
  .own { display: flex; align-items: center; gap: var(--s3); flex-wrap: wrap; color: var(--text-muted); font-size: var(--text-control); margin-bottom: var(--s2); }
  .own .btn { min-height: 44px; }
  .hint { font-size: var(--text-small); color: var(--text-dim); }
</style>
