<script lang="ts">
  // Bringing in a sample library: a folder or a zip of an SFZ or Decent
  // Sampler library, or a soundfont (SF2, SF3).  What it holds and what its
  // licence says are shown before anything is kept; then its instruments are
  // kept on this device, in the list with the app's own, and sent to the
  // account on the server for its other devices (`sampler/sync.ts`).
  import { FileArchive, FolderOpen, PackagePlus, Trash2, X } from "@lucide/svelte";
  import { onDestroy, onMount } from "svelte";
  import type { Look } from "../../lib/sampler/bring";
  import type { Row } from "../../lib/sampler/raw";
  import { noteOf } from "../../lib/sampler/zones";
  import { noteName } from "../../lib/midi";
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
  // plain recordings with no instrument file: laid out by their names, to be put right
  let rows = $state<Row[]>([]);
  let pitched = $state(true);
  let room = $state<{ used: number; quota: number } | null>(null);
  // the account's libraries on the server: how much they hold, how sending goes
  let held = $state<{ bytes: number; limit: number } | null>(null);
  let sending = $state("");
  let unsent = $state("");
  const told = (sent: number, total: number, what: string) => { sending = sent < total ? `Sending ${what} to the server: ${size(sent)} of ${size(total)}` : ""; };
  let listening = false;

  onMount(() => { box?.showModal(); refresh().then(sync); });
  onDestroy(() => { if (listening) import("../../lib/sampler/sync").then((s) => s.listeners.delete(told)); });

  async function refresh() {
    const store = await import("../../lib/sampler/store");
    sets = await store.listSets().catch(() => []);
    room = await store.room();
  }

  /** The device's libraries made the account's, sending what is new. */
  async function sync() {
    try {
      const s = await import("../../lib/sampler/sync");
      if (!listening) { s.listeners.add(told); listening = true; }
      const got = await s.reconcile();
      held = { bytes: got.bytes, limit: got.limit };
      unsent = got.failed ?? "";
      if (got.changed) { await refresh(); onchanged(); }
    } catch (e) { unsent = `Not sent to the server: ${(e as Error).message}`; }
    finally { sending = ""; }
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
      rows = [];
      if (!lk.definitions.length && lk.kontakt.length) throw new Error("This is a Kontakt library. Its files are locked to Kontakt and cannot be read here. Play it through Kontakt or Komplete Kontrol instead: choose that program's port under MIDI, MIDI out, and score playback and the keys here go to it.");
      if (!lk.definitions.length && !lk.audio.length) throw new Error("Nothing in it is an instrument or a recording: no .sfz, .sf2, .sf3 or .dspreset file, and no WAV, AIFF or FLAC.");
      if (!lk.definitions.length) {
        const { layOut, looksPitched } = await import("../../lib/sampler/raw");
        rows = layOut(lk.audio);
        pitched = looksPitched(rows);
      }
      looked = lk;
      chosen = new Set(lk.definitions);
      name = setName(files, one?.name ?? (lk.definitions[0] ?? lk.audio[0] ?? "").split("/").pop() ?? "");
    } catch (e) { error = (e as Error).message; }
    finally { busy = ""; }
  }

  async function bring() {
    if (!looked) return;
    error = "";
    try {
      const { bringIn, bringRaw } = await import("../../lib/sampler/bring");
      if (rows.length) {
        busy = "Keeping the recordings on this device";
        await bringRaw(looked, $state.snapshot(rows) as Row[], name, pitched);
        busy = ""; looked = null; rows = [];
        await refresh(); onchanged(); sync();
        return;
      }
      const set = await bringIn(looked, looked.definitions.filter((d) => chosen.has(d)), name, (what) => (busy = what));
      busy = "";
      looked = null;
      await refresh();
      onchanged();
      sync();
      if (set.warnings.length) error = `Brought in. ${set.warnings.length} things in it are not used here; the list is under Technical details below.`;
    } catch (e) { error = (e as Error).message; busy = ""; }
  }

  async function drop(set: KeptSet) {
    error = "";
    try { await (await import("../../lib/sampler/sync")).forget(set); }
    catch (e) { error = `${set.name} was not deleted: ${(e as Error).message} It is on the server, so it would come back.`; return; }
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
    <p class="hint">Bring in a sample library, free or bought, as instruments to play here and to give parts in score playback: SFZ and Decent Sampler libraries (choose the folder, or its zip), soundfonts (SF2, SF3), or a folder of plain recordings (WAV, AIFF, FLAC), laid out by their names. Kontakt libraries are locked to Kontakt: play them through it with MIDI out. The sounds are kept on this device and in your account on the server, where only you can reach them: your other devices fetch an instrument's recordings the first time it is played.</p>
    <div class="acts">
      <button class="btn outline" type="button" disabled={!!busy} onclick={() => folder?.click()}><FolderOpen size={16} strokeWidth={1.5} />Choose a folder</button>
      <button class="btn outline" type="button" disabled={!!busy} onclick={() => file?.click()}><FileArchive size={16} strokeWidth={1.5} />Choose a zip or a soundfont</button>
      <input bind:this={folder} type="file" webkitdirectory multiple hidden onchange={(e) => picked(e.currentTarget.files)} />
      <input bind:this={file} type="file" accept=".zip,.sf2,.sf3,.sfz,.dspreset,.nki,.nkx" hidden onchange={(e) => picked(e.currentTarget.files)} />
    </div>
    {#if busy || sending}<p class="hint" aria-live="polite">{busy || sending}</p>{/if}
    {#if error}<p class="error" role="alert">{error}</p>{/if}

    {#if looked}
      <div class="card found" data-bring-found>
        <div class="row"><label class="label" for="bring-name">Name</label><input id="bring-name" class="field" bind:value={name} maxlength="80" /></div>
        {#if rows.length}
          <p class="hint">{looked.files.size} files, {size(looked.bytes)}, and no instrument file: {rows.length} recordings, laid out by their names. Put right any note, layer (1 the softest) or take that is wrong before bringing them in.</p>
          <div class="row"><span class="label" id="raw-on">Played on</span>
            <div class="seg" role="radiogroup" aria-labelledby="raw-on">
              <button type="button" role="radio" aria-checked={pitched} class:on={pitched} onclick={() => (pitched = true)}>Keys</button>
              <button type="button" role="radio" aria-checked={!pitched} class:on={!pitched} onclick={() => (pitched = false)}>Pads</button>
            </div></div>
          <div class="rawlist" data-raw-rows>
            <div class="rawrow head"><span>Recording</span><span>Note</span><span>Layer</span><span>Take</span></div>
            {#each rows as r, k (r.path)}
              <div class="rawrow" class:none={r.note === null}>
                <span class="file" title={r.path}>{r.path.split("/").pop()}</span>
                <input class="field" value={r.note === null ? "" : noteName(r.note)} aria-label={`Note of ${r.path}`} placeholder="C4"
                  onchange={(e) => { const n = noteOf(e.currentTarget.value); rows[k].note = n === null || n < 0 || n > 127 ? null : n; e.currentTarget.value = rows[k].note === null ? "" : noteName(rows[k].note!); }} />
                <input class="field" type="number" min="1" max="16" value={r.layer} aria-label={`Layer of ${r.path}`} onchange={(e) => (rows[k].layer = Math.max(1, Math.min(16, Number(e.currentTarget.value) || 1)))} />
                <input class="field" type="number" min="1" max="16" value={r.take} aria-label={`Take of ${r.path}`} onchange={(e) => (rows[k].take = Math.max(1, Math.min(16, Number(e.currentTarget.value) || 1)))} />
              </div>
            {/each}
          </div>
          {#if rows.some((r) => r.note === null)}<p class="hint">{rows.filter((r) => r.note === null).length} recordings have no note and are left out.</p>{/if}
        {:else}
        <p class="hint">{looked.files.size} files, {size(looked.bytes)}. {looked.definitions.length === 1 ? "One instrument file" : `${looked.definitions.length} instrument files`}:</p>
        {#if lone}<p class="error">This is an SFZ file on its own, without its recordings. Choose the folder it is in, or its zip.</p>{/if}
        <div class="defs">
          {#each looked.definitions as d (d)}
            <label class="def"><input type="checkbox" checked={chosen.has(d)} onchange={(e) => { const n = new Set(chosen); if (e.currentTarget.checked) n.add(d); else n.delete(d); chosen = n; }} />{d}</label>
          {/each}
        </div>
        {/if}
        {#if looked.kontakt.length}<p class="hint">It also holds Kontakt files, which are locked to Kontakt and are left out: play those through Kontakt or Komplete Kontrol with MIDI out.</p>{/if}
        <h3 class="eyebrow">Licence</h3>
        {#if looked.licence}
          <p class="hint">From {looked.licence.path}. Read it before using these sounds: some libraries may not be used in recordings for sale, or must be credited.</p>
          <pre class="licence" data-licence>{looked.licence.text}</pre>
        {:else}
          <p class="hint">No licence file was found in it. Look at the library's own page before using its sounds: a free download is not always free to use.</p>
        {/if}
        <p class="hint">A library you bought is usually licensed for your own use on your own devices. What is brought in here is kept on this device and in your own account on the server, for your other devices: it is never shared with anyone.</p>
        <div class="acts"><button class="btn primary" type="button" disabled={!!busy || (rows.length ? !rows.some((r) => r.note !== null) : !chosen.size)} onclick={bring}><PackagePlus size={16} strokeWidth={1.5} />{rows.length ? "Bring in as one instrument" : `Bring in ${chosen.size === 1 ? "this" : `these ${chosen.size}`}`}</button>
          <button class="btn ghost" type="button" onclick={() => { looked = null; rows = []; }}>Cancel</button></div>
      </div>
    {/if}

    <h3 class="eyebrow">Your libraries</h3>
    {#each sets as s (s.id)}
      <div class="kept" data-kept-set={s.name}>
        <div class="what"><strong>{s.name}</strong><span class="hint">{s.instruments.length === 1 ? "1 instrument" : `${s.instruments.length} instruments`}, {size(s.bytes)}, {s.format.toUpperCase()}{s.server === undefined ? ", not on the server yet" : ""}</span>
          {#if s.licence || s.says}<details class="tech"><summary>Licence</summary><pre class="licence">{s.licence?.text ?? s.says}</pre></details>{/if}
          {#if s.warnings.length}<details class="tech"><summary>Technical details</summary><ul>{#each s.warnings.slice(0, 40) as w (w)}<li>{w}</li>{/each}</ul></details>{/if}
        </div>
        <button class="btn ghost" type="button" onclick={() => drop(s)} title={s.server === undefined ? "Delete it from this device." : "Delete it from this device, the server and your other devices."}><Trash2 size={16} strokeWidth={1.5} />Delete</button>
      </div>
    {:else}<p class="muted small">None yet.</p>{/each}
    {#if unsent}<p class="error" role="alert">{unsent}</p>{/if}
    {#if held}<p class="hint">{held.bytes ? `Your libraries hold ${size(held.bytes)} on the server, of ${size(held.limit)} allowed.` : `Nothing is on the server yet; your libraries may hold ${size(held.limit)} there.`}</p>{/if}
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
  .rawlist { max-height: 300px; overflow: auto; display: flex; flex-direction: column; gap: 2px; font-size: var(--text-small); }
  .rawrow { display: grid; grid-template-columns: minmax(0, 1fr) 5.5em 4em 4em; gap: var(--s2); align-items: center; }
  .rawrow.head { color: var(--text-muted); font-weight: 600; position: sticky; top: 0; background: var(--chrome); }
  .rawrow .field { min-height: 0; height: 28px; padding: 0 var(--s1); font-size: var(--text-small); width: 100%; }
  .rawrow.none .file { color: var(--text-dim); }
  .file { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .defs { max-height: 160px; overflow: auto; display: flex; flex-direction: column; gap: 2px; font-size: var(--text-small); }
  .def { display: flex; align-items: center; gap: var(--s2); overflow-wrap: anywhere; }
  .licence { margin: 0; max-height: 180px; overflow: auto; padding: var(--s2); border: 1px solid var(--line); border-radius: var(--r-ctl); background: var(--field);
    font-family: var(--font-figure); font-size: var(--text-small); white-space: pre-wrap; overflow-wrap: anywhere; }
  .kept { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--s2); padding: var(--s2) 0; border-bottom: 1px solid var(--line-soft); }
  .what { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .tech summary { cursor: pointer; font-size: var(--text-small); color: var(--text-muted); }
  .tech ul { margin: var(--s1) 0 0; padding-left: 1.2em; font-size: var(--text-small); color: var(--text-muted); }
</style>
