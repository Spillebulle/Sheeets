<script lang="ts">
  // The larger look at one doubt: the bar of the original across the top, the
  // versions of it side by side below.  It stays open from doubt to doubt,
  // so a list can be gone through here with the number keys alone.
  import { ChevronLeft, ChevronRight, X } from "@lucide/svelte";
  import DoubtChoices from "./DoubtChoices.svelte";
  import type { Choice, Look } from "../lib/choices";
  import { about } from "../lib/about";
  import { barsSaid, numberOf, type Doubt } from "../lib/doubts";
  import type { Answer } from "../lib/feedback";

  let { doubt, look, scanUrl, busy = false, left, edited = false, onchoose, onstate, oninstrument, onmove, onclose, onfix }: {
    doubt: Doubt; look: Look | null; scanUrl: string; busy?: boolean; left: number;
    /** Its bar was changed since the reading. */
    edited?: boolean;
    onchoose: (choice: Choice) => void; onstate: (state: "open" | Answer) => void; oninstrument: (key: string) => void;
    onmove: (by: 1 | -1) => void; onclose: () => void; onfix: (from: Choice | null) => void;
  } = $props();

  const said = $derived(about(doubt));
  const where = $derived(doubt.number ? barsSaid(doubt) : doubt.page ? `Page ${doubt.page}` : "The whole piece");
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div class="scrim" data-closes onclick={onclose}>
  <div class="sheet" role="dialog" aria-modal="true" aria-label={`${where}: compare`} tabindex="-1" onclick={(e) => e.stopPropagation()}>
    <header>
      <div class="grow">
        <div class="where">{#if doubt.no}<span class="dim">{numberOf(doubt)}{" · "}</span>{/if}{where}{#if doubt.page && doubt.number}<span class="dim">{" · "}page {doubt.page}</span>{/if}</div>
        <div class="what"><b>{said.title}</b> {said.text}</div>
      </div>
      <span class="figure left">{left} to answer</span>
      <button class="btn ghost nav" onclick={() => onmove(-1)} title="The doubt before (left arrow)" aria-label="The doubt before"><ChevronLeft size={20} strokeWidth={1.5} /></button>
      <button class="btn ghost nav" onclick={() => onmove(1)} title="The next doubt (right arrow)" aria-label="The next doubt"><ChevronRight size={20} strokeWidth={1.5} /></button>
      <button class="btn ghost nav" onclick={onclose} title="Close (Esc)" aria-label="Close"><X size={20} strokeWidth={1.5} /></button>
    </header>
    <div class="body">
      <DoubtChoices {doubt} {look} {scanUrl} {busy} {edited} {onchoose} {onstate} {oninstrument} {onfix} large />
    </div>
  </div>
</div>

<style>
  .scrim {
    position: fixed; inset: 0; z-index: 40; background: var(--scrim-flat);
    display: grid; place-items: center; padding: var(--s4);
  }
  .sheet {
    width: min(1100px, 100%); max-height: 100%; display: flex; flex-direction: column;
    background: var(--chrome); border: 1px solid var(--line-popover); border-radius: var(--r-modal);
    box-shadow: var(--shadow-modal); overflow: hidden;
  }
  header { display: flex; align-items: center; gap: var(--s2); padding: var(--s2) var(--s3); border-bottom: 1px solid var(--line); }
  .grow { flex: 1; min-width: 0; }
  .where { color: var(--text-strong); font-size: var(--text-heading); font-weight: 600; }
  .what { color: var(--text-muted); font-size: var(--text-small); }
  .what b { color: var(--text-strong); font-weight: 600; }
  .dim { color: var(--text-dim); font-weight: 400; }
  .left { color: var(--text-dim); white-space: nowrap; }
  .nav { width: 40px; height: 40px; padding: 0; justify-content: center; flex: none; }
  .body { padding: 0 var(--s3) var(--s3); overflow: auto; }
  @media (max-width: 700px) {
    .scrim { padding: 0; place-items: stretch; }
    .sheet { border-radius: 0; border: 0; height: 100%; }
    .left { display: none; }
  }
</style>
