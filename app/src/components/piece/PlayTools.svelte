<script lang="ts" module>
  export type Tool = "none" | "select" | "pen" | "highlighter" | "eraser" | "text" | "stamp";
</script>

<script lang="ts">
  // Play's tray while something is being drawn on the page: the tools, the
  // colours and sizes of the one in hand, what can be done to the marking
  // picked, undo and redo, and the page buttons.  Moved from the 0.6.2
  // viewer, bodies kept.
  import {
    ChevronLeft, ChevronRight, Eraser, Hand, Highlighter, History, Layers, Minus, PenLine, Plus, Redo2, Stamp as StampIcon, Trash2, Type, Undo2,
    ZoomIn, ZoomOut,
  } from "@lucide/svelte";
  import { clampSize, newId, scaledBy, type Marking, type Placed } from "../../lib/marks";
  import type { Hint } from "../../lib/history";
  import { spanDef, stampDef } from "../../lib/stamps";
  import { HIGHLIGHTS, INKS, WIDTHS, type Settings } from "../../lib/viewer";
  import { keepOut } from "../../lib/piece/pastlayer";
  import StampArt from "../viewer/StampArt.svelte";
  import StampPicker from "../viewer/StampPicker.svelte";
  import type { Panel } from "./PlayPanels.svelte";

  let { tool = $bindable(), panel = $bindable(), settings = $bindable(), night, picked, entryOf, waiting, zoom, canUndo, canRedo,
    onundo, onredo, ondone, onact, onselect, onedittext, onzoom, onwhole, onstep, over = false }: {
    tool: Tool; panel: Panel; settings: Settings; night: boolean;
    /** Laid over the page instead of taking room from it: while the stroke
     *  that picked up the pen is drawn, the page must not move under it. */
    over?: boolean;
    /** The marking picked, and the leaf it is on. */
    picked: { p: Placed; leaf: number } | null;
    entryOf: (leaf: number) => number;
    waiting: number; zoom: number; canUndo: boolean; canRedo: boolean;
    onundo: () => void; onredo: () => void; ondone: () => void;
    onact: (entry: number, added: Marking[], removed: Marking[], hint?: Hint, page?: number | null) => void;
    onselect: (id: string | null) => void; onedittext: () => void;
    onzoom: (times: number) => void; onwhole: () => void; onstep: (by: 1 | -1) => void;
  } = $props();

  /** The tool the tray is made for: the one in hand, or while the tray rests
   *  the last one held, so that taking a tool up again changes little. */
  let last: Tool = "pen";
  const held = $derived.by<Tool>(() => (tool === "none" ? last : (last = tool)));
  const resting = $derived(tool === "none");
  const colours = $derived(held === "highlighter" ? HIGHLIGHTS : INKS);
  const colourNow = $derived(held === "highlighter" ? settings.highlight : settings.colour);

  export function removeSelected() {
    if (!picked) return;
    onact(entryOf(picked.leaf), [], [picked.p.m], "remove", picked.p.page);
    onselect(null);
  }
  function resizeSelected(factor: number) {
    if (!picked) return;
    const made = scaledBy(picked.p.m, factor);
    onact(entryOf(picked.leaf), [made], [picked.p.m], "size", picked.p.page);
    onselect(made.id);
  }
  function recolourSelected(colour: string) {
    const found = picked;
    if (!found || found.p.m.kind === "ink" && found.p.m.tool === "highlighter") return;
    if (found.p.m.colour === colour) return;
    const made = { ...found.p.m, id: newId(), colour } as Marking;
    onact(entryOf(found.leaf), [made], [found.p.m], "colour", found.p.page);
    onselect(made.id);
  }
  function pickStamp(id: string) {
    settings.stamp = id;
    tool = "stamp"; onselect(null); panel = null;
  }
  function pickColour(name: string) {
    if (tool === "highlighter") settings.highlight = name;
    else { settings.colour = name; recolourSelected(name); }
  }
  const take = (t: Tool) => { tool = t; onselect(null); panel = null; };
</script>

<!-- (kept aside while nothing is drawn: made at the press that takes up the pen it was 120 ms of that frame at x6) -->
<div class="tray" class:over class:resting aria-hidden={resting} onfocusin={(e) => { if (resting) keepOut(e, e.currentTarget); }}>
  {#if panel === "stamps" && !resting}
    <div class="stamps"><StampPicker current={settings.stamp} recent={settings.recent} onpick={pickStamp} /></div>
  {/if}
  <div class="options">
    {#if picked}
      <span class="lbl">Selected</span>
      <button class="vbtn" onclick={() => resizeSelected(1 / 1.2)} title="Smaller" aria-label="Make it smaller"><Minus size={22} strokeWidth={1.75} /></button>
      <button class="vbtn" onclick={() => resizeSelected(1.2)} title="Larger" aria-label="Make it larger"><Plus size={22} strokeWidth={1.75} /></button>
      {#if picked.p.m.kind === "text"}<button class="vbtn text" onclick={onedittext}>Edit text</button>{/if}
      <button class="vbtn" onclick={removeSelected} title="Remove it (Delete)" aria-label="Remove the selected marking"><Trash2 size={22} strokeWidth={1.75} /></button>
      <span class="sep"></span>
    {/if}
    {#if held !== "eraser"}
      {#each Object.entries(colours) as [name, c] (name)}
        <button class="swatch" class:on={colourNow === name} style:--c={night ? c.night : c.day} onclick={() => pickColour(name)}
          title={c.label} aria-label={`${c.label} ${held === "highlighter" ? "highlighter" : "ink"}`} aria-pressed={colourNow === name}></button>
      {/each}
    {/if}
    {#if held === "pen"}
      <span class="sep"></span>
      {#each WIDTHS as w}
        <button class="vbtn" class:on={settings.width === w} onclick={() => (settings.width = w)} title={`Pen width ${w}`} aria-label={`Pen width ${w}`} aria-pressed={settings.width === w}>
          <span class="nib" style:width={`${4 + w * 3.5}px`} style:height={`${4 + w * 3.5}px`}></span></button>
      {/each}
    {:else if held === "stamp" || held === "text"}
      <span class="sep"></span>
      <button class="vbtn" onclick={() => (settings.stampSize = clampSize(settings.stampSize / 1.2))} title="New ones smaller" aria-label="New stamps smaller"><Minus size={20} strokeWidth={1.75} /></button>
      <span class="lbl figure">{Math.round(settings.stampSize * 100)}%</span>
      <button class="vbtn" onclick={() => (settings.stampSize = clampSize(settings.stampSize * 1.2))} title="New ones larger" aria-label="New stamps larger"><Plus size={20} strokeWidth={1.75} /></button>
    {:else if held === "eraser"}
      <span class="lbl">Rub over a marking to remove it. Undo brings it back.</span>
    {/if}
    {#if held === "stamp"}
      <span class="sep"></span>
      {#each settings.recent.slice(0, 8) as id (id)}
        {@const def = stampDef(id)}
        <button class="vbtn recent" class:on={settings.stamp === id} onclick={() => pickStamp(id)} title={def?.label ?? spanDef(id)?.label} aria-label={def?.label ?? spanDef(id)?.label} data-recent={id}>
          {#if def}
            {@const side = Math.max(def.box[2], def.box[3], 0.9) + 0.24}
            <svg viewBox={`${def.box[0] + def.box[2] / 2 - side / 2} ${def.box[1] + def.box[3] / 2 - side / 2} ${side} ${side}`}><StampArt {def} /></svg>
          {:else}<span class="word">{spanDef(id)?.label.split(" ")[0]}</span>{/if}
        </button>
      {/each}
    {/if}
  </div>
  <div class="tools">
    <button class="vbtn solid" onclick={ondone}>Done</button>
    <span class="sep"></span>
    <button class="vbtn" class:on={tool === "select"} onclick={() => { tool = "select"; panel = null; }} title="Pick a marking to move, resize or remove" aria-label="Select and move" aria-pressed={tool === "select"}><Hand size={22} strokeWidth={1.75} /></button>
    <button class="vbtn" class:on={tool === "pen"} onclick={() => take("pen")} title="Pen" aria-label="Pen" aria-pressed={tool === "pen"}><PenLine size={22} strokeWidth={1.75} /></button>
    <button class="vbtn" class:on={tool === "highlighter"} onclick={() => take("highlighter")} title="Highlighter" aria-label="Highlighter" aria-pressed={tool === "highlighter"}><Highlighter size={22} strokeWidth={1.75} /></button>
    <button class="vbtn" class:on={tool === "eraser"} onclick={() => take("eraser")} title="Eraser" aria-label="Eraser" aria-pressed={tool === "eraser"}><Eraser size={22} strokeWidth={1.75} /></button>
    <button class="vbtn" class:on={tool === "text"} onclick={() => take("text")} title="Text: tap where it goes" aria-label="Text" aria-pressed={tool === "text"}><Type size={22} strokeWidth={1.75} /></button>
    <button class="vbtn" class:on={tool === "stamp"} onclick={() => { tool = "stamp"; panel = panel === "stamps" ? null : "stamps"; }} title="Stamps" aria-label="Stamps" aria-pressed={tool === "stamp"}><StampIcon size={22} strokeWidth={1.75} /></button>
    <span class="sep"></span>
    <button class="vbtn" onclick={onundo} disabled={!canUndo} title="Undo (Ctrl+Z)" aria-label="Undo"><Undo2 size={22} strokeWidth={1.75} /></button>
    <button class="vbtn" onclick={onredo} disabled={!canRedo} title="Redo (Ctrl+Y)" aria-label="Redo"><Redo2 size={22} strokeWidth={1.75} /></button>
    <button class="vbtn" class:on={panel === "history"} onclick={() => (panel = panel === "history" ? null : "history")} title="History: everything done, and back to any of it" aria-label="History"><History size={22} strokeWidth={1.75} /></button>
    <button class="vbtn" class:on={panel === "layers"} onclick={() => (panel = panel === "layers" ? null : "layers")} title="Layers, and clear a page." aria-label="Layers"><Layers size={22} strokeWidth={1.75} /></button>
    <span class="grow"></span>
    {#if waiting}<span class="lbl figure" title="Changes not yet on the server">{waiting} to send</span>{/if}
    <button class="vbtn mouse" onclick={() => onzoom(1 / 1.5)} disabled={zoom === 1} title="Further away" aria-label="Zoom out"><ZoomOut size={22} strokeWidth={1.75} /></button>
    <button class="vbtn figure" onclick={onwhole} disabled={zoom === 1} title="The whole page" aria-label="The whole page">{Math.round(zoom * 100)}%</button>
    <button class="vbtn mouse" onclick={() => onzoom(1.5)} title="Closer. Two fingers do it too." aria-label="Zoom in"><ZoomIn size={22} strokeWidth={1.75} /></button>
    <span class="sep"></span>
    <button class="vbtn" onclick={() => onstep(-1)} title="Previous page" aria-label="Previous page"><ChevronLeft size={24} strokeWidth={1.75} /></button>
    <button class="vbtn" onclick={() => onstep(1)} title="Next page" aria-label="Next page"><ChevronRight size={24} strokeWidth={1.75} /></button>
  </div>
</div>

<style>
  :global(html.tablet) .mouse { display: none; }  /* two fingers do it */
  /* An upright tablet has room for the tools and the page buttons and no more. */
  @media (max-width: 900px) { .tray .tools .sep, .tray .tools .lbl { display: none; } }
  .tray { flex: none; background: var(--chrome); border-top: 1px solid var(--line); display: flex; flex-direction: column;
    padding-bottom: env(safe-area-inset-bottom); z-index: 11; max-height: 70%; }
  .tray.over { position: absolute; left: 0; right: 0; bottom: 0; }
  .tray.resting { position: absolute; left: 0; right: 0; bottom: 0; translate: 0 -300vh; }
  .stamps { padding: var(--s2) var(--s3); border-bottom: 1px solid var(--line-soft); max-height: 44vh; display: flex; min-height: 0; }
  .stamps :global(.picker) { flex: 1; }
  .options, .tools { display: flex; align-items: center; gap: 4px; padding: 6px 8px; overflow-x: auto; scrollbar-width: none; }
  .options { border-bottom: 1px solid var(--line-soft); min-height: 60px; }
  .sep { width: 1px; height: 28px; background: var(--line); flex: none; margin: 0 4px; }
  .grow { flex: 1; }
  .lbl { color: var(--text-dim); font-size: var(--text-small); padding: 0 6px; white-space: nowrap; }
  .swatch { flex: none; width: 48px; height: 48px; border-radius: 50%; border: 0; background: transparent; cursor: pointer; display: grid; place-items: center; }
  .swatch::after { content: ""; width: 30px; height: 30px; border-radius: 50%; background: var(--c); box-shadow: 0 0 0 1px var(--line); }
  .swatch.on::after { box-shadow: 0 0 0 3px var(--chrome), 0 0 0 5px var(--accent); }
  .nib { border-radius: 50%; background: var(--text-strong); display: block; }
  .recent { padding: 4px; }
  .recent svg { width: 36px; height: 36px; overflow: visible; }
  .recent .word { font-size: var(--text-tiny); }
</style>
