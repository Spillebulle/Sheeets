<script lang="ts">
  import { FileUp } from "@lucide/svelte";
  import { api } from "../lib/client.svelte";
  import type { Job } from "../lib/progress";
  import type { Piece } from "../lib/types";
  import JobRow from "../components/JobRow.svelte";
  import { deleteQuestion, removePiece, rescan } from "../lib/pieces";

  let pieces: Piece[] = $state([]);
  let title = $state("");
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
    load();
    return () => { for (const stop of following.values()) stop(); following.clear(); };
  });

  async function send(files: FileList | File[]) {
    const list = [...files];
    if (!list.length) return;
    busy = true;
    error = "";
    const form = new FormData();
    for (const file of list) form.append("files", file, file.name);
    if (title.trim()) form.append("title", title.trim());
    try {
      const made = await api.post<{ piece: Piece; job: Job }>("/api/pieces", form);
      const piece = { ...made.piece, job: made.job };
      pieces = [piece, ...pieces];
      follow(piece);
      title = "";
    } catch (e) {
      error = (e as Error).message;
    } finally {
      busy = false;
      if (picker) picker.value = "";
    }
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
    if (event.dataTransfer?.files) send(event.dataTransfer.files);
  }
</script>

<h1>Upload</h1>
<p class="lede">Add a scan, a photo or a PDF. It is read on the server and comes back as MusicXML with a list of doubts.</p>

<div class="drop" class:dragging role="region" aria-label="Drop files here"
  ondragover={(e) => { e.preventDefault(); dragging = true; }}
  ondragleave={() => (dragging = false)} ondrop={drop}>
  <FileUp size={22} strokeWidth={1.5} />
  <p>Drop one PDF, or the images of one piece in page order.</p>
  <div class="controls">
    <input class="field" placeholder="Title (optional)" bind:value={title} aria-label="Title" />
    <button class="btn primary" disabled={busy} onclick={() => picker.click()}>
      {busy ? "Sending…" : "Choose files…"}
    </button>
  </div>
  <input bind:this={picker} type="file" hidden multiple
    accept="application/pdf,image/png,image/jpeg,image/tiff"
    onchange={(e) => send((e.currentTarget as HTMLInputElement).files ?? [])} />
  <p class="hint">One upload is one piece. A book of several parts is not split yet.
    A MusicXML or other notation file is not a scan: <a href="#/library">import it from the Library</a>.</p>
</div>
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
  .controls { display: flex; gap: var(--s2); width: min(480px, 100%); }
  .controls .field { flex: 1; }
  .hint { font-size: var(--text-small); color: var(--text-dim); }
  section { margin-top: var(--s5); max-width: 960px; display: flex; flex-direction: column; gap: var(--s2); }
  .list { overflow: hidden; }
  .empty { color: var(--text-dim); }
</style>
