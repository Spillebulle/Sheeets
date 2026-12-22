<script lang="ts">
  // A piece's details in the library: set them, or take what the page was
  // read as saying.  What is saved here is the person's from then on.
  import { untrack } from "svelte";
  import { afterFrame } from "../lib/after.svelte";
  import { X } from "@lucide/svelte";
  import { api } from "../lib/client.svelte";
  import { FIELDS, changes, draftOf, movementName, offers, type Draft } from "../lib/details";
  import { over } from "../lib/over";
  import type { Piece } from "../lib/types";

  let { piece, onclose, onsaved }: {
    piece: Piece; onclose: () => void; onsaved: (piece: Piece) => void;
  } = $props();

  let draft = $state<Draft>(draftOf(untrack(() => piece)));
  let error = $state("");
  let busy = $state(false);
  // The dialog in the press's own frame, its fields in the next (40 ms of
  // script at x6 on the PC, 2026-12-22); as tall from the start as it will be.
  let filled = $state(false);
  $effect(() => afterFrame(() => { filled = true; }));

  const offered = $derived(offers({ ...piece, ...draft }));
  const changed = $derived(Object.keys(changes(piece, draft)).length > 0);


  async function save(event: Event) {
    event.preventDefault();
    const body = changes(piece, draft);
    if (!Object.keys(body).length) { onclose(); return; }
    busy = true; error = "";
    try {
      const told = await api.put<Partial<Piece>>(`/api/pieces/${piece.id}`, body);
      onsaved({ ...piece, ...told });
    } catch (e) { error = (e as Error).message; }
    finally { busy = false; }
  }
</script>

<div class="over-all" data-closes use:over={onclose}>
<dialog open class:filled aria-labelledby="details-title">
  <form onsubmit={save}>
    <header>
      <h2 id="details-title">Details</h2>
      <button type="button" class="btn ghost" onclick={onclose} aria-label="Close"><X size={18} strokeWidth={1.5} /></button>
    </header>
    <p class="lede">What you set here is kept: reading the piece again does not change it.
      {#if piece.current_version_id}It is also written into the reading, as a new version.{/if}</p>
    {#if filled}
    {#each FIELDS as f (f.api)}
      {@const offer = offered.find((o) => o.api === f.api)}
      <label class="line">
        <span class="name">{f.label}{#if (piece.edited ?? []).includes(f.role)}<span class="badge" title="You set this; a later reading leaves it alone">Yours</span>{/if}</span>
        <input class="field" bind:value={draft[f.api]} maxlength={f.api === "title" ? 200 : 300} required={f.api === "title"}
          placeholder={f.api === "part" ? "Percussion 2" : f.api === "instrument" ? "Marimba, Tam-tam" : undefined} />
      </label>
      {#if !f.inFile}<p class="hint indent">Kept in the library only. What each note is played on is set in the editor.</p>{/if}
      {#if offer}
        <p class="offer">The original reads <q>{offer.text}</q>
          <button type="button" class="btn ghost" onclick={() => (draft[f.api] = offer.text)}>Use</button></p>
      {/if}
    {/each}
    {#if piece.movements?.length}
      <div class="eyebrow">Movements</div>
      <ol class="movements">
        {#each piece.movements as m, k (m.measure ?? `at-${k}`)}<li>{movementName(m, k)}</li>{/each}
      </ol>
      <p class="hint">Where a movement starts is set in the editor, at its first bar.</p>
    {/if}
    {#if error}<p class="error">{error}</p>{/if}
    <footer>
      <button type="button" class="btn outline" onclick={onclose}>Cancel</button>
      <button class="btn primary" disabled={busy || !changed}>Save</button>
    </footer>
    {/if}
  </form>
</dialog>
</div>

<style>
  dialog { width: min(560px, calc(100vw - 32px)); padding: 0; border: 1px solid var(--line); border-radius: var(--r-card);
    background: var(--chrome); color: var(--text); }
  dialog:not(.filled) { min-height: min(476px, calc(100vh - 32px)); }
  form { display: flex; flex-direction: column; gap: var(--s2); padding: var(--s4); }
  header { display: flex; align-items: center; justify-content: space-between; }
  h2 { margin: 0; font-size: var(--text-title, 18px); color: var(--text-strong); }
  .lede { margin: 0 0 var(--s2); font-size: var(--text-control); }
  .line { display: flex; align-items: center; gap: var(--s2); }
  .name { flex: 0 0 112px; font-size: var(--text-control); color: var(--text-muted); display: flex; gap: 6px; align-items: center; }
  .line .field { flex: 1; min-width: 0; }
  .offer { margin: -2px 0 2px 120px; font-size: var(--text-small); color: var(--text-dim); display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .offer q { color: var(--text); }
  .offer .btn { min-height: 0; padding: 2px 8px; color: var(--accent); }
  .movements { margin: 0; padding-left: 20px; font-size: var(--text-control); }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-dim); }
  .hint.indent { margin: -2px 0 2px 120px; }
  .eyebrow { margin-top: var(--s2); }
  footer { display: flex; justify-content: flex-end; gap: var(--s2); margin-top: var(--s2); }
  @media (max-width: 520px) {
    dialog:not(.filled) { min-height: min(547px, calc(100vh - 32px)); }
    .line { flex-direction: column; align-items: stretch; gap: 2px; }
    .name { flex: none; }
    .offer, .hint.indent { margin-left: 0; }
  }
</style>
