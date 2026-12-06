<script lang="ts">
  // The words over and under the staff in one bar, and its rehearsal mark:
  // written, changed, moved to another bar and taken out.  Every press is an
  // edit like a changed note.  A line says a metronome mark as it is printed
  // or with the length as the palette has it: "Allegro 1/4 = 120".
  import { ArrowLeft, ArrowRight, Plus, Trash2 } from "@lucide/svelte";
  import { TEXT_KINDS, textOp, type Bar, type Op, type Said, type TextKind } from "../lib/editor";

  let { bar, note = null, measures, onact }: {
    bar: Bar;
    /** The one note that is selected in this bar: where a new text goes. */
    note?: number | null;
    measures: number;
    onact: (ops: Op[], to?: number) => void;
  } = $props();

  let drafts = $state<string[]>([]);
  let fresh = $state("");
  let kind = $state<TextKind>("tempo");
  let side = $state<"above" | "below">("above");

  // The boxes follow the file until someone types in one.
  const now = $derived(JSON.stringify([bar.id, bar.texts]));
  $effect(() => { void now; drafts = bar.texts.map((t) => t.text); });

  // As on the page from the top: over the staff the first in the file is nearest to it.
  const listed = $derived([...bar.texts.filter((t) => t.placement === "above").reverse(),
    ...bar.texts.filter((t) => t.placement !== "above")]);

  const typed = (said: Said) => (drafts[said.i] ?? "").trim();
  const change = (said: Said, fields: Record<string, unknown>) => onact([textOp(bar, { index: said.i, ...fields })]);
  const rewrite = (said: Said) => { if (typed(said) && typed(said) !== said.text) change(said, { text: typed(said) }); };
  const move = (said: Said, by: 1 | -1) => onact([textOp(bar, { index: said.i, to: bar.measure + by })], bar.measure + by);
  function write() {
    if (!fresh.trim()) return;
    onact([textOp(bar, { text: fresh.trim(), kind, placement: side, ...(note === null ? {} : { note }) })]);
    fresh = "";
  }
</script>

<div class="eyebrow group">Words and rehearsal mark</div>
{#each listed as said (said.i)}
  <div class="said" data-text={said.kind}>
    <div class="line">
      <input class="field" aria-label={`Text ${said.i + 1}`} bind:value={drafts[said.i]}
        onkeydown={(e) => { if (e.key === "Enter") rewrite(said); }} />
      <button class="btn outline" disabled={!typed(said) || typed(said) === said.text} onclick={() => rewrite(said)}>Write</button>
    </div>
    <div class="line">
      <select class="field kind" value={said.kind} aria-label="What it is" onchange={(e) => change(said, { kind: e.currentTarget.value })}>
        {#each TEXT_KINDS as k (k.kind)}<option value={k.kind}>{k.label}</option>{/each}
      </select>
      <div class="seg" role="group" aria-label="Side of the staff">
        {#each ["above", "below"] as const as where (where)}
          <button class:on={said.placement === where} aria-pressed={said.placement === where}
            onclick={() => { if (said.placement !== where) change(said, { placement: where }); }}>{where === "above" ? "Above" : "Below"}</button>
        {/each}
      </div>
      <span class="ends">
        <button class="tool" disabled={bar.measure <= 0} onclick={() => move(said, -1)} title="To the bar before" aria-label="To the bar before"><ArrowLeft size={18} strokeWidth={1.5} /></button>
        <button class="tool" disabled={bar.measure >= measures - 1} onclick={() => move(said, 1)} title="To the bar after" aria-label="To the bar after"><ArrowRight size={18} strokeWidth={1.5} /></button>
        <button class="tool danger" onclick={() => change(said, { remove: true })} title="Take this text out" aria-label="Take this text out"><Trash2 size={18} strokeWidth={1.5} /></button>
      </span>
    </div>
  </div>
{:else}
  <p class="fact dim">None in this bar.</p>
{/each}
<div class="said new">
  <div class="line">
    <input class="field" aria-label="A new text" bind:value={fresh} placeholder={TEXT_KINDS.find((k) => k.kind === kind)?.like}
      onkeydown={(e) => { if (e.key === "Enter") write(); }} />
    <button class="btn outline" disabled={!fresh.trim()} onclick={write}><Plus size={16} strokeWidth={1.5} />Write</button>
  </div>
  <div class="line">
    <select class="field kind" bind:value={kind} aria-label="What the new text is">
      {#each TEXT_KINDS as k (k.kind)}<option value={k.kind}>{k.label}</option>{/each}
    </select>
    <div class="seg" role="group" aria-label="Side of the staff for the new text">
      <button class:on={side === "above"} aria-pressed={side === "above"} onclick={() => (side = "above")}>Above</button>
      <button class:on={side === "below"} aria-pressed={side === "below"} onclick={() => (side = "below")}>Below</button>
    </div>
  </div>
</div>
<p class="fact dim">{note === null ? "A new text stands at the head of the bar. Select a note to have it there instead." : "A new text stands at the selected note."}
  A metronome mark is typed as 1/4 = 120, 1/8 = 60 or 1/4. = 72.</p>

<style>
  .group { margin-top: var(--s4); margin-bottom: var(--s2); }
  .said { display: flex; flex-direction: column; gap: 6px; padding: var(--s2) 0; border-bottom: 1px solid var(--line-soft); }
  .new { border-bottom: 0; }
  .line { display: flex; align-items: center; gap: var(--s2); flex-wrap: wrap; }
  .line > .field:first-child { flex: 1 1 160px; min-width: 0; width: auto; }
  .line > .field.kind { flex: 0 1 190px; }
  .field, .btn { height: 40px; }
  .seg button { min-height: 34px; padding: 0 12px; font-size: var(--text-control); }
  .ends { display: inline-flex; gap: 4px; margin-left: auto; }
  .tool {
    width: 40px; height: 40px; border-radius: var(--r-ctl); border: 1px solid var(--line); background: transparent;
    color: var(--text); display: inline-grid; place-items: center; cursor: pointer;
  }
  :global(:where(html:not(.tablet))) .tool:hover:not(:disabled) { background: var(--control-hover); }
  .tool:disabled { opacity: .4; cursor: not-allowed; }
  .tool.danger { color: var(--critical); }
  .fact { margin: 4px 0 0; font-size: var(--text-small); }
</style>
