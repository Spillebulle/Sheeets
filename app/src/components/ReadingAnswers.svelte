<script lang="ts">
  // The answers on what is selected, the same for a doubt and for
  // proofreading (the owner, 2026-12-08: "When there is a doubt, I want the
  // following buttons, and I want the same for when proofreading"):
  //   Reading is correct, or where the readings differ Reading 1 is correct,
  //   Reading 2 is correct (each with its bar drawn);
  //   Reading is wrong;
  //   I have corrected the reading, once the bar was changed since the reading
  //   outside Check's own correcting (the owner, 2026-12-10: "keep the option
  //   C ... It's nice for large changes").
  // Where the readings differ "Reading is correct" is the first of them, not a
  // button of its own beside it: one answer, one button.  "Reading is wrong"
  // leads on to correcting the bar, and where there are readings to choose
  // from, to choosing which one to start from (the owner, 2026-12-10: "first
  // select which reading was closest to start from").  Pressing the answer
  // given takes it back (the caller's to do: `onanswer` is told which).
  import { Check, FileMusic, X } from "@lucide/svelte";
  import { differsLine, type Choice } from "../lib/choices";
  import Music from "./Music.svelte";

  type Said = "right" | "wrong" | "corrected";
  let { cards = [], picked = null, state, edited = false, busy = false, count = 1, large = false, onchoose, onanswer, onfix }: {
    /** The versions of the bar where the readings differ, the reading's first; none where they agree. */
    cards?: Choice[];
    /** The card shown as chosen. */
    picked?: string | null;
    /** What is said now: right, wrong (or the suggestion, which is wrong too), corrected; anything else is nothing. */
    state: string | null;
    /** The bar was changed since the reading: "I have corrected the reading" is offered. */
    edited?: boolean;
    busy?: boolean;
    /** How many bars the answer is about. */
    count?: number;
    /** The larger view: the bars drawn taller. */
    large?: boolean;
    onchoose?: (choice: Choice) => void;
    onanswer: (said: Said) => void;
    /** Correct the bar in place, from the reading as it is (null) or from another reading's card:
     *  offered once it is said to be wrong. */
    onfix?: (from: Choice | null) => void;
  } = $props();

  const wrong = $derived(state === "wrong" || state === "suggestion");
  const bars = $derived(count > 1 ? `these ${count} bars` : "this bar");
  const showCorrected = $derived(edited || state === "corrected");
  /** The readings correcting can start from: the reading's own, and those that can be put in. */
  const starts = $derived(cards.filter((c) => c.id === "file" || c.take));

  function sub(choice: Choice): string {
    if (choice.id === "file") return "As it is now";
    return choice.take ? `${choice.label}: put this in` : `${choice.label}: seen only`;
  }
  function title(choice: Choice, i: number): string {
    if (choice.id === "file") return `The reading has what the original prints here. Nothing changes. (${i + 1})`;
    if (choice.take) return `This is what the original prints: put it in the reading. The reading as it was is kept as an earlier version, and the choice can be undone. (${i + 1})`;
    return `This is what the original prints, but it cannot be put in the reading as it is: the bar is marked as still to fix. (${i + 1})`;
  }
  const press = (said: Said) => (e: MouseEvent) => { e.stopPropagation(); onanswer(said); };
  const fix = (from: Choice | null) => (e: MouseEvent) => { e.stopPropagation(); onfix?.(from); };
</script>

<div class="answers" data-answers>
  {#if cards.length}
    <div class="cards" role="group" aria-label="The readings of this bar">
      {#each cards as choice, i (choice.id)}
        <button class="choice" class:on={picked === choice.id} aria-pressed={picked === choice.id}
          disabled={busy} title={title(choice, i)} data-choice={choice.id} data-take={choice.take ? "" : undefined}
          onclick={(e) => { e.stopPropagation(); onchoose?.(choice); }}>
          <span class="top">
            <kbd>{i + 1}</kbd>
            <span class="name">Reading {i + 1} is correct</span>
            <span class="sub">{sub(choice)}</span>
          </span>
          {#if choice.svg}
            <!-- (low enough that every answer is in sight in the sidebar on the tablet upright, 800 x 1280) -->
            <Music svg={choice.svg} most={large ? 210 : 100} />
          {:else}
            <span class="nodraw">This bar could not be drawn.</span>
          {/if}
          {#if choice.differs}<span class="diff"><i></i>{differsLine(choice.differs)}</span>{/if}
          {#if choice.note}<span class="why">{choice.note}{#if !choice.take && choice.id !== "file"} Choosing it marks the bar as still to fix.{/if}</span>{/if}
        </button>
      {/each}
    </div>
  {/if}
  <div class="row" role="group" aria-label="The reading here">
    {#if !cards.length}
      <button class="btn outline" class:on={state === "right"} aria-pressed={state === "right"} disabled={busy} data-answer="right"
        title={`The reading has exactly what the original prints in ${bars}. (1)`} onclick={press("right")}>
        <kbd>1</kbd><Check size={16} strokeWidth={1.5} />Reading is correct</button>
    {/if}
    <button class="btn outline" class:on={state === "wrong"} aria-pressed={state === "wrong"} disabled={busy} data-answer="wrong"
      title={cards.length ? "None of these is what the original prints. Correct it next, or come back to it. (0)" : `The reading does not match the original in ${bars}. Correct it next, or come back to it. (0)`}
      onclick={press("wrong")}><kbd>0</kbd><X size={16} strokeWidth={1.5} />Reading is wrong</button>
    {#if showCorrected}
      <button class="btn outline" class:on={state === "corrected"} aria-pressed={state === "corrected"} disabled={busy} data-answer="corrected"
        title={`You have changed ${bars} since it was read, and it is now what the original prints. (C)`} onclick={press("corrected")}>
        <kbd>C</kbd><FileMusic size={16} strokeWidth={1.5} />I have corrected the reading</button>
    {/if}
  </div>
  {#if wrong && !edited && onfix}
    {#if starts.length > 1}
      <div class="from" data-fix-from>
        <p class="ask">Which reading is closest to the original? Correct it from that one.</p>
        <div class="row">
          {#each starts as choice (choice.id)}
            {@const n = cards.indexOf(choice) + 1}
            <button class="btn primary" disabled={busy} onclick={fix(choice.id === "file" ? null : choice)} data-fix={choice.id}
              title={choice.id === "file" ? "Correct the reading as it is now, here." : `Put reading ${n} in, then correct it here. Undo puts the reading back as it was.`}>
              <FileMusic size={16} strokeWidth={1.5} />Correct from reading {n}</button>
          {/each}
        </div>
      </div>
    {:else}
      <button class="btn primary fix" disabled={busy} onclick={fix(null)} data-fix="file"
        title="Write what the original prints, here. Press Done when the bar matches it."><FileMusic size={16} strokeWidth={1.5} />Correct it now</button>
    {/if}
  {/if}
</div>

<style>
  /* Sized by its own width (a container): the readings side by side where
     both fit at a readable size, stacked in a narrower place (the owner on
     beta.5: "the two reading comparisons side by side instead of above each
     other"). */
  .answers { display: flex; flex-direction: column; gap: var(--s2); container-type: inline-size; }
  .cards { display: grid; gap: var(--s2); grid-template-columns: minmax(0, 1fr); }
  /* Two bars of music side by side from 320 px: each about 150 px wide, as
     wide as a bar is drawn in the reading on the tablet upright. */
  @container (min-width: 320px) {
    .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  .choice {
    display: flex; flex-direction: column; gap: 6px; text-align: left; font: inherit; color: var(--text);
    padding: 6px; cursor: pointer;
    background: var(--window); border: 1px solid var(--line); border-radius: var(--r-card);
    transition: border-color var(--t-hover), box-shadow var(--t-hover);
  }
  :global(:where(html:not(.tablet))) .choice:hover:not(:disabled) { border-color: var(--accent-dim); }
  .choice:focus-visible { outline: none; box-shadow: 0 0 0 2px var(--accent-ring); }
  /* Chosen: the neutral selected fill and a mark of the accent (house style). */
  .choice.on { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); background: var(--control); }
  .choice:disabled { opacity: .6; cursor: progress; }
  .top { display: flex; align-items: baseline; gap: 4px 6px; flex-wrap: wrap; }
  .name { color: var(--text-strong); font-size: var(--text-control); font-weight: 600; }
  /* (on a line of its own: two versions side by side keep their music level) */
  .sub { color: var(--text-dim); font-size: var(--text-tiny); flex-basis: 100%; }
  kbd {
    font-family: var(--font-figure); font-size: var(--text-tiny); line-height: 1; padding: 3px 5px;
    border: 1px solid var(--line); border-radius: var(--r-tight); color: var(--text-muted); background: var(--chrome);
  }
  .answers { --differs: oklch(0.56 0.22 350); }
  .nodraw, .why { font-size: var(--text-small); color: var(--text-muted); }
  .diff { display: flex; align-items: center; gap: 6px; font-size: var(--text-tiny); color: var(--text-muted); }
  .diff i { width: 8px; height: 8px; border-radius: 50%; background: var(--differs); display: inline-block; }
  .row { display: flex; flex-wrap: wrap; gap: var(--s2); }
  .row .btn { min-height: var(--h-button); height: auto; padding: 4px var(--s2); gap: 6px; flex: 1 1 140px; justify-content: center; white-space: normal; text-align: center; }
  .row .btn.on { background: var(--control); color: var(--text-strong); border-color: var(--accent); }
  .fix { align-self: flex-start; min-height: var(--h-button); gap: 6px; }
  .from { display: flex; flex-direction: column; gap: 6px; }
  .ask { margin: 0; font-size: var(--text-small); color: var(--text-strong); }
  /* A finger's size on a touch device: the house's touch row (--h-nav, 38 px at web scale). */
  :global(html.tablet) .row .btn, :global(html.tablet) .fix { min-height: var(--h-nav); }
  :global(html.tablet) kbd { display: none; }          /* a touch screen has no keys to hint at */
</style>
