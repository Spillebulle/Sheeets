<script lang="ts">
  // What a person can say about the bars selected with no doubt shown
  // (proofreading): the answers a doubt has (`ReadingAnswers`, the owner on
  // 2026-12-08: "I want the same for when proofreading"), then something
  // printed missing from a bar, or a note.  The answers are the host's to
  // carry out (`onanswer`, Check's `sayBars`), over every bar selected and
  // the doubts on them.  None of it changes the music.
  import { X } from "@lucide/svelte";
  import { MISSING, barSentence, barState, rangeUpTo, remarkLine, withRemark, withoutRemark, withMark, type PieceFeedback, type Remark } from "../lib/feedback";
  import { isNamed, newId, realId } from "../lib/outbox";
  import { api } from "../lib/client.svelte";
  import type { BarsSaid } from "../lib/piece/checking.svelte";
  import ReadingAnswers from "./ReadingAnswers.svelte";

  let { versionId, part, measure, upTo = measure, number, feedback, onsay, answers = true, answered = null, edited = false, busy = false, onanswer, onfix }: {
    versionId: string; part: string;
    measure: number; number: string;
    /** The last bar selected (several selected together, or a multi-bar rest, answered as one). */
    upTo?: number;
    feedback: PieceFeedback;
    /** What is now said, to show, and how to send it. */
    onsay: (next: PieceFeedback, send: () => Promise<unknown>) => void;
    /** The three answers too; false where a doubt's stand above (only what is missing, and a note). */
    answers?: boolean;
    /** What is said of all the bars selected. */
    answered?: BarsSaid | null;
    edited?: boolean;
    busy?: boolean;
    onanswer?: (said: BarsSaid) => void;
    onfix?: () => void;
  } = $props();

  let text = $state("");
  let missing = $state(false);

  const many = $derived(upTo > measure);
  const said = $derived(barState(feedback, part, measure));
  const mine = $derived(feedback.remarks.filter((r) => r.version_id === versionId && r.part === part && r.measure === measure));
  const range = $derived(rangeUpTo(feedback, part, measure));
  const numberAt = (m: number) => feedback.bars.find((b) => b.part === part)?.numbers[m] || String(m + 1);

  function remark(kind: Remark["kind"], more: { what?: string; text?: string } = {}) {
    const version = versionId, id = newId(), body = { kind, part, measure, number, ...more };
    onsay(withRemark(feedback, { id, ...body }), async () =>
      isNamed(id, (await api.post<{ id: string }>(`/api/versions/${version}/remarks`, body)).id));
  }
  function remove(id: string) {
    onsay(withoutRemark(feedback, id), () => api.del(`/api/remarks/${realId(id)}`));
  }
  function allTo() {
    const version = versionId, whose = part, { first, last } = range;
    onsay(withMark(feedback, whose, first, last, "proofread"),
      () => api.post(`/api/versions/${version}/proofread`, { part: whose, first, last, state: "proofread" }));
  }
  function lacks(what: string) { remark("missing", { what }); missing = false; }
  function note() { remark("note", { text }); text = ""; }
</script>

<div class="bar-feedback">
  {#if answers}
    {#if !many}<p class="hint">{barSentence(said.state, said.how)}</p>{/if}
    <ReadingAnswers state={answered} {edited} {busy} count={upTo - measure + 1} onanswer={(s) => onanswer?.(s)} onfix={many ? undefined : onfix} />
    {#if !many && range.first < measure && said.state !== "right"}
      <button class="btn outline wide" onclick={allTo}
        title="Every bar from the last proofread one to this one is what the original prints. Bars you marked wrong on the way stay wrong.">
        {`Bars ${numberAt(range.first)} to ${numberAt(range.last)} are all correct`}
      </button>
    {/if}
  {/if}

  {#if !many}
    <button class="btn outline wide" aria-expanded={missing} onclick={() => (missing = !missing)}>
      Something printed is missing here…
    </button>
    {#if missing}
      <div class="chips">
        {#each MISSING as thing (thing.what)}
          <button class="btn" onclick={() => lacks(thing.what)}>{thing.label}</button>
        {/each}
      </div>
    {/if}

    <form class="note" onsubmit={(e) => { e.preventDefault(); if (text.trim()) note(); }}>
      <input class="field" placeholder="A note on this bar (optional)" bind:value={text} aria-label="A note on this bar" />
      <button class="btn" disabled={!text.trim()}>Add</button>
    </form>

    {#each mine.filter((r) => r.kind === "missing" || r.kind === "note") as r (r.id)}
      <div class="said">
        <span>{remarkLine(r).what}</span>
        <button class="btn ghost" title="Take this back" aria-label="Take this back" onclick={() => remove(r.id)}><X size={14} strokeWidth={1.5} /></button>
      </div>
    {/each}
  {/if}
</div>

<style>
  .bar-feedback { display: flex; flex-direction: column; gap: 6px; }
  .hint { margin: 0; color: var(--text-muted); font-size: var(--text-small); }
  .wide { width: 100%; justify-content: center; min-height: var(--h-button); height: auto; white-space: normal; padding: 4px 12px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chips .btn { min-height: var(--h-button); height: auto; }
  .note { display: flex; gap: var(--s2); }
  .note .field, .note .btn { height: var(--h-field); }
  :global(html.tablet) .wide, :global(html.tablet) .chips .btn { min-height: var(--h-nav); }
  :global(html.tablet) .note .field, :global(html.tablet) .note .btn { height: var(--h-nav); }
  .said { display: flex; align-items: center; justify-content: space-between; gap: var(--s2); font-size: var(--text-small); color: var(--text); border-top: 1px solid var(--line-soft); padding-top: 6px; }
  .said .btn { height: 24px; padding: 0 6px; }
</style>
