<script lang="ts">
  import DoubtChoices from "./DoubtChoices.svelte";
  import type { Choice, Look } from "../lib/choices";
  import { about } from "../lib/about";
  import { numberOf, taken, type Doubt } from "../lib/doubts";
  import type { Answer } from "../lib/feedback";

  let { doubt, selected, parts = 1, look, scanUrl, busy = false, waiting = false, choices = true, onselect, onstate, oninstrument, onchoose, onlarger, onfix }: {
    doubt: Doubt; selected: boolean; parts?: number; look: Look | null; scanUrl: string; busy?: boolean;
    /** Its choice waits to be sent. */
    waiting?: boolean;
    /** The choices are shown in the row when it is selected: false where they stand elsewhere (Check's sidebar, at its top). */
    choices?: boolean;
    onselect: () => void; onstate: (state: "open" | Answer) => void; oninstrument: (key: string) => void;
    onchoose: (choice: Choice) => void; onlarger: () => void; onfix: () => void;
  } = $props();

  const said = $derived(about(doubt));
  const where = $derived([
    doubt.number ? `Bar ${doubt.number}` : null,
    doubt.page ? `${doubt.number ? "page" : "Page"} ${doubt.page}` : null,
    // Its name in the file (P1) says nothing where there is only one part.
    doubt.part && parts > 1 ? `part ${doubt.part.replace(/^P(?=\d)/, "")}` : null,
  ].filter(Boolean).join(" · ") || "The whole piece");

  // What was answered, in a word, so a row says it without being opened.
  const SAID: Record<string, [string, string]> = {
    right: ["Right", "good"], wrong: ["Wrong", "critical"], suggestion: ["To fix", "critical"],
    unclear: ["Unclear", ""], corrected: ["Corrected", "good"],
  };
  const answered = $derived(taken(doubt) ? [taken(doubt) as string, "good"] : SAID[doubt.state] ?? null);
</script>

<div class="row" class:selected role="button" tabindex="0" onclick={onselect} data-doubt={doubt.index}
  onkeydown={(e) => { if (!selected && e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); e.stopPropagation(); onselect(); } }}>
  <span class="dot" class:caution={doubt.state === "open" && !doubt.resolved} class:critical={doubt.state === "wrong" || doubt.state === "suggestion"}
    class:good={doubt.state === "right" || doubt.state === "taken" || doubt.state === "corrected"}></span>
  <div class="grow">
    <div class="head">
      {#if doubt.no}<span class="figure no" title={`Doubt ${doubt.no}. The number stays the same when it is answered.`}>{numberOf(doubt)}</span>{/if}
      <span class="where">{where}</span>
      {#if doubt.resolved && !taken(doubt)}<span class="badge" title="This was dealt with during the reading.">Handled</span>{/if}
      {#if answered}<span class={`badge ${answered[1]} said`}>{answered[0]}</span>{/if}
    </div>
    <div class="what" class:strong={selected}>{said.title}</div>
    {#if selected && choices}
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
      <div onclick={(e) => e.stopPropagation()}>
        <p class="why">{said.text}</p>
        <DoubtChoices {doubt} {look} {scanUrl} {busy} {waiting} {onchoose} {onstate} {oninstrument} {onlarger} {onfix} />
        <!-- The reader's own words: for telling the developers, not for answering. -->
        <details class="words">
          <summary>Technical details</summary>
          <p class="detail">{doubt.detail}</p>
          {#each doubt.take === "instrument" ? [] : doubt.suggestions as suggestion}<p class="suggestion">{suggestion}</p>{/each}
          {#if doubt.resolved}<p class="detail">What was done: {doubt.resolved}.</p>{/if}
        </details>
      </div>
    {/if}
  </div>
</div>

<style>
  .row {
    position: relative; display: flex; align-items: flex-start; gap: var(--s2);
    padding: 6px var(--s3); border-bottom: 1px solid var(--line-soft); cursor: pointer;
  }
  /* (no hover look on a touch device: app.css says why) */
  :global(:where(html:not(.tablet))) .row:hover { background: var(--control-hover); }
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
  .no { color: var(--text-dim); font-size: var(--text-small); }
  .said { margin-left: auto; }
  .what { color: var(--text-muted); font-size: var(--text-small); }
  .what.strong { color: var(--text-strong); font-size: var(--text-control); font-weight: 600; margin-top: 2px; }
  .why { margin: 4px 0 0; color: var(--text); font-size: var(--text-small); overflow-wrap: anywhere; }
  .words { margin-top: var(--s2); }
  .words summary { cursor: pointer; font-size: var(--text-tiny); color: var(--text-dim); }
  .detail, .suggestion { margin: 6px 0 0; font-size: var(--text-small); color: var(--text); overflow-wrap: anywhere; }
  .suggestion { font-family: var(--font-figure); font-size: var(--text-tiny); color: var(--text-muted); }
  /* (two lines of text and this keep a row above the house's touch row, 38 px) */
  :global(html.tablet) .row { padding: 8px var(--s3); }
</style>
