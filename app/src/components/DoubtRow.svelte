<script lang="ts">
  import DoubtChoices from "./DoubtChoices.svelte";
  import type { Choice, Look } from "../lib/choices";
  import { sentence, taken, type Doubt } from "../lib/doubts";
  import type { Answer } from "../lib/feedback";

  let { doubt, selected, look, scanUrl, pieceId, busy = false, onselect, onstate, oninstrument, onchoose, onlarger, onfix }: {
    doubt: Doubt; selected: boolean; look: Look | null; scanUrl: string; pieceId: string; busy?: boolean;
    onselect: () => void; onstate: (state: "open" | Answer) => void; oninstrument: (key: string) => void;
    onchoose: (choice: Choice) => void; onlarger: () => void; onfix: () => void;
  } = $props();

  const where = $derived([
    doubt.number ? `Bar ${doubt.number}` : null,
    doubt.page ? `page ${doubt.page}` : null,
    doubt.part ? doubt.part : null,
  ].filter(Boolean).join(" · ") || "The whole piece");

  // What was answered, in a word, so a row says it without being opened.
  const SAID: Record<string, [string, string]> = {
    right: ["Right", "good"], wrong: ["Wrong", "critical"], suggestion: ["To fix", "critical"],
    unclear: ["Unclear", ""],
  };
  const said = $derived(taken(doubt) ? [taken(doubt) as string, "good"] : SAID[doubt.state] ?? null);
</script>

<div class="row" class:selected role="button" tabindex="0" onclick={onselect} data-doubt={doubt.index}
  onkeydown={(e) => { if (!selected && e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); e.stopPropagation(); onselect(); } }}>
  <span class="dot" class:caution={doubt.state === "open" && !doubt.resolved} class:critical={doubt.state === "wrong" || doubt.state === "suggestion"}
    class:good={doubt.state === "right" || doubt.state === "taken"}></span>
  <div class="grow">
    <div class="head">
      <span class="where">{where}</span>
      {#if doubt.resolved && !taken(doubt)}<span class="badge" title={`What was done: ${doubt.resolved}.`}>Handled</span>{/if}
      {#if said}<span class={`badge ${said[1]} said`}>{said[0]}</span>{/if}
    </div>
    <div class="what">{sentence(doubt)}</div>
    {#if selected}
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
      <div onclick={(e) => e.stopPropagation()}>
        <!-- Where there are pictures to choose between they say it better;
             where there are none, the reading's own words are the question. -->
        <details class="words" open={!!look && !look.choices.length}>
          <summary>What the reading said</summary>
          <p class="detail">{doubt.detail}</p>
          {#each doubt.take === "instrument" ? [] : doubt.suggestions as suggestion}<p class="suggestion">{suggestion}</p>{/each}
          {#if doubt.resolved}<p class="detail">What was done: {doubt.resolved}.</p>{/if}
        </details>
        <DoubtChoices {doubt} {look} {scanUrl} {pieceId} {busy} {onchoose} {onstate} {oninstrument} {onlarger} {onfix} />
      </div>
    {/if}
  </div>
</div>

<style>
  .row {
    position: relative; display: flex; align-items: flex-start; gap: var(--s2);
    padding: 10px var(--s3); border-bottom: 1px solid var(--line-soft); cursor: pointer;
  }
  .row:hover { background: var(--control-hover); }
  .row.selected, .row.selected:hover { background: var(--control); cursor: default; }
  .row.selected::before {
    content: ""; position: absolute; left: 0; top: 8px; bottom: 8px; width: 3px;
    border-radius: 0 2px 2px 0; background: var(--accent);
  }
  .row:focus-visible { outline: none; box-shadow: inset 0 0 0 2px var(--accent-ring); }
  .dot { margin-top: 6px; }
  .grow { flex: 1; min-width: 0; }
  .head { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .where { color: var(--text-strong); font-size: var(--text-control); }
  .said { margin-left: auto; }
  .what { color: var(--text-muted); font-size: var(--text-small); }
  .words { margin-top: 6px; }
  .words summary { cursor: pointer; font-size: var(--text-tiny); color: var(--text-dim); }
  .detail, .suggestion { margin: 6px 0 0; font-size: var(--text-small); color: var(--text); overflow-wrap: anywhere; }
  .suggestion { font-family: var(--font-figure); font-size: var(--text-tiny); color: var(--text-muted); }
  :global(html.tablet) .row { padding: 14px var(--s3); }
</style>
