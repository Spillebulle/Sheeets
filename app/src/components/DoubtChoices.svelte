<script lang="ts">
  // The work on one doubt: the part of the page it is about, whatever that is
  // (a bar, a line, words, a whole page), and under it the versions of it there
  // are to choose between, each engraved.  A tap on the one that matches the
  // page is the whole answer.  Where there is nothing to choose, what the file
  // has there is shown beside the page, the second reading too where it has
  // something else, and the question is answered with yes or no.
  import { FileMusic, Maximize2 } from "@lucide/svelte";
  import InstrumentPicker from "./InstrumentPicker.svelte";
  import ScanCrop from "./ScanCrop.svelte";
  import { againBeside, chosen, differsLine, placesOf, type Choice, type Look } from "../lib/choices";
  import { about } from "../lib/about";
  import { taken, type Doubt } from "../lib/doubts";
  import type { Answer } from "../lib/feedback";

  let { doubt, look, scanUrl, large = false, busy = false, waiting = false, onchoose, onstate, oninstrument, onlarger, onfix }: {
    doubt: Doubt; look: Look | null; scanUrl: string; large?: boolean; busy?: boolean;
    /** Its choice is made and waits to be sent (no connection). */
    waiting?: boolean;
    onchoose: (choice: Choice) => void; onstate: (state: "open" | Answer) => void; oninstrument: (key: string) => void; onlarger?: () => void;
    /** "Correct this bar": editing in place, at this bar. */
    onfix?: () => void;
  } = $props();

  const done = $derived(taken(doubt));
  const cards = $derived(done ? [] : look?.choices ?? []);
  const picked = $derived(chosen(look, doubt));
  const places = $derived(placesOf(look));
  const said = $derived(about(doubt));
  // Pressing the answer already given takes it back.
  const answer = (state: Answer) => onstate(doubt.state === state ? "open" : state);
  const toFix = $derived((doubt.state === "wrong" || doubt.state === "suggestion") && doubt.measure !== null);

  function sub(choice: Choice): string {
    if (choice.id === "file") return "Right as it is";
    return choice.take ? "Put this in the reading" : "This is what the original prints";
  }
  function title(choice: Choice): string {
    if (choice.id === "file") return "The reading has what the original prints here. Nothing changes.";
    if (choice.take) return "This is what the original prints: put it in the reading. The reading as it was is kept as an earlier version, and the choice can be undone.";
    return "This is what the original prints, but it cannot be put in the reading as it is: the bar is marked as still to fix.";
  }
</script>

<div class="work" class:large>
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
        {#if place.box}<ScanCrop url={scanUrl} box={place.box} mark={place.mark} tall={large} label={`The original at: ${place.label || "this bar"}`} />{/if}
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

  {#if waiting}
    <p class="hint" data-waiting><span class="badge">Waiting to be sent</span> The choice is made here and goes to the server once it can be reached.</p>
  {:else if done}
    <p class="hint"><span class="badge good">{done}</span> The reading was changed on your choice.</p>
  {:else if doubt.take === "instrument"}
    <p class="ask">What is played from here{doubt.text ? `, at “${doubt.text}”` : ""}?</p>
    <InstrumentPicker likely={doubt.instruments ?? []} {busy} label="Find an instrument by any name" onpick={(one) => oninstrument(one.key)} />
    <p class="hint">{doubt.written === false ? "Its name is written over the staff here, and it is played back with that sound." : "The words stay as they are printed. From here on it is played back with the sound you choose."}</p>
    <div class="other" role="group" aria-label="Or">
      <button class="btn outline" class:on={doubt.state === "right"} aria-pressed={doubt.state === "right"} disabled={busy}
        title={doubt.written === false ? "Leave it out of the reading. (1)" : "Leave it as it was taken. (1)"}
        onclick={(e) => { e.stopPropagation(); answer("right"); }}><kbd>1</kbd>{doubt.written === false ? "Not an instrument" : "Leave it as it is"}</button>
      <button class="btn outline" class:on={doubt.state === "unclear"} aria-pressed={doubt.state === "unclear"} disabled={busy}
        title="The original itself does not settle it: smudged, cut off or ambiguous. Left out of every count. (U)"
        onclick={(e) => { e.stopPropagation(); answer("unclear"); }}><kbd>U</kbd>Original is unclear</button>
    </div>
  {:else if cards.length}
    <p class="ask">Which one matches the original?</p>
    <div class="cards" role="group" aria-label="The versions of this bar">
      {#each cards as choice, i (choice.id)}
        <button class="choice" class:on={picked === choice.id} aria-pressed={picked === choice.id}
          disabled={busy} title={title(choice)} data-choice={choice.id} data-take={choice.take ? "" : undefined}
          onclick={(e) => { e.stopPropagation(); onchoose(choice); }}>
          <span class="top">
            <kbd>{i + 1}</kbd>
            <span class="name">{choice.label}</span>
            <span class="sub">{sub(choice)}</span>
          </span>
          {#if choice.svg}
            <span class="music">{@html choice.svg}</span>
          {:else}
            <span class="nodraw">This bar could not be drawn.</span>
          {/if}
          {#if choice.differs}<span class="diff"><i></i>{differsLine(choice.differs)}</span>{/if}
          {#if choice.note}<span class="why">{choice.note}{#if !choice.take && choice.id !== "file"} Choosing it marks the bar as still to fix.{/if}</span>{/if}
        </button>
      {/each}
    </div>
    <div class="other" role="group" aria-label="Or">
      <button class="btn outline" class:on={doubt.state === "wrong"} aria-pressed={doubt.state === "wrong"} disabled={busy}
        title="None of these is what the original prints. The bar stays on the list to fix. (0)"
        onclick={(e) => { e.stopPropagation(); answer("wrong"); }}><kbd>0</kbd>Neither</button>
      <button class="btn outline" class:on={doubt.state === "unclear"} aria-pressed={doubt.state === "unclear"} disabled={busy}
        title="The original itself does not settle it: smudged, cut off or ambiguous. Left out of every count. (U)"
        onclick={(e) => { e.stopPropagation(); answer("unclear"); }}><kbd>U</kbd>Original is unclear</button>
    </div>
  {:else if look}
    <p class="ask">{said.ask}</p>
    <div class="other plain" role="group" aria-label={said.ask}>
      <button class="btn outline" class:on={doubt.state === "right"} aria-pressed={doubt.state === "right"} disabled={busy}
        title="The reading is right as it is. (1)"
        onclick={(e) => { e.stopPropagation(); answer("right"); }}><kbd>1</kbd>Yes, it is right</button>
      <button class="btn outline" class:on={doubt.state === "wrong" || doubt.state === "suggestion"} aria-pressed={doubt.state === "wrong" || doubt.state === "suggestion"} disabled={busy}
        title="Something is wrong in the reading. It stays on the list to fix. (0)"
        onclick={(e) => { e.stopPropagation(); answer("wrong"); }}><kbd>0</kbd>No, it is to fix</button>
      <button class="btn outline" class:on={doubt.state === "unclear"} aria-pressed={doubt.state === "unclear"} disabled={busy}
        title="The original itself does not settle it: smudged, cut off or ambiguous. Left out of every count. (U)"
        onclick={(e) => { e.stopPropagation(); answer("unclear"); }}><kbd>U</kbd>Original is unclear</button>
    </div>
  {/if}

  {#if doubt.measure !== null && !done && onfix}
    <button class="btn fix" class:primary={toFix} class:outline={!toFix} onclick={(e) => { e.stopPropagation(); onfix?.(); }} data-fix
      title="Write what the original prints, here. The original is a press away, under Original."><FileMusic size={16} strokeWidth={1.5} />Correct this bar</button>
  {/if}
</div>

<style>
  /* Sized by its own width (a container): the versions side by side where
     both fit at a readable size, stacked in a narrower place (the owner on
     beta.5: "the two reading comparisons side by side instead of above each
     other"). */
  .work { display: flex; flex-direction: column; gap: var(--s2); margin-top: 6px; cursor: default; container-type: inline-size; }
  .strip { display: flex; align-items: center; justify-content: space-between; min-height: 28px; }
  .place { margin: 0; display: grid; grid-template-columns: minmax(0, 1fr); gap: 6px; }
  .place + .place { padding-top: var(--s2); border-top: 1px solid var(--line-soft); }
  .words { overflow-wrap: anywhere; }
  .version { display: flex; flex-direction: column; gap: 4px; }
  .larger { height: var(--h-button); width: var(--h-button); padding: 0; justify-content: center; }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-muted); }
  .ask { margin: var(--s1) 0 0; font-size: var(--text-control); color: var(--text-strong); font-weight: 600; }
  .cards { display: grid; gap: var(--s2); grid-template-columns: minmax(0, 1fr); }
  /* Two bars of music side by side from 320 px: each about 150 px wide, as
     wide as a bar is drawn in the reading on the tablet upright. */
  @container (min-width: 320px) {
    .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .place:has(.version + .version) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .place:has(.version + .version) > :not(.version) { grid-column: 1 / -1; }
  }
  .choice {
    display: flex; flex-direction: column; gap: 6px; text-align: left; font: inherit; color: var(--text);
    padding: 6px; cursor: pointer;
    background: var(--window); border: 1px solid var(--line); border-radius: var(--r-card);
    transition: border-color var(--t-hover), box-shadow var(--t-hover);
  }
  :global(:where(html:not(.tablet))) .choice:hover:not(:disabled) { border-color: var(--accent-dim); }
  .choice:focus-visible { outline: none; box-shadow: 0 0 0 2px var(--accent-ring); }
  .choice.on { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); background: var(--accent-tint); }
  .choice:disabled { opacity: .6; cursor: progress; }
  .top { display: flex; align-items: baseline; gap: 4px 6px; flex-wrap: wrap; }
  .name { color: var(--text-strong); font-size: var(--text-control); font-weight: 600; }
  /* (on a line of its own: two versions side by side keep their music level) */
  .sub { color: var(--text-dim); font-size: var(--text-tiny); flex-basis: 100%; }
  kbd {
    font-family: var(--font-figure); font-size: var(--text-tiny); line-height: 1; padding: 3px 5px;
    border: 1px solid var(--line); border-radius: var(--r-tight); color: var(--text-muted); background: var(--chrome);
  }
  /* The music is content: paper-white in both themes, like the scan. */
  .music { display: block; background: #ffffff; border-radius: var(--r-ctl); padding: 2px 4px; overflow: hidden; }
  .music :global(svg) { display: block; width: 100%; height: auto; max-height: 124px; color: #000; }
  .work.large .music :global(svg) { max-height: 210px; }
  .music :global(g.differs) { fill: var(--differs); color: var(--differs); }
  .work { --differs: oklch(0.56 0.22 350); }
  .nodraw, .why { font-size: var(--text-small); color: var(--text-muted); }
  .diff { display: flex; align-items: center; gap: 6px; font-size: var(--text-tiny); color: var(--text-muted); }
  .diff i { width: 8px; height: 8px; border-radius: 50%; background: var(--differs); display: inline-block; }
  .other { display: flex; flex-wrap: wrap; gap: var(--s2); }
  .other .btn { min-height: var(--h-button); height: auto; padding: 0 var(--s2); gap: 6px; flex: 1 1 auto; justify-content: center; }
  .other.plain .btn { flex: 1 1 96px; }
  .other .btn.on { background: var(--control); color: var(--text-strong); border-color: var(--accent); }
  .fix { align-self: flex-start; min-height: var(--h-button); gap: 6px; }
  /* A finger's size on a touch device: the house's touch row (--h-nav, 38 px at web scale). */
  :global(html.tablet) .other .btn, :global(html.tablet) .fix { min-height: var(--h-nav); }
  :global(html.tablet) .larger { height: var(--h-nav); width: var(--h-nav); }
  :global(html.tablet) kbd { display: none; }          /* a touch screen has no keys to hint at */
</style>
