<script lang="ts">
  // The app's own sounds on this device, downloaded ahead by pack or all at
  // once (`soundpacks.svelte.ts`), and taken off again to free room.
  import { onMount } from "svelte";
  import Toggle from "../Toggle.svelte";
  import Downloading from "../Downloading.svelte";
  import { bytes } from "../../lib/offline/link.svelte";
  import { cancel, download, look, packs, pause, remove, resume, setAuto, stateOf, updateOf } from "../../lib/soundpacks.svelte";

  onMount(() => { void look(); });
  const total = $derived(packs.list.reduce((a, p) => a + p.bytes, 0));
  const have = $derived(packs.list.reduce((a, p) => a + stateOf(p, packs.kept).have, 0));
  const chose = $derived(packs.chosen.all || packs.chosen.packs.length > 0);
  const update = $derived(chose ? updateOf(packs.list, packs.chosen, packs.kept) : { sounds: 0, bytes: 0 });
  const free = $derived(packs.storage && packs.storage.quota ? Math.max(0, packs.storage.quota - packs.storage.usage) : null);
  const said = { none: "Not downloaded", partly: "Partly downloaded", all: "Downloaded" } as const;
</script>

<div class="setting">
  <div class="grow">
    <div class="title">All instruments</div>
    <div class="hint">{bytes(have)} of {bytes(total)} on this device{free !== null ? `, ${bytes(free)} free` : ""}.
      Played sounds are downloaded the first time anyway; downloaded here, they play with no network.</div>
  </div>
  {#if have < total}<button class="btn outline" disabled={packs.busy} onclick={() => download("all")}>Download all</button>{/if}
  {#if have > 0}<button class="btn ghost" onclick={() => { if (confirm("Take every downloaded sound off this device? They are downloaded again when played.")) void remove("all"); }}>Remove all</button>{/if}
</div>

{#if packs.busy || packs.paused}
  <div class="setting">
    <div class="grow">
      {#if packs.busy}<Downloading got={packs.got} total={packs.total} />{:else}<div class="hint">Paused. It goes on where it stopped.</div>{/if}
    </div>
    {#if packs.busy}<button class="btn outline" onclick={pause}>Pause</button>{:else}<button class="btn outline" onclick={resume}>Resume</button>{/if}
    <button class="btn ghost" onclick={cancel}>Cancel</button>
  </div>
{:else if update.bytes > 0}
  <div class="setting" data-sound-update>
    <div class="grow">
      <div class="title">{update.sounds} new or updated {update.sounds === 1 ? "sound" : "sounds"}, {bytes(update.bytes)}</div>
      <div class="hint">In what you downloaded: added or made again since.</div>
    </div>
    <button class="btn outline" onclick={resume}>Update</button>
  </div>
{/if}
{#if packs.trouble}<p class="hint">{packs.trouble}</p>{/if}

{#if chose}
  <div class="setting">
    <div class="grow">
      <div class="title" id="set-sound-auto">Keep downloaded packs up to date</div>
      <div class="hint">New and changed sounds in them are downloaded by themselves, a while after the app starts.</div>
    </div>
    <Toggle on={packs.chosen.auto} labelledby="set-sound-auto" onchange={setAuto} />
  </div>
{/if}

<div class="list card">
  {#each packs.list as pack (pack.id)}
    {@const s = stateOf(pack, packs.kept)}
    <div class="row">
      <div class="grow">
        <div class="title">{pack.name}</div>
        <div class="hint">{pack.keys.length} {pack.keys.length === 1 ? "sound" : "sounds"}, {bytes(pack.bytes)}. {said[s.state]}{s.state === "partly" ? `: ${bytes(s.have)}` : ""}.</div>
      </div>
      {#if s.state !== "all"}<button class="btn outline" disabled={packs.busy} onclick={() => download(pack.id)}>Download</button>{/if}
      {#if s.state !== "none"}<button class="btn ghost" onclick={() => remove(pack.id)}>Remove</button>{/if}
    </div>
  {/each}
</div>

<style>
  .setting { display: flex; align-items: center; justify-content: space-between; gap: var(--s3); padding: var(--s3) 0; border-bottom: 1px solid var(--line-soft); flex-wrap: wrap; }
  .grow { flex: 1; min-width: 0; }
  .title { color: var(--text-strong); font-size: var(--text-control); }
  .hint { font-size: var(--text-small); color: var(--text-dim); }
  .list { overflow: hidden; margin-top: var(--s2); }
  .row { display: flex; align-items: center; gap: var(--s3); min-height: var(--h-row); padding: 10px var(--s3); border-bottom: 1px solid var(--line-soft); }
  .row:last-child { border-bottom: 0; }
</style>
