<script lang="ts">
  // The work on one doubt.  The answers first (`ReadingAnswers`, the same as
  // for proofreading: the owner wanted them to be the top of the sidebar):
  // where the readings differ, each engraved, a tap on the one that matches
  // the original is the whole answer.  Then what it is about, the part of the
  // original it is about (a bar, a line, words; a whole page only in the
  // larger view, otherwise a line naming the page) and what the reading has
  // there, each picture capped in height; then what the doubt asks besides:
  // which instrument is played from a text, or the bar to write a text at
  // that no bar of the reading was known for.  No doubt is a dead end (the
  // owner, 2026-12-08): every one can be answered with the buttons.
  import { Maximize2, X } from "@lucide/svelte";
  import InstrumentPicker from "./InstrumentPicker.svelte";
  import ReadingAnswers from "./ReadingAnswers.svelte";
  import ScanCrop from "./ScanCrop.svelte";
  import { againBeside, chosen, placesOf, wholePage, type Choice, type Look } from "../lib/choices";
  import { about } from "../lib/about";
  import { taken, type Doubt } from "../lib/doubts";
  import type { Answer } from "../lib/feedback";
  import type { Writing } from "../lib/piece/checking.svelte";

  let { doubt, look, scanUrl, large = false, busy = false, waiting = false, edited = false, writing = null, why = "",
    onchoose, onstate, oninstrument, onlarger, onfix, onwrite, oncancelwrite, onoriginal }: {
    doubt: Doubt; look: Look | null; scanUrl: string; large?: boolean; busy?: boolean;
    /** What the doubt is about, in a sentence: under the answers, over the pictures. */
    why?: string;
    /** Show the original's page, where no closer place on it is known. */
    onoriginal?: () => void;
    /** Its choice is made and waits to be sent (no connection). */
    waiting?: boolean;
    /** Its bar was changed since the reading: "I have corrected the reading" is offered. */
    edited?: boolean;
    /** A text waiting for the bar to be tapped, to be written there. */
    writing?: Writing | null;
    onchoose: (choice: Choice) => void; onstate: (state: "open" | Answer) => void; oninstrument: (key: string) => void; onlarger?: () => void;
    /** Correct the bar in place, once it is said to be wrong. */
    onfix?: () => void;
    /** Wait for the bar to be tapped, to write `text` there. */
    onwrite?: (text: string) => void;
    oncancelwrite?: () => void;
  } = $props();

  const done = $derived(taken(doubt));
  const cards = $derived(done ? [] : look?.choices ?? []);
  const picked = $derived(chosen(look, doubt));
  const places = $derived(placesOf(look));
  const said = $derived(about(doubt));
  // Pressing the answer already given takes it back.
  const answer = (state: Answer) => onstate(doubt.state === state ? "open" : state);
  const writes = $derived(done ? [] : doubt.write ?? []);
  const waitsHere = (text: string) => writing?.doubt === doubt.index && writing.text === text;
</script>

<div class="work" class:large>
  {#if waiting}
    <p class="hint" data-waiting><span class="badge">Waiting to be sent</span> The choice is made here and goes to the server once it can be reached.</p>
  {:else if done}
    <p class="hint"><span class="badge good">{done}</span> The reading was changed on your choice.</p>
  {:else}
    <!-- (where the readings differ their cards say it, "Reading 1 is correct": no question over them) -->
    {#if cards.length && large}<p class="ask">Which reading matches the original?</p>{:else if !cards.length && said.ask}<p class="ask">{said.ask}</p>{/if}
    <ReadingAnswers {cards} {picked} state={doubt.state} {edited} {busy} {onchoose} onanswer={(s) => answer(s)}
      onfix={doubt.measure !== null ? onfix : undefined} />
  {/if}
  {#if why}<p class="hint why" data-why>{why}</p>{/if}

  {#if places.length}
    <div class="strip">
      <span class="eyebrow">On the original{places[0].page ? ` · page ${places[0].page}` : ""}</span>
      {#if onlarger}
        <button class="btn ghost larger" onclick={(e) => { e.stopPropagation(); onlarger?.(); }}
          title="Look at this larger (Enter)" aria-label="Look at this larger"><Maximize2 size={16} strokeWidth={1.5} /></button>
      {/if}
    </div>
    {#each places as place, i (i)}
      <figure class="place" data-place>
        {#if places.length > 1}<figcaption class="name">{place.label}{place.text ? `: “${place.text}”` : ""}</figcaption>{/if}
        {#if place.box && !large && wholePage(place.box) && !place.mark}
          <!-- No closer place is known: a whole page in the sidebar would push the answers away. -->
          <p class="hint" data-whole-page>Its place on page {place.page} is not known more closely.
            {#if onoriginal}<button class="link" onclick={(e) => { e.stopPropagation(); onoriginal?.(); }} data-show-page>Show page {place.page}</button>{/if}</p>
        {:else if place.box}<ScanCrop url={scanUrl} box={place.box} mark={place.mark} tall={large} label={`The original at: ${place.label || "this bar"}`} />{/if}
        {#if place.text}<p class="hint words">{places.length > 1 ? "" : `“${place.text}” is `}{places.length > 1 ? `${place.where ?? ""}`.replace(/^./, (c) => c.toUpperCase()) : place.where}.</p>{/if}
        {#if !cards.length && place.svg}
          <div class="version" data-version="file"><span class="name">In the reading{places.length === 1 && place.label ? ` · ${place.label}` : ""}</span><span class="music">{@html place.svg}</span></div>
        {/if}
        {#if place.again && againBeside(look, place) && !done}
          <div class="version" data-version="again"><span class="name">Second reading</span>
            {#if place.again.svg}<span class="music">{@html place.again.svg}</span>{:else}<span class="nodraw">This bar could not be drawn.</span>{/if}
            <span class="diff"><i></i>What differs is coloured.</span></div>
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

  {#if !waiting && !done}
    {#if doubt.take === "instrument"}
      <div class="more" data-instrument>
        <p class="ask">What is played from here{doubt.text ? `, at “${doubt.text}”` : ""}?</p>
        <InstrumentPicker likely={doubt.instruments ?? []} {busy} label="Find an instrument by any name" onpick={(one) => oninstrument(one.key)} />
        <p class="hint">{doubt.written === false ? "Its name is written over the staff here, and it is played back with that sound." : "The words stay as they are printed. From here on it is played back with the sound you choose."}</p>
      </div>
    {/if}
    {#if writes.length && onwrite}
      <div class="more" data-write>
        <p class="ask">Or write {writes.length === 1 ? "it" : "one"} in the reading</p>
        {#each writes as text (text)}
          {#if waitsHere(text)}
            <div class="waits" data-writing>
              <p class="hint">Tap the bar of the reading, or of the original, where “{text}” is printed. It is written over the staff there.</p>
              <button class="btn outline" onclick={(e) => { e.stopPropagation(); oncancelwrite?.(); }} title="Do not write it. (Esc)"><X size={16} strokeWidth={1.5} />Cancel</button>
            </div>
          {:else}
            <button class="btn outline write" disabled={busy} onclick={(e) => { e.stopPropagation(); onwrite(text); }}
              title="Then tap the bar it belongs to. It is written as a change of instrument where it names one.">Write “{text}” at a bar…</button>
          {/if}
        {/each}
      </div>
    {/if}
  {/if}
</div>

<style>
  .work { display: flex; flex-direction: column; gap: var(--s2); margin-top: 6px; cursor: default; container-type: inline-size; }
  .strip { display: flex; align-items: center; justify-content: space-between; min-height: 28px; }
  .place { margin: 0; display: grid; grid-template-columns: minmax(0, 1fr); gap: 6px; }
  .place + .place { padding-top: var(--s2); border-top: 1px solid var(--line-soft); }
  .words { overflow-wrap: anywhere; }
  .version { display: flex; flex-direction: column; gap: 4px; }
  .larger { height: var(--h-button); width: var(--h-button); padding: 0; justify-content: center; }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-muted); }
  .why { color: var(--text); overflow-wrap: anywhere; }
  /* Below the answers: what it is about, then the pictures. */
  .strip { padding-top: var(--s1); }
  .link { background: transparent; border: 0; padding: 0; color: var(--text-strong); font: inherit; text-decoration: underline; cursor: pointer; }
  .ask { margin: var(--s1) 0 0; font-size: var(--text-control); color: var(--text-strong); font-weight: 600; }
  @container (min-width: 320px) {
    .place:has(.version + .version) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .place:has(.version + .version) > :not(.version) { grid-column: 1 / -1; }
  }
  .name { color: var(--text-strong); font-size: var(--text-control); font-weight: 600; }
  /* The music is content: paper-white in both themes, like the original. */
  .music { display: block; background: #ffffff; border-radius: var(--r-ctl); padding: 2px 4px; overflow: hidden; }
  .music :global(svg) { display: block; width: 100%; height: auto; max-height: 124px; color: #000; }
  .work.large .music :global(svg) { max-height: 210px; }
  .music :global(g.differs) { fill: var(--differs); color: var(--differs); }
  .work { --differs: oklch(0.56 0.22 350); }
  .nodraw { font-size: var(--text-small); color: var(--text-muted); }
  .diff { display: flex; align-items: center; gap: 6px; font-size: var(--text-tiny); color: var(--text-muted); }
  .diff i { width: 8px; height: 8px; border-radius: 50%; background: var(--differs); display: inline-block; }
  /* What the doubt asks besides the answers: under them, after a line. */
  .more { display: flex; flex-direction: column; gap: var(--s2); padding-top: var(--s2); border-top: 1px solid var(--line-soft); }
  .more .ask { margin: 0; }
  .write { align-self: flex-start; min-height: var(--h-button); height: auto; white-space: normal; text-align: left; }
  .waits { display: flex; align-items: center; gap: var(--s2); flex-wrap: wrap; padding: var(--s2); border-radius: var(--r-ctl); background: var(--control); }
  .waits .hint { flex: 1 1 180px; color: var(--text-strong); }
  .waits .btn { min-height: var(--h-button); gap: 6px; }
  /* A finger's size on a touch device: the house's touch row (--h-nav, 38 px at web scale). */
  :global(html.tablet) .larger { height: var(--h-nav); width: var(--h-nav); }
  :global(html.tablet) .write, :global(html.tablet) .waits .btn { min-height: var(--h-nav); }
</style>
