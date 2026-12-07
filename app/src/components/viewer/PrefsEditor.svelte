<script lang="ts">
  // The viewer's settings at one level, fetched and saved: used for common
  // in Settings, and as a page of its own for one piece or one set list.
  import { api } from "../../lib/client.svelte";
  import { levelOf, NOTHING, withLevel, withValues, type AllPrefs, type Key, type Overrides, type Prefs, type Scope } from "../../lib/prefs";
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

  const set = (key: Key, value: Prefs[Key] | undefined) => setMany({ [key]: value } as Overrides);
  async function setMany(values: Overrides) {
    await save(withValues(levelOf(all, scope), values, scope.level));
  }
  async function save(level: Overrides) {
    error = "";
    const before = all;
    // At once: a second choice made before the server has answered the first
    // is made on top of it.  It used to be made without it, and undid it.
    all = withLevel(before, scope, level);
    try {
      const done = await savePrefs(api, before, scope, level);
      said = done.sent ? "" : "Kept on this device. It is sent when the server can be reached.";
    } catch (e) {
      error = (e as Error).message;
      all = await loadPrefs(api).catch(() => before);
    }
  }
</script>

{#if error}<p class="error">{error}</p>{/if}
{#if said}<p class="hint">{said}</p>{/if}
{#if ready}
  <ViewerPrefs {all} {scope} onset={set} onsetmany={setMany} />
{/if}

<style>
  .hint { font-size: var(--text-small); color: var(--text-dim); }
</style>
