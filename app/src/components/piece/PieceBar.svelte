<script lang="ts">
  // The piece screen's bar: back, the title and a line under it, the modes,
  // what the mode puts there, and More.  Over the page in Play (`overlay`),
  // where a tap in the middle of the page hides and shows it.
  import type { Snippet } from "svelte";
  import { ArrowLeft, MoreHorizontal } from "@lucide/svelte";
  import type { Mode } from "../../lib/piece/route";
  import ModeBar from "./ModeBar.svelte";

  let { title, sub = "", mode, modes, onmode, onback, tools, more, overlay = false, away = false }: {
    title: string; sub?: string; mode: Mode; modes: Mode[]; onmode: (to: Mode) => void; onback: () => void;
    tools?: Snippet; more?: Snippet<[() => void]>; overlay?: boolean;
    /** Moved aside, not seen: what was open in it is closed. */
    away?: boolean;
  } = $props();
  let open = $state(false);
  $effect.pre(() => { if (away) open = false; });
</script>

<svelte:window onkeydown={(e) => { if (e.key === "Escape") open = false; }} />

<header class="bar" class:overlay>
  <button class="vbtn" onclick={onback} title="Back" aria-label="Close the piece"><ArrowLeft size={22} strokeWidth={1.75} /></button>
  <div class="names">
    <div class="title">{title}</div>
    <div class="sub">{sub}</div>
  </div>
  <ModeBar {mode} {modes} {onmode} />
  {@render tools?.()}
  {#if more}
    <button class="vbtn" class:on={open} onclick={() => (open = !open)} title="The files, reading the original again, duplicating or deleting the piece" aria-label="More" aria-expanded={open} data-more><MoreHorizontal size={22} strokeWidth={1.75} /></button>
    {#if open}{@render more(() => (open = false))}{/if}
  {/if}
</header>

<style>
  /* What does not fit goes onto a second line: at 800 px upright, Play's tools
     pushed More off the screen (Task 18), and More holds the history. */
  .bar { position: relative; z-index: 14; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; background: var(--chrome); border-bottom: 1px solid var(--line);
    min-height: 60px; padding: calc(6px + var(--hole, 0px)) max(8px, env(safe-area-inset-right)) 6px max(8px, env(safe-area-inset-left)); }
  .names { flex: 1 1 160px; min-width: 0; padding: 0 6px; }
  .title { color: var(--text-strong); font-size: var(--text-page); font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sub { color: var(--text-dim); font-size: var(--text-small); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  @media (max-width: 700px) {
    .bar { flex-wrap: wrap; }
    .names { flex-basis: calc(100% - 70px); }
  }
</style>
