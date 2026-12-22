<script lang="ts">
  // A version of the piece that is not the current one, opened from its
  // history (`piece/<id>/play/v/<version>`): played as it is, with a strip
  // saying so, "Make current" and the way back.  It has an `Entries` and a
  // stand of its own (`Entries.older`, `Stand still`) over the piece's, so
  // the current version's drawing, its edit session and what is unsent stay
  // exactly as they were, and closing it frees its one drawing.  Its pages
  // count among the sixteen held (`drawing.svelte.ts`) like any other.  Only
  // Play: Edit and Check are of the current version.
  import { untrack, type Snippet } from "svelte";
  import { api } from "../../lib/client.svelte";
  import { olderLine } from "../../lib/events";
  import { Entries } from "../../lib/piece/entries.svelte";
  import type { Version } from "../../lib/types";
  import PageStack from "./PageStack.svelte";
  import PieceBar from "./PieceBar.svelte";
  import Stand from "./Stand.svelte";

  let { pieceId, versionId, title, said = "", busy = false, more, onmake, onback, onclose }: {
    pieceId: string; versionId: string; title: string;
    /** Why "Make current" did not, said in the strip. */
    said?: string;
    busy?: boolean;
    /** More, given this version (its files are this version's). */
    more: Snippet<[close: () => void, version: Version | null, open: boolean]>;
    onmake: () => void;
    /** Back to the current version. */
    onback: () => void;
    /** The piece closed, as its own back arrow does. */
    onclose: () => void;
  } = $props();

  const entries = new Entries(api, untrack(() => ({ pieceId, versionId })));
  $effect(() => () => entries.close());
  let stand: ReturnType<typeof Stand> | undefined = $state();
  let stack: ReturnType<typeof PageStack> | undefined = $state();
  const layout = $derived(stand?.layout());
  const perPage = (leaf: number) => stand!.perPage(leaf);
  const entry = $derived(entries.list[0] ?? null);
</script>

{#snippet here(close: () => void, open: boolean)}{@render more(close, entry?.version ?? null, open)}{/snippet}
{#snippet bar(play: { tools: Snippet; sub: string })}
  <PieceBar title={entry?.title || title} sub={play.sub} mode="play" modes={["play"]} onmode={() => {}} onback={onclose} tools={play.tools} more={here} overlay />
{/snippet}

<!-- The strip comes and goes with the bar (a tap on the page), as the bar does, so the foot of the
     page is never covered for good; while it is away a small word in the corner still says it. -->
{#snippet foot(shown: boolean)}
  {#if shown}
    <div class="strip" data-older-strip role="status">
      <span class="what">{olderLine(entry?.version?.created)}{#if said}<span class="why"> {said}</span>{/if}</span>
      <span class="acts">
        <button class="vbtn text" onclick={onmake} disabled={busy || !entry?.version} data-make-current
          title="Make this version the piece's current one. No version is removed.">Make current</button>
        <button class="vbtn text" onclick={onback} data-back-to-current>Back to the current version</button>
      </span>
    </div>
  {:else}
    <p class="aside" data-older-aside>Not the current version</p>
  {/if}
{/snippet}

<div class="older" data-older={versionId}>
  <Stand bind:this={stand} {entries} {stack} active still {bar} {foot}>
    {#if layout}
      <PageStack bind:this={stack} drawing={layout.drawing} arrangement="stand" leaves={layout.leaves} list={layout.list} screen={layout.screen}
        half={layout.half} fold={layout.fold} zoom={layout.zoom} {perPage} />
    {/if}
  </Stand>
</div>

<style>
  .older { position: absolute; inset: 0; z-index: 35; background: var(--backdrop); --strip: 60px; }
  .strip { position: absolute; left: 0; right: 0; bottom: 0; z-index: 12; min-height: var(--strip); display: flex; align-items: center; flex-wrap: wrap; gap: 6px 12px;
    padding: 6px max(12px, env(safe-area-inset-right)) calc(6px + env(safe-area-inset-bottom)) max(12px, env(safe-area-inset-left));
    background: var(--chrome); border-top: 1px solid var(--line); color: var(--text-strong); font: var(--text-control) var(--font-ui); box-sizing: border-box; }
  .what { flex: 1 1 260px; min-width: 0; }
  .why { color: var(--caution); }
  .acts { display: flex; gap: 6px; flex-wrap: wrap; }
  .aside { position: absolute; left: max(10px, env(safe-area-inset-left)); bottom: calc(10px + env(safe-area-inset-bottom)); z-index: 12; margin: 0; padding: 4px 10px;
    border-radius: 999px; border: 1px solid var(--line-popover); background: var(--popover); color: var(--text-muted); font-size: var(--text-small); pointer-events: none; }
  /* What the stand says at the foot of its page stands above the strip while it shows. */
  :global(.older:has([data-older-strip]) .viewer .pill:not(.quiet)) { bottom: calc(60px + 14px); }
</style>
