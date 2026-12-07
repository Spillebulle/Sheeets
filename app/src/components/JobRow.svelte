<script lang="ts">
  import { BookOpen, ChevronRight, RotateCw, Trash2 } from "@lucide/svelte";
  import { origin } from "../lib/library";
  import { canRescan } from "../lib/pieces";
  import { describe } from "../lib/progress";
  import { full, relative } from "../lib/time";
  import type { Piece } from "../lib/types";

  let { piece, onrescan, ondelete }: {
    piece: Piece; onrescan?: () => void; ondelete?: () => void;
  } = $props();
  const shown = $derived(piece.job ? describe(piece.job) : { label: "", fraction: null });
  const state = $derived(piece.job?.state ?? "kept");
  // Read for its titles only, and not yet for its music: it can be read in full.
  const titlesOnly = $derived(piece.job?.mode === "front" && !piece.current_version_id);
  const readable = $derived(!piece.current_version_id && !piece.unsent
    && (!piece.job || (titlesOnly && (state === "done" || state === "failed"))));
  const pages = $derived(!piece.uploads.length ? origin(piece) : piece.uploads.length === 1 ? piece.uploads[0].filename
    : `${piece.uploads.length} images`);
</script>

<div class="row">
  <span class="dot" class:good={state === "done"} class:critical={state === "failed"}
    class:caution={state === "running"}></span>
  <div class="grow">
    <div class="title">{piece.title}</div>
    <div class="meta"><span title={full(piece.created)}>{relative(piece.created)}</span> · {pages}{#if piece.unsent}{" · On this device only, sent when the server can be reached"}{:else if state === "kept" && !piece.current_version_id}{" · Original only, not read"}{:else if titlesOnly && state === "done"}{" · Titles read, the music not yet"}{/if}</div>
    {#if state === "running" || state === "queued"}
      <div class="progress">
        <div class="track" role="progressbar" aria-label={shown.label}
          aria-valuenow={shown.fraction === null ? undefined : Math.round(shown.fraction * 100)}>
          {#if shown.fraction !== null}<span style:width={`${shown.fraction * 100}%`}></span>{/if}
        </div>
        <span class="label">{shown.label}</span>
      </div>
    {:else if state === "failed"}
      <p class="error">{shown.label}</p>
    {/if}
  </div>
  <div class="actions">
    {#if onrescan && piece.job && canRescan(piece) && !readable}
      <button class="btn ghost icon" onclick={onrescan} title="Read again with the engines as they are now"
        aria-label={`Read ${piece.title} again`}><RotateCw size={16} strokeWidth={1.5} /></button>
    {/if}
    {#if onrescan && readable}
      <button class="btn outline" onclick={onrescan} title="Read the original into notation.">Read the music</button>
    {/if}
    {#if ondelete}
      <button class="btn ghost icon" onclick={ondelete} title="Delete this piece"
        aria-label={`Delete ${piece.title}`}><Trash2 size={16} strokeWidth={1.5} /></button>
    {/if}
    {#if !piece.current_version_id && piece.uploads.length && !piece.unsent}
      <a class="btn outline" href={`#/piece/${piece.id}/play`} title="Open the original on the stand"><BookOpen size={16} strokeWidth={1.5} />Open</a>
    {:else if piece.current_version_id}
      <a class="btn outline" href={`#/piece/${piece.id}/check`}>Check<ChevronRight size={16} strokeWidth={1.5} /></a>
    {/if}
  </div>
</div>

<style>
  .row {
    display: flex; align-items: center; gap: var(--s3); min-height: var(--h-row);
    padding: 12px var(--s3); border-bottom: 1px solid var(--line-soft);
  }
  .row:last-child { border-bottom: 0; }
  .grow { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
  .title { color: var(--text-strong); font-size: var(--text-control); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .meta { color: var(--text-dim); font-size: var(--text-small); }
  .progress { display: flex; align-items: center; gap: var(--s2); }
  .track { flex: 0 0 160px; }
  .actions { display: flex; align-items: center; gap: 4px; flex: none; }
  .icon { padding: 0 8px; }
  .label { color: var(--text-muted); font-size: var(--text-small); font-variant-numeric: tabular-nums; }
</style>
