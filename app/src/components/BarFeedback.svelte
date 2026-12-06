<script lang="ts">
  // Everything a person can say about one bar, in one place: it is what the
  // page prints, it is wrong, something printed is missing from it, the page
  // is unclear, or a note.  Mounted on the Proofread page and in the editor's
  // bar panel, so there is one way to say these things and not two.
  // None of it changes the music.
  import { Check, X } from "@lucide/svelte";
  import { api } from "../lib/client.svelte";
  import { MISSING, barSentence, barState, rangeUpTo, remarkLine, withMark, withRemark, withoutRemark, type PieceFeedback, type Remark } from "../lib/feedback";
  import { Outbox, isNamed, newId, realId } from "../lib/outbox";

  let { versionId, part, measure, upTo = measure, number, feedback = null, onsay = null, heading = true }: {
    versionId: string; part: string;
    // The bar's 0-based place in the stored version; null for a bar that is
    // not stored yet (an editor's unsaved draft).
    measure: number | null; number: string;
    // The last bar of a multi-bar rest, which is answered as one.
    upTo?: number | null;
    feedback?: PieceFeedback | null;
    // Given with `feedback`: what is now said, to show, and how to send it.
    onsay?: ((next: PieceFeedback, send: () => Promise<unknown>) => void) | null;
    // false where the place it is mounted already names the bar (the editor)
    heading?: boolean;
  } = $props();

  let own = $state<PieceFeedback | null>(null);
  let error = $state("");
  let text = $state("");
  let missing = $state(false);

  const known = $derived(feedback ?? own);
  const said = $derived(known && measure !== null ? barState(known, part, measure) : null);
  const mine = $derived(known && measure !== null
    ? known.remarks.filter((r) => r.version_id === versionId && r.part === part && r.measure === measure) : []);
  const range = $derived(known && measure !== null ? rangeUpTo(known, part, upTo ?? measure) : null);
  // A bar called wrong by a doubt's answer, or on an earlier version, is put
  // right where that was said, not here.
  const wrongHere = $derived(mine.some((r) => r.kind === "wrong"));
  const lockedWrong = $derived(said?.state === "wrong" && !wrongHere);

  $effect(() => {
    if (!feedback && versionId) {
      api.get<PieceFeedback>(`/api/versions/${versionId}/feedback`)
        .then((found) => { own = found; }).catch((e) => { error = (e as Error).message; });
    }
  });

  const outbox = new Outbox(async (failed) => {
    if (failed) error = failed;
    const asked = versionId;
    try {
      const found = await api.get<PieceFeedback>(`/api/versions/${asked}/feedback`);
      if (asked === versionId && !outbox.waiting) own = found;
    } catch (e) { error ||= (e as Error).message; }
  });

  // The screen first, the server behind it (`lib/outbox.ts`).
  function say(next: PieceFeedback, send: () => Promise<unknown>) {
    error = "";
    if (onsay) onsay(next, send);
    else { own = next; outbox.send(send); }
  }
  function mark(first: number, last: number, state: "proofread" | "not" = "proofread") {
    const version = versionId, whose = part;
    if (known) say(withMark(known, whose, first, last, state),
      () => api.post(`/api/versions/${version}/proofread`, { part: whose, first, last, state }));
  }
  function remark(kind: Remark["kind"], more: { what?: string; text?: string } = {}) {
    const version = versionId, id = newId(), body = { kind, part, measure, number, ...more };
    if (known) say(withRemark(known, { id, ...body }), async () =>
      isNamed(id, (await api.post<{ id: string }>(`/api/versions/${version}/remarks`, body)).id));
  }
  function remove(id: string) {
    if (known) say(withoutRemark(known, id), () => api.del(`/api/remarks/${realId(id)}`));
  }
  const withdraw = (kind: string) => { for (const r of mine.filter((r) => r.kind === kind)) remove(r.id); };

  // Each of the three answers is a toggle: pressing the one given takes it back.
  function right() {
    if (measure === null) return;
    if (said?.state === "right" && said.how === "marked") { mark(measure, upTo ?? measure, "not"); return; }
    withdraw("wrong"); withdraw("unclear");
    mark(measure, upTo ?? measure);
  }
  function wrong() {
    if (wrongHere) withdraw("wrong"); else { withdraw("unclear"); remark("wrong"); }
  }
  function unclear() {
    if (mine.some((r) => r.kind === "unclear")) withdraw("unclear");
    else { withdraw("wrong"); remark("unclear"); }
  }
  function allTo() { if (range) mark(range.first, range.last); }
  function lacks(what: string) { remark("missing", { what }); missing = false; }
  function note() { remark("note", { text }); text = ""; }
</script>

<div class="bar-feedback">
  {#if measure === null}
    <p class="hint">Save your changes first. A bar has to be in a saved version before anything can be said about it.</p>
  {:else}
    {#if heading}<div class="where">Bar {number || measure + 1}<span class="dim">{part}</span></div>{/if}
    {#if said}<p class="hint">{barSentence(said.state, said.how)}</p>{/if}
    <div class="answers" role="group" aria-label="This bar">
      <button class="big" class:good={said?.state === "right"} aria-pressed={said?.state === "right"}
        disabled={!known || lockedWrong} onclick={right}
        title="The reading has exactly what the original prints in this bar."><Check size={18} strokeWidth={1.5} />Right</button>
      <button class="big" class:critical={said?.state === "wrong"} aria-pressed={said?.state === "wrong"}
        disabled={!known || lockedWrong} onclick={wrong}
        title="The reading does not match the original in this bar."><X size={18} strokeWidth={1.5} />Wrong</button>
      <button class="big" class:on={said?.state === "unclear"} aria-pressed={said?.state === "unclear"}
        disabled={!known || lockedWrong} onclick={unclear}
        title="The original itself does not settle it: smudged, cut off or ambiguous.">Unclear</button>
    </div>
    {#if range && measure !== null && range.first < measure && said?.state !== "right"}
      <button class="btn outline wide" onclick={allTo}
        title="Every bar from the last proofread one to this one is what the original prints. Bars you marked wrong on the way stay wrong.">
        {`Bars ${known?.bars.find((b) => b.part === part)?.numbers[range.first] || range.first + 1} to ${known?.bars.find((b) => b.part === part)?.numbers[range.last] || range.last + 1} are all right`}
      </button>
    {/if}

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
  {#if error}<p class="error">{error}</p>{/if}
</div>

<style>
  .bar-feedback { display: flex; flex-direction: column; gap: 6px; }
  .where { color: var(--text-strong); font-size: var(--text-heading); font-weight: 600; display: flex; gap: var(--s2); align-items: baseline; }
  .dim { color: var(--text-dim); font-size: var(--text-small); font-weight: 400; }
  .hint { margin: 0; color: var(--text-muted); font-size: var(--text-small); }
  .answers { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--s2); }
  /* A button's height at a desk, the house's touch row on a touch device
     (the owner on beta.5: "make the right wrong etc. buttons smaller"). */
  .big {
    min-height: var(--h-button); border-radius: var(--r-ctl); border: 1px solid var(--line);
    background: transparent; color: var(--text); font: var(--text-control) var(--font-ui);
    display: inline-flex; align-items: center; justify-content: center; gap: 6px; cursor: pointer;
  }
  :global(:where(html:not(.tablet))) .big:hover { background: var(--control-hover); }
  .big:disabled { opacity: .45; cursor: not-allowed; }
  .big.good { background: var(--good-bg); color: var(--good); border-color: var(--good); }
  .big.critical { background: var(--critical-bg); color: var(--critical); border-color: var(--critical); }
  .big.on { background: var(--caution-bg); color: var(--caution); border-color: var(--caution); }
  .wide { width: 100%; justify-content: center; min-height: var(--h-button); height: auto; white-space: normal; padding: 4px 12px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chips .btn { min-height: var(--h-button); height: auto; }
  .note { display: flex; gap: var(--s2); }
  .note .field, .note .btn { height: var(--h-field); }
  :global(html.tablet) .big, :global(html.tablet) .wide, :global(html.tablet) .chips .btn { min-height: var(--h-nav); }
  :global(html.tablet) .note .field, :global(html.tablet) .note .btn { height: var(--h-nav); }
  .said { display: flex; align-items: center; justify-content: space-between; gap: var(--s2); font-size: var(--text-small); color: var(--text); border-top: 1px solid var(--line-soft); padding-top: 6px; }
  .said .btn { height: 24px; padding: 0 6px; }
</style>
