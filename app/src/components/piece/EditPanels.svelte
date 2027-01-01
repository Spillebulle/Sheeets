<script lang="ts" module>
  /** What Edit shows beside the music. */
  export type Side = "piece" | "changes" | "bar";
</script>

<script lang="ts">
  // Beside the music in Edit, over it: the piece (its details and who plays
  // it), the changes made, and, on a piece with no original only, the bar
  // selected.  On a piece with an original a bar's facts are Check's (F15:
  // "Edit mode itself has only the music and the note tools; its Scan, Bar
  // and Doubts panels move to Check").  Moved from the 0.6.2 editor's side.
  import { clampSide, floatLimits, loadSide, saveSide } from "../../lib/sidesize";
  import ResizeHandle from "../ResizeHandle.svelte";
  // Sized by dragging its left edge; kept on this device.  Set once, on release.
  let panel: HTMLElement | undefined = $state();
  let wide = $state(loadSide("edit-panel"));
  function setWide(px: number | null) { wide = px === null ? null : clampSide(px, floatLimits(panel).min, floatLimits(panel).max); saveSide("edit-panel", wide); }
  import { CopyPlus, Plus, Trash2, X } from "@lucide/svelte";
  import type { Bar, Op } from "../../lib/editor";
  import type { EditSession } from "../../lib/piece/editsession.svelte";
  import type { Piece } from "../../lib/types";
  import EditorInstruments from "../EditorInstruments.svelte";
  import EditorPiece from "../EditorPiece.svelte";
  import EditorTexts from "../EditorTexts.svelte";

  let { session, piece, side, hasCheck, bar, line, note, onclose, onact, oninstruments, ontext, onjump, onbarop, onbarsout }: {
    session: EditSession; piece: Piece; side: Side | null; hasCheck: boolean;
    /** The bar selected and what is said of its length; the note picked in it, if one is. */
    bar: Bar | null; line: { text: string; warn: boolean } | null; note: number | null;
    onclose: () => void;
    onact: (step: Op[]) => void;
    /** An instrument put in, taken out or changed: the selection goes. */
    oninstruments: (step: Op[]) => void;
    ontext: (step: Op[], to?: number) => void;
    onjump: (measure: number) => void;
    onbarop: (op: string, fields?: Record<string, unknown>) => void;
    onbarsout: () => void;
  } = $props();

  const NAMES: Record<Side, string> = { piece: "Piece", changes: "Changes", bar: "Bar" };
  const preview = $derived(session.preview);
  const version = $derived(session.base);
  // (not yet in a version: the parts written out as pieces would leave them out)
  const unsent = $derived(session.history && session.unsent().length > 0);
</script>

{#if side && preview && version && (side !== "bar" || !hasCheck)}
  <section class="side" data-edit-panel={side} bind:this={panel} style:--panel-w={wide === null ? null : `${wide}px`}>
    <ResizeHandle edge="left" label="Edit panel" measure={() => panel?.getBoundingClientRect().width ?? 0} limits={() => floatLimits(panel)} onset={setWide} />
    <div class="side-head">
      <span class="eyebrow">{NAMES[side]}</span>
      <button class="btn ghost shut" onclick={onclose} title="Close" aria-label={`Close ${NAMES[side]}`}><X size={18} strokeWidth={1.5} /></button>
    </div>
    {#if side === "bar"}
      <div class="rows pad">
        {#if bar && line}
          <div class="bar-title">Bar {bar.number ?? bar.measure + 1}<span class="dim">{" · "}{preview.names[bar.p] || bar.part}</span>{#if bar.edited}<span class="badge">Edited</span>{/if}{#if bar.was === null}<span class="badge">New</span>{/if}</div>
          <p class="fact" class:warn={line.warn}>{line.text}</p>
          {#if bar.voices.length > 1}
            <p class="fact dim">{#each bar.voices as v, k}{k ? " · " : ""}voice {v.voice}: {v.length} quarter notes{/each}</p>
          {/if}
          {#if line.warn}<p class="fact dim">It is kept as it is. Nothing is filled in or trimmed for you.</p>{/if}
          <EditorTexts {bar} measures={preview.measures} {note} onact={ontext} />
          <div class="eyebrow group">Bars</div>
          <div class="tools">
            <button class="btn outline" onclick={() => onbarop("insert-bar", { where: "before" })}><Plus size={16} strokeWidth={1.5} />Empty bar before</button>
            <button class="btn outline" onclick={() => onbarop("insert-bar", { where: "after" })}><Plus size={16} strokeWidth={1.5} />Empty bar after</button>
            <button class="btn outline" onclick={() => onbarop("duplicate-bar")}><CopyPlus size={16} strokeWidth={1.5} />Write this bar again</button>
            <button class="btn danger" onclick={onbarsout}><Trash2 size={16} strokeWidth={1.5} />Take this bar out</button>
          </div>
          <p class="fact dim">A bar goes into, or comes out of, {preview.sheets ? "this printed part only" : "every part at this place"}. The bars after it are renumbered.</p>
        {:else}
          <p class="empty">Tap a bar in the music to see it here.</p>
        {/if}
      </div>
    {:else if side === "piece"}
      <EditorPiece front={preview.front ?? null} read={version.front_matter} numbers={preview.numbers}
        bar={bar ? { measure: bar.measure, number: bar.number ?? null } : null} {onact} {onjump}>
        <EditorInstruments pieceId={piece.id} title={piece.title} apart={!!preview.sheets} parts={preview.parts} names={preview.names} shorts={preview.shorts} unsaved={unsent} saved={session.savedId || version.id} onact={oninstruments} />
      </EditorPiece>
    {:else}
      <div class="rows pad">
        {#each preview.said as said, k}
          <p class="change"><span class="figure">{k + 1}</span>{said[0].toUpperCase()}{said.slice(1)}.</p>
        {:else}
          <p class="empty">Nothing has been changed yet. Every change is listed here, saved by itself, and can be undone.</p>
        {/each}
      </div>
    {/if}
  </section>
{/if}

<style>
  .side { position: absolute; z-index: 13; top: 8px; right: 8px; width: min(var(--panel-w, 440px), calc(100% - 16px)); max-height: calc(100% - 16px); display: flex; flex-direction: column;
    min-height: 0; background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-modal); box-shadow: var(--shadow-float); }
  .side :global(.seg button.on) { background: var(--popover-selected); }
  .side-head { flex: none; min-height: 44px; display: flex; align-items: center; gap: var(--s2); padding: 4px var(--s3); border-bottom: 1px solid var(--line); }
  .shut { margin-left: auto; height: 36px; padding: 0 8px; }
  .rows { overflow: auto; flex: 1; }
  .pad { padding: var(--s3); }
  .empty { color: var(--text-dim); padding: var(--s3); margin: 0; }
  .dim { color: var(--text-dim); font-size: var(--text-small); }
  .bar-title { color: var(--text-strong); font-size: var(--text-body); font-weight: 600; display: flex; gap: 6px; align-items: center; }
  .fact { margin: 4px 0 0; font-size: var(--text-small); color: var(--text-muted); }
  .fact.warn { color: var(--caution); }
  .group { margin-top: var(--s4); margin-bottom: var(--s2); }
  .tools { display: flex; flex-wrap: wrap; gap: var(--s2); }
  .change { margin: 0; padding: 6px 0; border-bottom: 1px solid var(--line-soft); font-size: var(--text-small); display: flex; gap: var(--s2); }
  .change .figure { color: var(--text-dim); flex: 0 0 22px; }
</style>
