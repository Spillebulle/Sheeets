<script lang="ts">
  // What a person can say about the bars selected with no doubt shown
  // (proofreading): the answers a doubt has (`ReadingAnswers`, the owner on
  // 2026-12-08: "I want the same for when proofreading"), at the top; what is
  // said of the bar; the host's pictures (`children`); then, quieter,
  // something printed missing from a bar, or a note.  The answers are the
  // host's to carry out (`onanswer`, Check's `sayBars`), over every bar
  // selected and the doubts on them.  "Bars 1 to N are all correct" went:
  // selecting several bars does it, with the same answers (the owner: the
  // two "feel like duplicates").  None of it changes the music.
  import type { Snippet } from "svelte";
  import { X } from "@lucide/svelte";
  import { MISSING, barSentence, barState, remarkLine, withRemark, withoutRemark, type PieceFeedback, type Remark } from "../lib/feedback";
  import { isNamed, newId, realId } from "../lib/outbox";
  import { api } from "../lib/client.svelte";
  import type { BarsSaid } from "../lib/piece/checking.svelte";
  import ReadingAnswers from "./ReadingAnswers.svelte";

  let { versionId, part, measure, upTo = measure, number, feedback, onsay, answers = true, answered = null, edited = false, busy = false, onanswer, onfix, children }: {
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
    /** What the host shows between the answers and the rest: the original's bar. */
    children?: Snippet;
  } = $props();

  let text = $state("");
  let missing = $state(false);

  const many = $derived(upTo > measure);
  const said = $derived(barState(feedback, part, measure));
  const mine = $derived(feedback.remarks.filter((r) => r.version_id === versionId && r.part === part && r.measure === measure));

  function remark(kind: Remark["kind"], more: { what?: string; text?: string } = {}) {
    const version = versionId, id = newId(), body = { kind, part, measure, number, ...more };
    onsay(withRemark(feedback, { id, ...body }), async () =>
      isNamed(id, (await api.post<{ id: string }>(`/api/versions/${version}/remarks`, body)).id));
  }
  function remove(id: string) {
    onsay(withoutRemark(feedback, id), () => api.del(`/api/remarks/${realId(id)}`));
  }
  function lacks(what: string) { remark("missing", { what }); missing = false; }
  function note() { remark("note", { text }); text = ""; }
</script>

<div class="bar-feedback">
  {#if answers}
    <ReadingAnswers state={answered} {edited} {busy} count={upTo - measure + 1} onanswer={(s) => onanswer?.(s)} onfix={many ? undefined : onfix} />
    {#if !many}<p class="hint">{barSentence(said.state, said.how)}</p>{/if}
  {/if}
  {@render children?.()}

  {#if !many}
    <button class="btn ghost quiet" aria-expanded={missing} onclick={() => (missing = !missing)} data-missing>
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
  /* Secondary to the answers: a quiet line, not a button the width of the sidebar. */
  .quiet { align-self: flex-start; min-height: var(--h-button); height: auto; white-space: normal; padding: 4px 6px; margin-left: -6px;
    color: var(--text-muted); font-size: var(--text-small); }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chips .btn { min-height: var(--h-button); height: auto; }
  .note { display: flex; gap: var(--s2); }
  .note .field, .note .btn { height: var(--h-field); }
  :global(html.tablet) .quiet, :global(html.tablet) .chips .btn { min-height: var(--h-nav); }
  :global(html.tablet) .note .field, :global(html.tablet) .note .btn { height: var(--h-nav); }
  .said { display: flex; align-items: center; justify-content: space-between; gap: var(--s2); font-size: var(--text-small); color: var(--text); border-top: 1px solid var(--line-soft); padding-top: 6px; }
  .said .btn { height: 24px; padding: 0 6px; }
</style>
