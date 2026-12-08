<script lang="ts">
  import { FileUp, X } from "@lucide/svelte";
  import { api } from "../lib/client.svelte";
  import { link } from "../lib/offline/link.svelte";
  import type { Job } from "../lib/progress";
  import type { Piece } from "../lib/types";
  import JobRow from "../components/JobRow.svelte";
  import ReadChoice from "../components/ReadChoice.svelte";
  import { apart, formFor, nameOf, READ_FIELD, rememberChoice, rememberedChoice, stage, warning,
    type ReadChoice as Choice, type Staged } from "../lib/uploads";
  import { APPS, importProgress, sending, summaryLines, type Import } from "../lib/imports";
  import { deleteQuestion, removePiece, rescan } from "../lib/pieces";
  import { listed } from "../lib/library";

  let pieces: Piece[] = $state([]);
  let error = $state("");
  let busy = $state(false);
  let dragging = $state(false);
  let picker: HTMLInputElement;
  const following = new Map<string, () => void>();

  async function load() {
    try {
      pieces = listed(await api.get<Piece[]>("/api/pieces"));
      for (const piece of pieces) follow(piece);
    } catch (e) {
      error = (e as Error).message;
    }
  }

  function follow(piece: Piece) {
    const job = piece.job;
    if (!job || job.state === "done" || job.state === "failed" || following.has(job.id)) return;
    following.set(job.id, api.follow<Job>(`/api/jobs/${job.id}/events`, (_name, data) => {
      pieces = pieces.map((p) => (p.id === piece.id ? { ...p, job: data } : p));
      if (data.state === "done" || data.state === "failed") following.delete(job.id);
    }));
  }

  $effect(() => {
    void link.sent;
    load();
    loadImports();
    return () => {
      for (const stop of following.values()) stop();
      following.clear();
      stopImport?.();
    };
  });

  let chosen: Staged[] = $state([]);
  let read = $state<Choice>(rememberedChoice());
  const slow = $derived(warning(chosen.length, read));

  function keepReading(choice: Choice) {
    read = choice;
    rememberChoice(choice);
  }

  // ---- a library from another app
  let app = $state(APPS[0].id);
  const fromApp = $derived(APPS.find((a) => a.id === app) ?? APPS[0]);
  let backup = $state<File | null>(null);
  let backupPicker: HTMLInputElement | undefined = $state();
  let progressOfSend = $state<{ sent: number; total: number } | null>(null);
  let current = $state<Import | null>(null);
  let importError = $state("");
  let stopImport: (() => void) | null = null;
  const importing = $derived(progressOfSend !== null || current?.state === "receiving"
    || current?.state === "queued" || current?.state === "running");
  const shown = $derived(current ? importProgress(current) : null);
  const lines = $derived(current?.state === "done" || current?.state === "failed" ? summaryLines(current.summary ?? {}) : null);

  async function loadImports() {
    try {
      const list = await api.get<Import[]>("/api/imports");
      current = list[0] ?? null;
      if (current && current.state !== "done" && current.state !== "failed") followImport(current);
    } catch { /* an older server has no imports; the section still offers one */ }
  }

  function followImport(made: Import) {
    stopImport?.();
    stopImport = api.follow<Import>(`/api/imports/${made.id}/events`, (_name, data) => {
      current = data;
      if (data.state === "done" || data.state === "failed") {
        stopImport?.();
        stopImport = null;
        load();
      }
    });
  }

  async function bringIn() {
    if (!backup) return;
    importError = "";
    const file = backup;
    progressOfSend = { sent: 0, total: file.size };
    try {
      const query = `source=${app}&read=${READ_FIELD[read]}&name=${encodeURIComponent(file.name)}`;
      const made = await api.upload<Import>(`/api/imports?${query}`, file,
        (sent, total) => (progressOfSend = { sent, total }));
      current = made;
      backup = null;
      followImport(made);
    } catch (e) {
      importError = (e as Error).message;
    } finally {
      progressOfSend = null;
    }
  }

  function choose(files: FileList | File[] | null | undefined) {
    const { staged, refused } = stage([...(files ?? [])]);
    chosen = [...chosen, ...staged];
    error = refused.length ? `Not an original that can be read, and left out: ${refused.join(", ")}.` : "";
    if (picker) picker.value = "";
  }

  /** One after another: a refusal of one file says nothing of the next. */
  async function send() {
    busy = true;
    error = "";
    for (const { id } of [...chosen]) {
      const item = chosen.find((s) => s.id === id);
      if (!item) continue;
      item.state = "sending";
      item.error = "";
      try {
        const made = await api.post<{ piece: Piece; job: Job | null }>("/api/pieces", formFor(item, read));
        const piece = { ...made.piece, job: made.job };
        pieces = [piece, ...pieces.filter((p) => p.id !== piece.id)];
        follow(piece);
        chosen = chosen.filter((s) => s.id !== id);
      } catch (e) {
        item.state = "failed";
        item.error = (e as Error).message;
      }
    }
    busy = false;
  }

  async function again(piece: Piece) {
    error = "";
    try {
      const job = await rescan(api, piece.id);
      const queued = { ...piece, job };
      pieces = pieces.map((p) => (p.id === piece.id ? queued : p));
      follow(queued);
    } catch (e) { error = (e as Error).message; }
  }

  async function remove(piece: Piece) {
    if (!confirm(deleteQuestion(piece))) return;
    error = "";
    try {
      await removePiece(api, piece.id);
      if (piece.job) { following.get(piece.job.id)?.(); following.delete(piece.job.id); }
      pieces = pieces.filter((p) => p.id !== piece.id);
    } catch (e) { error = (e as Error).message; }
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    dragging = false;
    choose(event.dataTransfer?.files);
  }
</script>

<h1>Upload</h1>
<p class="lede">Add originals: PDFs, pictures and photos of the music, or a whole library from another app. Have them read into notation, read for their titles only, or keep them as they are to play from and write on.</p>

<div class="drop" class:dragging role="region" aria-label="Drop files here"
  ondragover={(e) => { e.preventDefault(); dragging = true; }}
  ondragleave={() => (dragging = false)} ondrop={drop}>
  <FileUp size={22} strokeWidth={1.5} />
  <p>Each PDF becomes one piece. Images chosen together are the pages of one piece.</p>
  <button class="btn {chosen.length ? "outline" : "primary"}" disabled={busy} onclick={() => picker.click()}>{chosen.length ? "Add more files…" : "Choose files…"}</button>
  <input bind:this={picker} type="file" hidden multiple
    accept="application/pdf,image/png,image/jpeg,image/tiff"
    onchange={(e) => choose((e.currentTarget as HTMLInputElement).files)} />
  {#if !chosen.length}
    <p class="hint">A book of several parts is not split yet.
      A MusicXML or other notation file is not an original to read: <a href="#/library">import it from the Library</a>.</p>
  {/if}
</div>

{#if chosen.length}
  <div class="card chosen">
    {#each chosen as item (item.id)}
      <div class="item">
        <div class="grow">
          <input class="field" placeholder={nameOf(item.files[0])} bind:value={item.title} disabled={busy} aria-label={`Title of ${item.files[0].name}`} />
          <div class="hint">
            {#if item.files.length > 1}{item.files.length} images, {item.files[0].name} first
              <button class="btn ghost small" disabled={busy} onclick={() => (chosen = apart(chosen, item.id))}>Make each a piece</button>
            {:else}{item.files[0].name}{/if}
          </div>
          {#if item.error}<p class="error">{item.error}</p>{/if}
        </div>
        {#if item.state === "sending"}<span class="hint">Sending…</span>
        {:else}<button class="btn ghost" disabled={busy} onclick={() => (chosen = chosen.filter((s) => s.id !== item.id))} title="Leave this one out" aria-label={`Leave out ${item.files[0].name}`}><X size={16} strokeWidth={1.5} /></button>{/if}
      </div>
    {/each}
    <div class="how">
      <div class="grow"><ReadChoice value={read} disabled={busy} onchange={keepReading} /></div>
      <button class="btn primary" disabled={busy} onclick={send}>{busy ? "Sending…" : `Upload ${chosen.length === 1 ? "1 piece" : `${chosen.length} pieces`}`}</button>
    </div>
    {#if slow}<p class="slow" role="status">{slow}</p>{/if}
  </div>
{/if}
{#if error}<p class="error">{error}</p>{/if}

<section class="bring" aria-labelledby="bring-title">
  <div class="eyebrow" id="bring-title">From another app</div>
  <div class="card from">
    <p class="intro">Bring in a whole library: every piece with its original, the drawings, stamps and notes on it, and the set lists in their order.</p>
    <div class="seg apps" role="group" aria-label="Which app">
      {#each APPS as a (a.id)}
        <button class:on={app === a.id} aria-pressed={app === a.id} disabled={importing} onclick={() => (app = a.id)}>{a.name}</button>
      {/each}
    </div>
    <p class="hint">{fromApp.how}</p>
    {#if fromApp.ready}
      <div class="pick">
        <button class="btn {backup ? "outline" : "primary"}" disabled={importing} onclick={() => backupPicker?.click()}>{backup ? "Choose another backup…" : "Choose the backup…"}</button>
        {#if backup}<span class="name">{backup.name} · {(backup.size / 2 ** 20).toFixed(1)} MB</span>{/if}
        <input bind:this={backupPicker} type="file" hidden
          onchange={(e) => { backup = (e.currentTarget as HTMLInputElement).files?.[0] ?? null; importError = ""; }} />
      </div>
      {#if backup}
        <ReadChoice value={read} disabled={importing} onchange={keepReading} />
        {#if read === "full"}<p class="slow" role="status">Reading a whole library takes a long while: several minutes a piece, one or two at a time. Every piece can be played from and written on meanwhile. Reading the titles only takes seconds, and the music can be read later, piece by piece.</p>{/if}
        <div><button class="btn primary" disabled={importing} onclick={bringIn}>Bring in the library</button></div>
      {/if}
    {/if}
    {#if progressOfSend}
      <div class="running">
        <div class="track" role="progressbar" aria-label="Sending the backup"
          aria-valuenow={Math.round((progressOfSend.sent / Math.max(progressOfSend.total, 1)) * 100)}>
          <span style:width={`${(progressOfSend.sent / Math.max(progressOfSend.total, 1)) * 100}%`}></span>
        </div>
        <span class="label">{sending(progressOfSend.sent, progressOfSend.total)}</span>
      </div>
    {:else if current && shown && importing}
      <div class="running">
        <div class="track" role="progressbar" aria-label={shown.label}
          aria-valuenow={shown.fraction === null ? undefined : Math.round(shown.fraction * 100)}>
          {#if shown.fraction !== null}<span style:width={`${shown.fraction * 100}%`}></span>{/if}
        </div>
        <span class="label">{shown.label}</span>
      </div>
    {/if}
    {#if importError}<p class="error">{importError}</p>{/if}
    {#if current && lines}
      <div class="summary" role="status">
        <div class="said">{current.state === "done" ? `Brought in from ${current.app_name}` : `The import from ${current.app_name} stopped`}
          <span class="when">· {current.filename}</span></div>
        {#if current.state === "failed"}<p class="error">{current.error}</p>{/if}
        {#if current.state === "done" || (current.summary?.pieces ?? 0) > 0}
          <ul>{#each lines.brought as line (line)}<li>{line}</li>{/each}</ul>
        {/if}
        {#if lines.left.length}
          <div class="said">Not brought over</div>
          <ul class="left">{#each lines.left as line, k (k)}<li>{line}</li>{/each}</ul>
        {/if}
      </div>
    {/if}
  </div>
</section>

<section>
  <div class="eyebrow">Pieces</div>
  {#if pieces.length}
    <div class="card list">
      {#each pieces as piece (piece.id)}
        <JobRow {piece} onrescan={() => again(piece)} ondelete={() => remove(piece)} />
      {/each}
    </div>
  {:else}
    <p class="empty">Nothing uploaded yet.</p>
  {/if}
</section>

<style>
  .drop {
    margin-top: var(--s4); max-width: 720px; padding: var(--s5);
    border: 1px dashed var(--line-dashed); border-radius: var(--r-card);
    display: flex; flex-direction: column; align-items: center; gap: var(--s3);
    color: var(--text-muted); text-align: center;
  }
  .drop.dragging { border-color: var(--accent); background: var(--accent-tint); }
  .drop p { margin: 0; }
  .chosen { margin-top: var(--s3); max-width: 720px; overflow: hidden; }
  .item, .how { display: flex; align-items: center; gap: var(--s2); padding: 10px var(--s3); border-bottom: 1px solid var(--line-soft); }
  .how { border-bottom: 0; flex-wrap: wrap; }
  .grow { flex: 1; min-width: 0; }
  .how .grow { flex: 1 1 200px; }
  .item .field { width: 100%; }
  .item .hint { margin-top: 4px; overflow: hidden; text-overflow: ellipsis; }
  .small { min-height: 0; padding: 0 6px; font-size: var(--text-small); color: var(--accent); }
  .slow { margin: 0; padding: 10px var(--s3); background: var(--dock); border-top: 1px solid var(--line-soft); color: var(--text); font-size: var(--text-control); }
  .hint { font-size: var(--text-small); color: var(--text-dim); }
  section { margin-top: var(--s5); max-width: 960px; display: flex; flex-direction: column; gap: var(--s2); }
  .bring { max-width: 720px; }
  .from { display: flex; flex-direction: column; gap: var(--s3); padding: var(--s4); }
  .from p { margin: 0; }
  .intro { color: var(--text); font-size: var(--text-control); }
  .apps { align-self: flex-start; max-width: 100%; flex-wrap: wrap; }
  .pick { display: flex; align-items: center; gap: var(--s2); flex-wrap: wrap; }
  .name { font-size: var(--text-small); color: var(--text-muted); overflow-wrap: anywhere; }
  .from .slow { padding: 10px var(--s3); border-radius: var(--r-ctl); border-top: 0; }
  .running { display: flex; flex-direction: column; gap: 6px; }
  .running .label { color: var(--text-muted); font-size: var(--text-small); font-variant-numeric: tabular-nums; }
  .summary { display: flex; flex-direction: column; gap: var(--s2); border-top: 1px solid var(--line-soft); padding-top: var(--s3); }
  .said { color: var(--text-strong); font-size: var(--text-control); }
  .when { color: var(--text-dim); font-size: var(--text-small); }
  .summary ul { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 4px; font-size: var(--text-control); }
  .summary .left { color: var(--text-muted); }
  .list { overflow: hidden; }
  .empty { color: var(--text-dim); }
</style>
