<script lang="ts">
  // The work on one doubt.  The original always first and the readings under
  // it (the owner, 2026-12-10: "Can we always have the original on top, and
  // readings below?").  Where the readings differ they are the answers, each
  // engraved, and a tap on the one that matches the original is the whole
  // answer, so the question comes first, then the original, then the cards.
  // Where they agree the answers stay at the top (`ReadingAnswers`, the same
  // as for proofreading), then the original, then what the reading has there
  // (and the second reading beside it, where it differs and cannot be chosen).
  // A whole page is shown where no closer place is known.  Then what the doubt
  // asks besides: which instrument is played from a text, or the bar to write
  // a text at that no bar of the reading was known for.  No doubt is a dead
  // end (the owner, 2026-12-08): every one can be answered with the buttons.
  import { Maximize2, X } from "@lucide/svelte";
  import InstrumentPicker from "./InstrumentPicker.svelte";
  import Music from "./Music.svelte";
  import ReadingAnswers from "./ReadingAnswers.svelte";
  import ScanCrop from "./ScanCrop.svelte";
  import { againBeside, chosen, placesOf, type Choice, type Look } from "../lib/choices";
  import { about } from "../lib/about";
  import { taken, type Doubt } from "../lib/doubts";
  import type { Answer } from "../lib/feedback";
  import type { Writing } from "../lib/piece/checking.svelte";

  let { doubt, look, at = null, scanUrl, large = false, busy = false, waiting = false, edited = false, writing = null, why = "",
    onchoose, onstate, oninstrument, onlarger, onfix, onwrite, onwritehere, oncancelwrite }: {
    doubt: Doubt; look: Look | null;
    /** Another of the bars it is about than its first is looked at: where that is on the original, and the number of the bar the readings are drawn of. */
    at?: { page: number | null; box: [number, number, number, number] | null; drawn: string | null } | null;
    scanUrl: string; large?: boolean; busy?: boolean;
    /** What the doubt is about, in a sentence: under the answers, over the pictures. */
    why?: string;
    /** Its choice is made and waits to be sent (no connection). */
    waiting?: boolean;
    /** Its bar was changed since the reading: "I have corrected the reading" is offered. */
    edited?: boolean;
    /** A text waiting for the bar to be tapped, to be written there. */
    writing?: Writing | null;
    onchoose: (choice: Choice) => void; onstate: (state: "open" | Answer) => void; oninstrument: (key: string) => void; onlarger?: () => void;
    /** Correct the bar in place, once it is said to be wrong: from the reading (null) or from another reading's card. */
    onfix?: (from: Choice | null) => void;
    /** Wait for the bar to be tapped, to write `text` there. */
    onwrite?: (text: string) => void;
    /** Write it at the doubt's own bar. */
    onwritehere?: (text: string) => void;
    oncancelwrite?: () => void;
  } = $props();

  const done = $derived(taken(doubt));
  const open = $derived(!waiting && !done);
  const cards = $derived(done ? [] : look?.choices ?? []);
  const picked = $derived(chosen(look, doubt));
  const places = $derived(at ? (at.box ? [{ label: "", page: at.page, box: at.box } as ReturnType<typeof placesOf>[number]] : []) : placesOf(look));
  const said = $derived(about(doubt));
  // Pressing the answer already given takes it back.
  const answer = (state: Answer) => onstate(doubt.state === state ? "open" : state);
  const writes = $derived(done ? [] : doubt.write ?? []);
  /** Its bar is known, so writing it is one press and one of the answers: beside them, not under the picture where it is out of sight. */
  const writesNear = $derived(open && !cards.length && doubt.measure !== null && !!doubt.part && !!onwritehere);
  const waitsHere = (text: string) => writing?.doubt === doubt.index && writing.text === text;
  const most = $derived(large ? 210 : 124);
</script>

{#snippet writeRow()}
  {#if writes.length && onwrite}
    <div class="more" class:near={writesNear} data-write>
      <p class="ask">Or write {writes.length === 1 ? "it" : "one"} in the reading</p>
      {#each writes as text, k (k)}
        {#if waitsHere(text)}
          <div class="waits" data-writing>
            <p class="hint">Tap the bar of the reading, or of the original, where “{text}” is printed. It is written over the staff there.</p>
            <button class="btn outline" onclick={(e) => { e.stopPropagation(); oncancelwrite?.(); }} title="Do not write it. (Esc)"><X size={16} strokeWidth={1.5} />Cancel</button>
          </div>
        {:else}
          {#if doubt.measure !== null && doubt.part && onwritehere}
            <button class="btn outline write" disabled={busy} onclick={(e) => { e.stopPropagation(); onwritehere(text); }} data-write-here
              title="Write it in the reading at this bar. Playback follows it. The reading as it was is kept as an earlier version.">Write “{text}” here</button>
          {/if}
          <button class="btn outline write" disabled={busy} onclick={(e) => { e.stopPropagation(); onwrite(text); }}
            title={doubt.measure !== null ? "Then tap the bar it belongs to." : "Then tap the bar it belongs to. It is written as a change of instrument where it names one."}>Write “{text}” at {doubt.measure !== null ? "another" : "a"} bar…</button>
        {/if}
      {/each}
    </div>
  {/if}
{/snippet}

<div class="work" class:large>
  {#if waiting}
    <p class="hint" data-waiting><span class="badge">Waiting to be sent</span> The choice is made here and goes to the server once it can be reached.</p>
  {:else if done}
    <p class="hint"><span class="badge good">{done}</span> The reading was changed on your choice.</p>
  {:else if cards.length}
    <p class="ask">Which reading matches the original?</p>
  {:else}
    {#if said.ask}<p class="ask">{said.ask}</p>{/if}
    <ReadingAnswers state={doubt.state} {edited} {busy} {large} onanswer={(s) => answer(s)}
      onfix={doubt.measure !== null ? onfix : undefined} />
  {/if}
  {#if writesNear}{@render writeRow()}{/if}
  {#if why}<p class="hint why" data-why>{why}</p>{/if}

  <!-- Wide and low (the tablet upright, the sidebar under the music) and readings to choose: the original
       left of them, so that what answers is in sight; anywhere else the readings under it. -->
  <div class="evidence" class:side={places.length === 1 && cards.length > 0 && open}>
  <div class="about">
  {#if places.length}
    <div class="strip">
      <span class="name">On the original{places[0].page ? ` · Page ${places[0].page}` : ""}</span>
      {#if onlarger}
        <button class="btn ghost larger" onclick={(e) => { e.stopPropagation(); onlarger?.(); }}
          title="Look at this larger (Enter)" aria-label="Look at this larger"><Maximize2 size={16} strokeWidth={1.5} /></button>
      {/if}
    </div>
    {#each places as place, i (i)}
      {@const mine = !cards.length && !!place.svg}
      {@const again = !!place.again && againBeside(look, place) && !done}
      <figure class="place" data-place>
        {#if places.length > 1}<figcaption class="name">{place.label}{place.text ? `: “${place.text}”` : ""}</figcaption>{/if}
        {#if place.box}<ScanCrop url={scanUrl} box={place.box} mark={place.mark} tall={large} low={!large && cards.length > 0} label={`The original at: ${place.label || "this bar"}`} />{/if}
        {#if place.text}<p class="hint words">{places.length > 1 ? "" : `“${place.text}” is `}{places.length > 1 ? `${place.where ?? ""}`.replace(/^./, (c) => c.toUpperCase()) : place.where}.</p>{/if}
        {#if mine || again}
          <!-- Under the original, side by side where both fit (the owner, 2026-12-10). -->
          <div class="readings" class:two={mine && again}>
            {#if mine}
              <div class="version" data-version="file"><span class="name">In the reading{places.length === 1 && place.label ? ` · ${place.label}` : ""}</span><Music svg={place.svg} {most} /></div>
            {/if}
            {#if again && place.again}
              <div class="version" data-version="again"><span class="name">Second reading</span>
                {#if place.again.svg}<Music svg={place.again.svg} {most} />{:else}<span class="nodraw">This bar could not be drawn.</span>{/if}
                <span class="diff"><i></i>What differs is coloured.</span></div>
            {/if}
          </div>
        {:else if place.agree && !cards.length}
          <p class="hint">The second reading has the same.</p>
        {/if}
      </figure>
    {/each}
  {:else if look && (doubt.measure !== null || doubt.page)}
    <p class="hint">Its place on the original is not known.{doubt.page ? ` Look for it on page ${doubt.page} of the original.` : ""}</p>
  {:else if look}
    <p class="hint">This is about the whole piece, so there is no one place to show.</p>
  {:else}
    <p class="hint">Finding the place…</p>
  {/if}
  </div>

  {#if open && cards.length}
    {#if at?.drawn}<p class="hint">The readings are drawn at bar {at.drawn}.</p>{/if}
    <ReadingAnswers {cards} {picked} state={doubt.state} {edited} {busy} {large} {onchoose} onanswer={(s) => answer(s)}
      onfix={doubt.measure !== null ? onfix : undefined} />
  {/if}
  </div>

  {#if open}
    {#if doubt.take === "instrument"}
      <div class="more" data-instrument>
        <p class="ask">What is played from here{doubt.text ? `, at “${doubt.text}”` : ""}?</p>
        <InstrumentPicker likely={doubt.instruments ?? []} {busy} label="Find an instrument by any name" onpick={(one) => oninstrument(one.key)} />
        <p class="hint">{doubt.written === false ? "Its name is written over the staff here, and it is played back with that sound." : "The words stay as they are printed. From here on it is played back with the sound you choose."}</p>
      </div>
    {/if}
    {#if !writesNear}{@render writeRow()}{/if}
  {/if}
</div>

<style>
  .work { display: flex; flex-direction: column; gap: var(--s2); margin-top: 6px; cursor: default; container-type: inline-size; }
  .strip { display: flex; align-items: center; justify-content: space-between; min-height: 28px; padding-top: var(--s1); }
  .place { margin: 0; display: flex; flex-direction: column; gap: 6px; }
  .place + .place { padding-top: var(--s2); border-top: 1px solid var(--line-soft); }
  .words { overflow-wrap: anywhere; }
  .evidence, .about { display: flex; flex-direction: column; gap: var(--s2); min-width: 0; }
  /* Only where the sidebar is wide and low, under the music on a screen held upright: a sidebar
     dragged wide beside the music keeps the original above the readings (the owner, 2026-12-11). */
  @media (orientation: portrait) {
    @container (min-width: 600px) {
      .evidence.side { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 2fr); align-items: start; gap: var(--s3); }
    }
  }
  .readings { display: grid; gap: var(--s2); grid-template-columns: minmax(0, 1fr); padding-top: var(--s1); }
  /* Two bars side by side from 320 px, as the cards are. */
  @container (min-width: 320px) {
    .readings.two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  .version { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  .larger { height: var(--h-button); width: var(--h-button); padding: 0; justify-content: center; }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-muted); }
  .why { color: var(--text); overflow-wrap: anywhere; }
  .ask { margin: var(--s1) 0 0; font-size: var(--text-control); color: var(--text-strong); font-weight: 600; }
  /* Every picture's name alike: the original's and each reading's (the owner, 2026-12-10). */
  .name { color: var(--text-strong); font-size: var(--text-control); font-weight: 600; }
  .work { --differs: oklch(0.56 0.22 350); }
  .nodraw { font-size: var(--text-small); color: var(--text-muted); }
  .diff { display: flex; align-items: center; gap: 6px; font-size: var(--text-tiny); color: var(--text-muted); }
  .diff i { width: 8px; height: 8px; border-radius: 50%; background: var(--differs); display: inline-block; }
  /* What the doubt asks besides the answers: under them, after a line. */
  .more { display: flex; flex-direction: column; gap: var(--s2); padding-top: var(--s2); border-top: 1px solid var(--line-soft); }
  .more .ask { margin: 0; }
  .more.near { flex-flow: row wrap; padding-top: 0; border-top: 0; }
  .more.near .ask, .more.near .waits { flex-basis: 100%; }
  .write { align-self: flex-start; min-height: var(--h-button); height: auto; white-space: normal; text-align: left; }
  .waits { display: flex; align-items: center; gap: var(--s2); flex-wrap: wrap; padding: var(--s2); border-radius: var(--r-ctl); background: var(--control); }
  .waits .hint { flex: 1 1 180px; color: var(--text-strong); }
  .waits .btn { min-height: var(--h-button); gap: 6px; }
  /* A finger's size on a touch device: the house's touch row (--h-nav, 38 px at web scale). */
  :global(html.tablet) .larger { height: var(--h-nav); width: var(--h-nav); }
  :global(html.tablet) .write, :global(html.tablet) .waits .btn { min-height: var(--h-nav); }
</style>
