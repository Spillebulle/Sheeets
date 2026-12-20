<script lang="ts">
  // Bringing in a sample library: a folder or a zip of an SFZ or Decent
  // Sampler library, or a soundfont (SF2, SF3).  What it holds and what its
  // licence says are shown before anything is kept; then its instruments are
  // kept on this device, in the list with the app's own.
  import { FileArchive, FolderOpen, PackagePlus, Trash2, X } from "@lucide/svelte";
  import { onMount } from "svelte";
  import type { Look } from "../../lib/sampler/bring";
  import type { KeptSet } from "../../lib/sampler/store";

  let { onclose, onchanged }: { onclose: () => void; onchanged: () => void } = $props();

  let box: HTMLDialogElement | undefined = $state();
  let folder: HTMLInputElement | undefined = $state();
  let file: HTMLInputElement | undefined = $state();
  let looked = $state.raw<Look | null>(null);
  let chosen = $state<Set<string>>(new Set());
  let name = $state("");
  let busy = $state("");
  let error = $state("");
  let sets = $state.raw<KeptSet[]>([]);
  let room = $state<{ used: number; quota: number } | null>(null);

  onMount(() => { box?.showModal(); refresh(); });

  async function refresh() {
    const store = await import("../../lib/sampler/store");
    sets = await store.listSets().catch(() => []);
    room = await store.room();
  }

  async function picked(list: FileList | null) {
    error = "";
    looked = null;
    if (!list?.length) return;
    busy = "Looking through what was chosen…";
    try {
      const { fromFileList, fromZip } = await import("../../lib/sampler/files");
      const { look, setName } = await import("../../lib/sampler/bring");
      const one = list.length === 1 ? list[0] : null;
      const files = one && /\.zip$/i.test(one.name) ? await fromZip(one) : fromFileList(list);
      const lk = await look(files);
      if (!lk.definitions.length) throw new Error("Nothing in it says how to play it: no .sfz, .sf2, .sf3 or .dspreset file.");
      looked = lk;
      chosen = new Set(lk.definitions);
      name = setName(files, one?.name ?? lk.definitions[0].split("/").pop() ?? "");
    } catch (e) { error = (e as Error).message; }
    finally { busy = ""; }
  }

  async function bring() {
    if (!looked) return;
    error = "";
    try {
      const { bringIn } = await import("../../lib/sampler/bring");
      const set = await bringIn(looked, looked.definitions.filter((d) => chosen.has(d)), name, (what) => (busy = what));
      busy = "";
      looked = null;
      await refresh();
      onchanged();
      if (set.warnings.length) error = `Brought in. ${set.warnings.length} things in it are not used here; the list is under Technical details below.`;
    } catch (e) { error = (e as Error).message; busy = ""; }
  }

  async function drop(id: string) {
    const store = await import("../../lib/sampler/store");
    await store.dropSet(id);
    await refresh();
    onchanged();
  }

  const size = (b: number) => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : b >= 1e6 ? `${Math.round(b / 1e6)} MB` : `${Math.max(1, Math.round(b / 1e3))} kB`);
  const lone = $derived(!!looked && looked.definitions.length === 1 && /\.sfz$/i.test(looked.definitions[0]) && looked.files.size === 1);
</script>

<!-- keys stay in the dialog: the tab behind it plays a note for a letter -->
<dialog bind:this={box} onclose={onclose} onkeydown={(e) => e.stopPropagation()} onkeyup={(e) => e.stopPropagation()} aria-labelledby="bring-title" data-bring-in>
  <div class="head">
    <h2 id="bring-title">Sample libraries</h2>
    <button class="btn ghost close" type="button" aria-label="Close" title="Close" onclick={() => box?.close()}><X size={18} strokeWidth={1.5} /></button>
  </div>
  <div class="body">
    <p class="hint">Bring in a free sample library as instruments to play here and to give parts in score playback: SFZ and Decent Sampler libraries (choose the folder, or its zip) and soundfonts (SF2, SF3). The sounds are kept on this device only.</p>
    <div class="acts">
      <button class="btn outline" type="button" disabled={!!busy} onclick={() => folder?.click()}><FolderOpen size={16} strokeWidth={1.5} />Choose a folder</button>
      <button class="btn outline" type="button" disabled={!!busy} onclick={() => file?.click()}><FileArchive size={16} strokeWidth={1.5} />Choose a zip or a soundfont</button>
      <input bind:this={folder} type="file" webkitdirectory multiple hidden onchange={(e) => picked(e.currentTarget.files)} />
      <input bind:this={file} type="file" accept=".zip,.sf2,.sf3,.sfz,.dspreset" hidden onchange={(e) => picked(e.currentTarget.files)} />
    </div>
    {#if busy}<p class="hint" aria-live="polite">{busy}</p>{/if}
    {#if error}<p class="error" role="alert">{error}</p>{/if}

    {#if looked}
      <div class="card found" data-bring-found>
        <div class="row"><label class="label" for="bring-name">Name</label><input id="bring-name" class="field" bind:value={name} maxlength="80" /></div>
        <p class="hint">{looked.files.size} files, {size(looked.bytes)}. {looked.definitions.length === 1 ? "One instrument file" : `${looked.definitions.length} instrument files`}:</p>
        {#if lone}<p class="error">This is an SFZ file on its own, without its recordings. Choose the folder it is in, or its zip.</p>{/if}
        <div class="defs">
          {#each looked.definitions as d (d)}
            <label class="def"><input type="checkbox" checked={chosen.has(d)} onchange={(e) => { const n = new Set(chosen); if (e.currentTarget.checked) n.add(d); else n.delete(d); chosen = n; }} />{d}</label>
          {/each}
        </div>
        <h3 class="eyebrow">Licence</h3>
        {#if looked.licence}
          <p class="hint">From {looked.licence.path}. Read it before using these sounds: some libraries may not be used in recordings for sale, or must be credited.</p>
          <pre class="licence" data-licence>{looked.licence.text}</pre>
        {:else}
          <p class="hint">No licence file was found in it. Look at the library's own page before using its sounds: a free download is not always free to use.</p>
        {/if}
        <div class="acts"><button class="btn primary" type="button" disabled={!!busy || !chosen.size} onclick={bring}><PackagePlus size={16} strokeWidth={1.5} />Bring in {chosen.size === 1 ? "this" : `these ${chosen.size}`}</button>
          <button class="btn ghost" type="button" onclick={() => (looked = null)}>Cancel</button></div>
      </div>
    {/if}

    <h3 class="eyebrow">On this device</h3>
    {#each sets as s (s.id)}
      <div class="kept" data-kept-set={s.name}>
        <div class="what"><strong>{s.name}</strong><span class="hint">{s.instruments.length === 1 ? "1 instrument" : `${s.instruments.length} instruments`}, {size(s.bytes)}, {s.format.toUpperCase()}</span>
          {#if s.licence || s.says}<details class="tech"><summary>Licence</summary><pre class="licence">{s.licence?.text ?? s.says}</pre></details>{/if}
          {#if s.warnings.length}<details class="tech"><summary>Technical details</summary><ul>{#each s.warnings.slice(0, 40) as w (w)}<li>{w}</li>{/each}</ul></details>{/if}
        </div>
        <button class="btn ghost" type="button" onclick={() => drop(s.id)} title="Delete it from this device."><Trash2 size={16} strokeWidth={1.5} />Delete</button>
      </div>
    {:else}<p class="muted small">None yet.</p>{/each}
    {#if room && room.quota}<p class="hint">This app keeps {size(room.used)} on this device, of {size(room.quota)} it may.</p>{/if}
  </div>
</dialog>

<style>
  dialog { width: min(640px, 94vw); max-height: 88vh; padding: 0; border: 1px solid var(--line-popover); border-radius: var(--r-modal); background: var(--chrome); color: var(--text); box-shadow: var(--shadow-modal); }
  dialog::backdrop { background: color-mix(in oklab, var(--backdrop) 60%, transparent); }
  .head { display: flex; align-items: center; justify-content: space-between; gap: var(--s2); padding: var(--s3) var(--s4); border-bottom: 1px solid var(--line-soft); }
  .head h2 { margin: 0; font-size: var(--text-page); font-weight: 600; color: var(--text-strong); }
  .body { padding: var(--s4); display: flex; flex-direction: column; gap: var(--s3); overflow-y: auto; max-height: calc(88vh - 60px); }
  .close { flex: none; padding: 0 8px; color: var(--text-dim); }
  .acts { display: flex; flex-wrap: wrap; gap: var(--s2); }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-muted); }
  .small { font-size: var(--text-small); margin: 0; }
  .label { font-size: var(--text-control); color: var(--text-muted); }
  .found { padding: var(--s3); display: flex; flex-direction: column; gap: var(--s2); }
  .row { display: grid; grid-template-columns: 5em minmax(0, 1fr); align-items: center; gap: var(--s2); }
  .defs { max-height: 160px; overflow: auto; display: flex; flex-direction: column; gap: 2px; font-size: var(--text-small); }
  .def { display: flex; align-items: center; gap: var(--s2); overflow-wrap: anywhere; }
  .licence { margin: 0; max-height: 180px; overflow: auto; padding: var(--s2); border: 1px solid var(--line); border-radius: var(--r-ctl); background: var(--field);
    font-family: var(--font-figure); font-size: var(--text-small); white-space: pre-wrap; overflow-wrap: anywhere; }
  .kept { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--s2); padding: var(--s2) 0; border-bottom: 1px solid var(--line-soft); }
  .what { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .tech summary { cursor: pointer; font-size: var(--text-small); color: var(--text-muted); }
  .tech ul { margin: var(--s1) 0 0; padding-left: 1.2em; font-size: var(--text-small); color: var(--text-muted); }
</style>
