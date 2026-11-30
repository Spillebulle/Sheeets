<script lang="ts">
  import { groupLabel, offer, taken, type Doubt } from "../lib/doubts";
  import { answers, type Answer } from "../lib/feedback";

  let { doubt, selected, onselect, onstate, ontake }: {
    doubt: Doubt; selected: boolean; onselect: () => void;
    onstate: (state: "open" | Answer) => void; ontake: () => void;
  } = $props();

  // Pressing the answer already given takes it back.
  const answer = (state: Answer) => onstate(doubt.state === state ? "open" : state);

  const where = $derived([
    doubt.number ? `Bar ${doubt.number}` : null,
    doubt.page ? `page ${doubt.page}` : null,
    doubt.part ? doubt.part : null,
  ].filter(Boolean).join(" · ") || "The whole piece");

  // What the doubt offers to put in the file, and what it says once taken.
  const offered = $derived(offer(doubt));
  const done = $derived(taken(doubt));
</script>

<div class="row" class:selected role="button" tabindex="0" onclick={onselect}
  onkeydown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onselect(); } }}>
  <span class="dot" class:caution={doubt.state === "open"} class:critical={doubt.state === "wrong" || doubt.state === "suggestion"}
    class:good={doubt.state === "right" || doubt.state === "taken"}></span>
  <div class="grow">
    <div class="where">{where}{#if doubt.resolved}<span class="badge" title={`What was done: ${doubt.resolved}.`}>Handled</span>{/if}</div>
    <div class="what">{groupLabel(doubt.kind)}</div>
    {#if selected}
      <p class="detail">{doubt.detail}</p>
      {#each doubt.suggestions as suggestion}<p class="suggestion">{suggestion}</p>{/each}
      {#if offered}
        <button class="btn outline take" onclick={(e) => { e.stopPropagation(); ontake(); }}
          title={offered.title}>
          {offered.label}
        </button>
      {/if}
      {#if !done}
        <div class="more" role="group" aria-label="Or">
          {#each answers(doubt) as option (option.state)}
            <button class="btn outline" class:on={doubt.state === option.state}
              aria-pressed={doubt.state === option.state} title={option.title}
              onclick={(e) => { e.stopPropagation(); answer(option.state); }}>{option.label}</button>
          {/each}
        </div>
      {/if}
    {/if}
  </div>
  {#if done}
    <span class="badge good">{done}</span>
  {:else}
    <div class="seg" role="group" aria-label="Is the reading right?">
      <button class:on={doubt.state === "right"} aria-pressed={doubt.state === "right"}
        onclick={(e) => { e.stopPropagation(); answer("right"); }}
        title="The file has what the page prints here.">Right</button>
      <button class:on={doubt.state === "wrong"} aria-pressed={doubt.state === "wrong"}
        onclick={(e) => { e.stopPropagation(); answer("wrong"); }}
        title="The file does not match the page here. It stays on the list to fix.">Wrong</button>
    </div>
  {/if}
</div>

<style>
  .row {
    position: relative; display: flex; align-items: flex-start; gap: var(--s2);
    padding: 10px var(--s3); border-bottom: 1px solid var(--line-soft); cursor: pointer;
  }
  .row:hover { background: var(--control-hover); }
  .row.selected { background: var(--control); }
  .row.selected::before {
    content: ""; position: absolute; left: 0; top: 8px; bottom: 8px; width: 3px;
    border-radius: 0 2px 2px 0; background: var(--accent);
  }
  .dot { margin-top: 6px; }
  .grow { flex: 1; min-width: 0; }
  .where { color: var(--text-strong); font-size: var(--text-control); display: flex; gap: 6px; align-items: center; }
  .what { color: var(--text-muted); font-size: var(--text-small); }
  .detail, .suggestion { margin: 6px 0 0; font-size: var(--text-small); color: var(--text); overflow-wrap: anywhere; }
  .suggestion { font-family: var(--font-figure); font-size: var(--text-tiny); color: var(--text-muted); }
  .seg, .badge.good { flex: none; }
  .take { margin-top: var(--s2); }
  .more { display: flex; flex-wrap: wrap; gap: 6px; margin-top: var(--s2); }
  .more .btn { height: 28px; font-size: var(--text-small); }
  .more .btn.on { background: var(--control); color: var(--text-strong); border-color: var(--accent); }
</style>
