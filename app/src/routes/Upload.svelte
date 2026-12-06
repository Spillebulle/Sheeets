<script lang="ts">
  import { FileUp, X } from "@lucide/svelte";
  import { api } from "../lib/client.svelte";
  import { link } from "../lib/offline/link.svelte";
  import type { Job } from "../lib/progress";
  import type { Piece } from "../lib/types";
  import JobRow from "../components/JobRow.svelte";
  import { apart, formFor, nameOf, stage, warning, type Staged } from "../lib/uploads";
  import { deleteQuestion, removePiece, rescan } from "../lib/pieces";

  let pieces: Piece[] = $state([]);
  let error = $state("");
  let busy = $state(false);
  let dragging = $state(false);
  let picker: HTMLInputElement;
  const following = new Map<string, () => void>();

  async function load() {
    try {
      pieces = await api.get<Piece[]>("/api/pieces");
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
    return () => { for (const stop of following.values()) stop(); following.clear(); };
  });

  let chosen: Staged[] = $state([]);
  let read = $state(remembered());
  const slow = $derived(warning(chosen.length, read));

  function remembered(): boolean {
    try { return localStorage.getItem("sheeets.upload.read") !== "0"; } catch { return true; }
  }
  function keepReading(on: boolean) {
    read = on;
    try { localStorage.setItem("sheeets.upload.read", on ? "1" : "0"); } catch { /* asked again next time */ }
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
<p class="lede">Add originals: PDFs, or pictures and photos of the music. Have them read into notation, or keep them as they are to play from and write on.</p>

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
      <div class="seg" role="group" aria-label="What to do with them">
        <button class:on={read} aria-pressed={read} disabled={busy} onclick={() => keepReading(true)}>Read the music</button>
        <button class:on={!read} aria-pressed={!read} disabled={busy} onclick={() => keepReading(false)}>Keep the original only</button>
      </div>
      <span class="hint grow">{read ? "The server turns the pages into notation you can correct, with a list of doubts." : "Nothing is read. You can have it read later."}</span>
      <button class="btn primary" disabled={busy} onclick={send}>{busy ? "Sending…" : `Upload ${chosen.length === 1 ? "1 piece" : `${chosen.length} pieces`}`}</button>
    </div>
    {#if slow}<p class="slow" role="status">{slow}</p>{/if}
  </div>
{/if}
{#if error}<p class="error">{error}</p>{/if}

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
  .list { overflow: hidden; }
  .empty { color: var(--text-dim); }
</style>
