<script lang="ts">
  // Everything a person can say about one bar, in one place: it is what the
  // page prints, it is wrong, something printed is missing from it, the page
  // is unclear, or a note.  Mounted on the Proofread page and in the editor's
  // bar panel, so there is one way to say these things and not two.
  // None of it changes the music.
  import { Check, X } from "@lucide/svelte";
  import { api } from "../lib/client.svelte";
  import { MISSING, barSentence, barState, rangeUpTo, remarkLine, type PieceFeedback } from "../lib/feedback";

  let { versionId, part, measure, number, feedback = null, onchange = () => {}, heading = true }: {
    versionId: string; part: string;
    // The bar's 0-based place in the stored version; null for a bar that is
    // not stored yet (an editor's unsaved draft).
    measure: number | null; number: string;
    feedback?: PieceFeedback | null; onchange?: () => void;
    // false where the place it is mounted already names the bar (the editor)
    heading?: boolean;
  } = $props();

  let own = $state<PieceFeedback | null>(null);
  let error = $state("");
  let busy = $state(false);
  let text = $state("");
  let missing = $state(false);

  const known = $derived(feedback ?? own);
  const said = $derived(known && measure !== null ? barState(known, part, measure) : null);
  const mine = $derived(known && measure !== null
    ? known.remarks.filter((r) => r.version_id === versionId && r.part === part && r.measure === measure) : []);
  const range = $derived(known && measure !== null ? rangeUpTo(known, part, measure) : null);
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

  async function act(work: () => Promise<unknown>) {
    if (busy) return;
    busy = true; error = "";
    try {
      await work();
      if (!feedback) own = await api.get<PieceFeedback>(`/api/versions/${versionId}/feedback`);
      onchange();
    } catch (e) { error = (e as Error).message; }
    finally { busy = false; }
  }

  const mark = (first: number, last: number, state = "proofread") =>
    api.post(`/api/versions/${versionId}/proofread`, { part, first, last, state });
  const remark = (kind: string, more: object = {}) =>
    api.post(`/api/versions/${versionId}/remarks`, { kind, part, measure, number, ...more });
  const withdraw = (kind: string) =>
    Promise.all(mine.filter((r) => r.kind === kind).map((r) => api.del(`/api/remarks/${r.id}`)));

  // Each of the three answers is a toggle: pressing the one given takes it back.
  const right = () => act(async () => {
    if (measure === null) return;
    if (said?.state === "right" && said.how === "marked") { await mark(measure, measure, "not"); return; }
    await withdraw("wrong"); await withdraw("unclear");
    await mark(measure, measure);
  });
  const wrong = () => act(async () => {
    if (wrongHere) await withdraw("wrong"); else { await withdraw("unclear"); await remark("wrong"); }
  });
  const unclear = () => act(async () => {
    if (mine.some((r) => r.kind === "unclear")) await withdraw("unclear");
    else { await withdraw("wrong"); await remark("unclear"); }
  });
  const upTo = () => act(async () => { if (range) await mark(range.first, range.last); });
  const lacks = (what: string) => act(async () => { await remark("missing", { what }); missing = false; });
  const note = () => act(async () => { await remark("note", { text }); text = ""; });
  const remove = (id: string) => act(() => api.del(`/api/remarks/${id}`));
</script>

<div class="bar-feedback">
  {#if measure === null}
    <p class="hint">Save your changes first. A bar has to be in a saved version before anything can be said about it.</p>
  {:else}
    {#if heading}<div class="where">Bar {number || measure + 1}<span class="dim">{part}</span></div>{/if}
    {#if said}<p class="hint">{barSentence(said.state, said.how)}</p>{/if}
    <div class="answers" role="group" aria-label="This bar">
      <button class="big" class:good={said?.state === "right"} aria-pressed={said?.state === "right"}
        disabled={busy || lockedWrong} onclick={right}
        title="The file has exactly what the page prints in this bar."><Check size={18} strokeWidth={1.5} />Right</button>
      <button class="big" class:critical={said?.state === "wrong"} aria-pressed={said?.state === "wrong"}
        disabled={busy || lockedWrong} onclick={wrong}
        title="The file does not match the page in this bar."><X size={18} strokeWidth={1.5} />Wrong</button>
      <button class="big" class:on={said?.state === "unclear"} aria-pressed={said?.state === "unclear"}
        disabled={busy || lockedWrong} onclick={unclear}
        title="The page itself does not settle it: smudged, cut off or ambiguous.">Unclear</button>
    </div>
    {#if range && said?.state !== "right"}
      <button class="btn outline wide" disabled={busy} onclick={upTo}
        title="Every bar from the last proofread one to this one is what the page prints. Bars you marked wrong on the way stay wrong.">
        {range.first === range.last ? "Only this bar is right"
          : `Bars ${known?.bars.find((b) => b.part === part)?.numbers[range.first] || range.first + 1} to ${number || measure + 1} are all right`}
      </button>
    {/if}

    <button class="btn outline wide" aria-expanded={missing} onclick={() => (missing = !missing)}>
      Something printed is missing here…
    </button>
    {#if missing}
      <div class="chips">
        {#each MISSING as thing (thing.what)}
          <button class="btn" disabled={busy} onclick={() => lacks(thing.what)}>{thing.label}</button>
        {/each}
      </div>
    {/if}

    <form class="note" onsubmit={(e) => { e.preventDefault(); if (text.trim()) note(); }}>
      <input class="field" placeholder="A note on this bar (optional)" bind:value={text} aria-label="A note on this bar" />
      <button class="btn" disabled={busy || !text.trim()}>Add</button>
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
  .bar-feedback { display: flex; flex-direction: column; gap: var(--s2); padding: var(--s3); }
  .where { color: var(--text-strong); font-size: var(--text-heading); font-weight: 600; display: flex; gap: var(--s2); align-items: baseline; }
  .dim { color: var(--text-dim); font-size: var(--text-small); font-weight: 400; }
  .hint { margin: 0; color: var(--text-muted); font-size: var(--text-small); }
  .answers { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--s2); }
  /* Sized for a finger at a music stand, not a pointer at a desk. */
  .big {
    min-height: 48px; border-radius: var(--r-ctl); border: 1px solid var(--line);
    background: transparent; color: var(--text); font: var(--text-control) var(--font-ui);
    display: inline-flex; align-items: center; justify-content: center; gap: 6px; cursor: pointer;
  }
  .big:hover { background: var(--control-hover); }
  .big:disabled { opacity: .45; cursor: not-allowed; }
  .big.good { background: var(--good-bg); color: var(--good); border-color: var(--good); }
  .big.critical { background: var(--critical-bg); color: var(--critical); border-color: var(--critical); }
  .big.on { background: var(--caution-bg); color: var(--caution); border-color: var(--caution); }
  .wide { width: 100%; justify-content: center; min-height: 36px; height: auto; white-space: normal; padding: 6px 12px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chips .btn { min-height: 36px; height: auto; }
  .note { display: flex; gap: var(--s2); }
  .note .field, .note .btn { height: 36px; }
  .said { display: flex; align-items: center; justify-content: space-between; gap: var(--s2); font-size: var(--text-small); color: var(--text); border-top: 1px solid var(--line-soft); padding-top: 6px; }
  .said .btn { height: 24px; padding: 0 6px; }
</style>
