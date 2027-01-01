<script lang="ts">
  // "Split into separate pieces": the printed parts of a piece, which of them
  // to make pieces of, how many that makes, and how far it is.  Or only some
  // of the instruments of one of them, or of a piece that is one part (`SplitSome`).
  import { onMount } from "svelte";
  import { BookOpen, ListFilter, X } from "@lucide/svelte";
  import type { Api } from "../lib/api";
  import { over } from "../lib/over";
  import { partLine, partName, partsOf, splitOff, tickedAtFirst, type Part } from "../lib/split";
  import type { Piece } from "../lib/types";
  import SplitSome from "./SplitSome.svelte";

  let { api, piece, only = null, some = false, onclose }: {
    api: Pick<Api, "get" | "post"> & Partial<Pick<Api, "blobUrl">>; piece: Pick<Piece, "id" | "title">;
    /** The one part asked for: the others are listed, not ticked. */
    only?: string | null;
    /** The piece is one part: only some of its instruments. */
    some?: boolean;
    /** Closed: the piece to open, or null. */
    onclose: (open: string | null) => void;
  } = $props();

  let parts = $state.raw<Part[] | null>(null), unplaced = $state(0);
  let wanted = $state.raw(new Set<string>()), fresh = $state.raw(new Map<string, string>());
  let doing = $state<number | null>(null), of = $state(0), stopped = $state(false), error = $state("");
  // (the part of which only some instruments are wanted; "": the piece is one part)
  let within = $state<string | null>(null), making = $state(false);
  const inside = $derived(some ? "" : within);
  const all = $derived(!!parts && parts.every((p) => wanted.has(p.part)));
  const pieces = (n: number) => `${n} piece${n === 1 ? "" : "s"}`;

  onMount(() => {
    if (some) return;
    partsOf(api, piece.id).then((got) => { parts = got.parts; unplaced = got.unplaced; wanted = tickedAtFirst(got.parts, only); },
      (e) => (error = (e as Error).message));
  });
  function tick(part: string) {
    const next = new Set(wanted);
    if (!next.delete(part)) next.add(part);
    wanted = next;
  }
  async function make() {
    const asked = parts!.filter((p) => wanted.has(p.part)).map((p) => p.part);
    of = asked.length; doing = 0; stopped = false; error = "";
    try {
      await splitOff(api, piece.id, asked, (part, id) => {
        fresh = new Map(fresh).set(part, id); tick(part); doing = (doing ?? 0) + 1;
      }, () => stopped);
    } catch (e) { error = `${(e as Error).message}${doing ? ` ${pieces(doing)} made; the rest can be made again from here.` : ""}`; }
    finally { doing = null; }
  }
  // (being made, a press beside it does not take it away: it is stopped first)
  const close = (open: string | null = null) => { if (doing === null && !making) onclose(open); };
</script>

<div class="over-all" data-closes use:over={() => close()}>
<dialog open aria-labelledby="split-title" aria-describedby="split-line" data-split-dialog>
  <div class="hd">
    <div>
      <h2 id="split-title">{inside === null ? "Split into separate pieces" : "Only some of its instruments"}</h2>
      <p id="split-line">{#if inside !== null}One new piece with what you tick, still on this staff, with rests where only the others play. “{piece.title}” stays as it is.{:else}Each part becomes a piece of its own, with its pages of the original, its doubts and its markings. “{piece.title}” stays as it is.{/if}</p>
    </div>
    <button type="button" class="btn ghost close" disabled={doing !== null || making} onclick={() => close()} aria-label="Close" title="Close"><X size={16} strokeWidth={1.5} /></button>
  </div>
  {#if inside !== null}
    <SplitSome {api} pieceId={piece.id} part={inside || null} onback={some ? null : () => (within = null)} onbusy={(now) => (making = now)} onclose={close} />
  {:else}
  <div class="bd">
    {#if parts}
      {#if parts.length > 3}
        <label class="part every"><input type="checkbox" checked={all} disabled={doing !== null} data-split-all
          onchange={() => (wanted = all ? new Set() : new Set(parts!.map((p) => p.part)))} /><span>All {parts.length} parts</span></label>
      {/if}
      <div class="list" data-split-parts>
        {#each parts as p (p.part)}
          {@const made = fresh.get(p.part) ?? p.piece}
          <div class="part">
            <label><input type="checkbox" checked={wanted.has(p.part)} disabled={doing !== null} onchange={() => tick(p.part)} />
              <span><span class="name">{partName(p, piece.title)}</span><small>{fresh.has(p.part) ? "Made" : p.piece ? `${partLine(p)} · made before` : partLine(p)}</small></span></label>
            {#if p.choose}<button type="button" class="btn ghost" disabled={doing !== null} onclick={() => (within = p.part)} data-split-some title="Only some of its instruments, as one new piece"><ListFilter size={16} strokeWidth={1.5} />Only some…</button>{/if}
            {#if made}<button type="button" class="btn ghost" disabled={doing !== null} onclick={() => close(made)} aria-label={`Open ${p.title}`}><BookOpen size={16} strokeWidth={1.5} />Open</button>{/if}
          </div>
        {/each}
      </div>
      {#if unplaced}<p class="fact">{unplaced === 1 ? "One marking has" : `${unplaced} markings have`} no place in the reading as it is now. {unplaced === 1 ? "It stays" : "They stay"} with this piece only.</p>{/if}
    {:else if !error}<p class="fact">Looking at the parts…</p>{/if}
    {#if error}<p class="fact warn" role="alert">{error}</p>{/if}
  </div>
  <div class="ft">
    {#if doing !== null}
      <div class="far" aria-live="polite"><span class="figure">{doing} of {of} made</span>
        <div class="track" role="progressbar" aria-label="Pieces made" aria-valuemin={0} aria-valuemax={of} aria-valuenow={doing}><span style:width={`${(doing / of) * 100}%`}></span></div></div>
      <button type="button" class="btn outline" disabled={stopped} onclick={() => (stopped = true)}>{stopped ? "Stopping…" : "Stop"}</button>
    {:else}
      <button type="button" class="btn outline" onclick={() => close()}>{fresh.size ? "Done" : "Cancel"}</button>
      {#if !fresh.size || wanted.size}
        <button type="button" class="btn primary" disabled={!wanted.size} onclick={make} data-split-make>{wanted.size ? `Make ${pieces(wanted.size)}` : "Make pieces"}</button>
      {/if}
    {/if}
  </div>
  {/if}
</dialog>
</div>

<style>
  dialog { width: min(520px, 92vw); max-height: min(720px, 88vh); padding: 0; border: 1px solid var(--line-popover); border-radius: var(--r-modal);
    background: var(--chrome); color: var(--text); box-shadow: var(--shadow-modal); display: flex; flex-direction: column; }
  .hd { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--s3); padding: 20px var(--s5) var(--s3); }
  h2 { margin: 0; font-size: var(--text-page); font-weight: 600; color: var(--text-strong); }
  .hd p { margin: 4px 0 0; color: var(--text-muted); font-size: var(--text-body); }
  .close { flex: none; padding: 0 8px; color: var(--text-dim); }
  .bd { display: flex; flex-direction: column; min-height: 0; padding: 0 var(--s5) var(--s4); }
  .list { overflow: auto; min-height: 0; border-top: 1px solid var(--line-soft); }
  .part { display: flex; align-items: center; gap: var(--s2); min-height: 48px; padding: 4px 0; border-bottom: 1px solid var(--line-soft); }
  .part:last-child { border-bottom: 0; }
  .part label, .every { flex: 1; display: flex; align-items: center; gap: 12px; min-width: 0; cursor: pointer; color: var(--text); font-size: var(--text-body); }
  .every { flex: none; border: 0; }
  input { width: 20px; height: 20px; flex: none; accent-color: var(--accent); }
  label > span { min-width: 0; }
  .name { display: block; overflow-wrap: anywhere; }
  small { display: block; color: var(--text-dim); font-size: var(--text-small); }
  .part .btn { flex: none; }
  .fact { margin: var(--s2) 0 0; font-size: var(--text-small); color: var(--text-dim); }
  .fact.warn { color: var(--caution); }
  .ft { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: var(--s2); padding: var(--s3) var(--s5); border-top: 1px solid var(--line); }
  .far { flex: 1; display: flex; align-items: center; gap: var(--s3); min-width: 180px; }
  .far .track { flex: 1; }
  .figure { font-variant-numeric: tabular-nums; white-space: nowrap; font-size: var(--text-small); color: var(--text-muted); }
</style>
