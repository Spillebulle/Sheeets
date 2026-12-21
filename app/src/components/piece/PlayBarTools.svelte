<script lang="ts">
  // What Play puts in the piece's bar: the open doubts, the original or the
  // reading, go to, the set list, how the page is shown, the keys to play
  // along, listen, draw, and the whole screen.  Moved from the 0.6.2 viewer's header.
  import { Hash, Headphones, ListMusic, Maximize, Minimize, PenLine, Piano, Settings2, TriangleAlert } from "@lucide/svelte";
  import type { Panel } from "./PlayPanels.svelte";

  let { panel = $bindable(), doubts, pieceId, surface, canScore, canScan, setlist, canListen, listening, canDraw, full,
    keys = false, onkeys, onsurface, onlisten, ondraw, onfull }: {
    panel: Panel; doubts: number; pieceId: string; surface: "score" | "scan" | undefined; canScore: boolean; canScan: boolean;
    setlist: boolean; canListen: boolean; listening: boolean; canDraw: boolean; full: boolean;
    /** The keys to play along are open (`PlayKeys`). */
    keys?: boolean; onkeys?: () => void;
    onsurface: (s: "score" | "scan") => void; onlisten: () => void; ondraw: () => void; onfull: () => void;
  } = $props();
  const flip = (p: Panel) => { panel = panel === p ? null : p; };
</script>

{#if doubts}
  <a class="badge caution doubts" href={`#/piece/${pieceId}/check`} title="Bars the reading is not sure of. Check them against the original.">
    <TriangleAlert size={14} strokeWidth={1.75} />{doubts} open doubt{doubts === 1 ? "" : "s"}</a>
{/if}
<div class="seg big" role="group" aria-label="What is shown">
  <button class:on={surface === "score"} disabled={!canScore} onclick={() => onsurface("score")}>Reading</button>
  <button class:on={surface === "scan"} disabled={!canScan} onclick={() => onsurface("scan")}>Original</button>
</div>
<button class="vbtn" class:on={panel === "goto"} onclick={() => flip("goto")} title="Go to a page or a bar (G)" aria-label="Go to"><Hash size={22} strokeWidth={1.75} /></button>
{#if setlist}
  <button class="vbtn" class:on={panel === "list"} onclick={() => flip("list")} title="The set list" aria-label="The set list"><ListMusic size={22} strokeWidth={1.75} /></button>
{/if}
<button class="vbtn" class:on={panel === "view"} onclick={() => flip("view")} title="How pages are shown." aria-label="View settings"><Settings2 size={22} strokeWidth={1.75} /></button>
{#if canListen && onkeys}<button class="vbtn" class:on={keys} onclick={onkeys} title="Play along: the keys" aria-label="Instruments" aria-pressed={keys} data-keys-open><Piano size={22} strokeWidth={1.75} /></button>{/if}
{#if canListen}<button class="vbtn" class:on={listening} onclick={onlisten} title="Listen to it" aria-label="Listen to it" aria-pressed={listening} data-listen-start><Headphones size={22} strokeWidth={1.75} /></button>{/if}
<button class="vbtn" onclick={ondraw} title="Draw on the page" aria-label="Write on the page" disabled={!canDraw}><PenLine size={22} strokeWidth={1.75} /></button>
<button class="vbtn wideonly" onclick={onfull} title={full ? "Leave full screen" : "Full screen"} aria-label={full ? "Leave full screen" : "Full screen"} aria-pressed={full}>
  {#if full}<Minimize size={22} strokeWidth={1.75} />{:else}<Maximize size={22} strokeWidth={1.75} />{/if}</button>

<style>
  .doubts { display: inline-flex; align-items: center; gap: 5px; padding: 6px 10px; font-size: var(--text-small); text-decoration: none; flex: none; }
  .seg.big { flex: none; }
  .seg.big button { height: 40px; padding: 0 14px; font-size: var(--text-control); }
  .seg.big button:disabled { opacity: .4; cursor: not-allowed; }
  @media (max-width: 700px) { .wideonly { display: none; } }
</style>
