<script lang="ts">
  // The work on one doubt: the bar as the page prints it, and under it the
  // versions of the bar there are to choose between, each engraved.  A tap on
  // the one that matches the page is the whole answer.  Where a doubt has no
  // other version, it is the plain question: right, wrong, or the page is unclear.
  import { FileMusic, Maximize2 } from "@lucide/svelte";
  import InstrumentPicker from "./InstrumentPicker.svelte";
  import ScanCrop from "./ScanCrop.svelte";
  import { chosen, differsLine, type Choice, type Look } from "../lib/choices";
  import { taken, type Doubt } from "../lib/doubts";
  import { answers, type Answer } from "../lib/feedback";

  let { doubt, look, scanUrl, pieceId, large = false, busy = false, onchoose, onstate, oninstrument, onlarger, onfix }: {
    doubt: Doubt; look: Look | null; scanUrl: string; pieceId: string; large?: boolean; busy?: boolean;
    onchoose: (choice: Choice) => void; onstate: (state: "open" | Answer) => void; oninstrument: (key: string) => void; onlarger?: () => void; onfix?: () => void;
  } = $props();

  const done = $derived(taken(doubt));
  const cards = $derived(done ? [] : look?.choices ?? []);
  const picked = $derived(chosen(look, doubt));
  const box = $derived(look?.scan?.box ?? null);
  // Pressing the answer already given takes it back.
  const answer = (state: Answer) => onstate(doubt.state === state ? "open" : state);
  const toFix = $derived((doubt.state === "wrong" || doubt.state === "suggestion") && doubt.measure !== null);

  function sub(choice: Choice): string {
    if (choice.id === "file") return "The file is right";
    return choice.take ? "Put this in the file" : "This is what the page prints";
  }
  function title(choice: Choice): string {
    if (choice.id === "file") return "The file has what the page prints here. Nothing changes.";
    if (choice.take) return "This is what the page prints: put it in the file. The reading as it was is kept as an earlier version, and the choice can be undone.";
    return "This is what the page prints, but it cannot be put in the file as it is: the bar is marked as still to fix.";
  }
</script>

<div class="work" class:large>
  {#if box}
    <div class="strip">
      <span class="eyebrow">The page{look?.scan ? ` · page ${look.scan.page}` : ""}</span>
      {#if onlarger}
        <button class="btn ghost larger" onclick={(e) => { e.stopPropagation(); onlarger?.(); }}
          title="Look at this larger (Enter)" aria-label="Look at this larger"><Maximize2 size={16} strokeWidth={1.5} /></button>
      {/if}
    </div>
    <ScanCrop url={scanUrl} {box} tall={large} label={`The scan at bar ${doubt.number ?? ""}`} />
  {:else if look && doubt.measure !== null}
    <p class="hint">This bar's place on the scan is not known. It is outlined in the reading{doubt.page ? `; look for it on scan page ${doubt.page}` : ""}.</p>
  {:else if !look}
    <p class="hint">Finding the bar…</p>
  {/if}

  {#if done}
    <p class="hint"><span class="badge good">{done}</span> The file was changed on your choice.</p>
  {:else if doubt.take === "instrument"}
    <p class="ask">What is played from here{doubt.text ? `, at “${doubt.text}”` : ""}?</p>
    <InstrumentPicker likely={doubt.instruments ?? []} {busy} label="Find an instrument by any name" onpick={(one) => oninstrument(one.key)} />
    <p class="hint">{doubt.written === false ? "Its name is written over the staff here, and it is played back with that sound." : "The words stay as they are printed. From here on it is played back with the sound you choose."}</p>
    <div class="other" role="group" aria-label="Or">
      <button class="btn outline" class:on={doubt.state === "right"} aria-pressed={doubt.state === "right"} disabled={busy}
        title={doubt.written === false ? "Leave it out of the file. (1)" : "Leave it as it was taken. (1)"}
        onclick={(e) => { e.stopPropagation(); answer("right"); }}><kbd>1</kbd>{doubt.written === false ? "Not an instrument" : "Leave it as it is"}</button>
      <button class="btn outline" class:on={doubt.state === "unclear"} aria-pressed={doubt.state === "unclear"} disabled={busy}
        title="The page itself does not settle it: smudged, cut off or ambiguous. Left out of every count. (U)"
        onclick={(e) => { e.stopPropagation(); answer("unclear"); }}><kbd>U</kbd>Page is unclear</button>
    </div>
  {:else if cards.length}
    <p class="ask">Which one matches the page?</p>
    <div class="cards" role="group" aria-label="The versions of this bar">
      {#each cards as choice, i (choice.id)}
        <button class="choice" class:on={picked === choice.id} aria-pressed={picked === choice.id}
          disabled={busy} title={title(choice)} data-choice={choice.id}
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
        title="None of these is what the page prints. The bar stays on the list to fix. (0)"
        onclick={(e) => { e.stopPropagation(); answer("wrong"); }}><kbd>0</kbd>Neither</button>
      <button class="btn outline" class:on={doubt.state === "unclear"} aria-pressed={doubt.state === "unclear"} disabled={busy}
        title="The page itself does not settle it: smudged, cut off or ambiguous. Left out of every count. (U)"
        onclick={(e) => { e.stopPropagation(); answer("unclear"); }}><kbd>U</kbd>Page is unclear</button>
    </div>
  {:else if look}
    <div class="other plain" role="group" aria-label="Is the reading right?">
      <button class="btn outline" class:on={doubt.state === "right"} aria-pressed={doubt.state === "right"} disabled={busy}
        title="The file has what the page prints here. (1)"
        onclick={(e) => { e.stopPropagation(); answer("right"); }}><kbd>1</kbd>Right</button>
      <button class="btn outline" class:on={doubt.state === "wrong"} aria-pressed={doubt.state === "wrong"} disabled={busy}
        title="The file does not match the page here. It stays on the list to fix. (0)"
        onclick={(e) => { e.stopPropagation(); answer("wrong"); }}><kbd>0</kbd>Wrong</button>
      {#each answers(doubt) as option (option.state)}
        <button class="btn outline" class:on={doubt.state === option.state} aria-pressed={doubt.state === option.state}
          disabled={busy} title={option.title}
          onclick={(e) => { e.stopPropagation(); answer(option.state); }}>{#if option.state === "unclear"}<kbd>U</kbd>{/if}{option.label}</button>
      {/each}
    </div>
  {/if}

  {#if doubt.measure !== null && !done}
    <a class="btn fix" class:primary={toFix} class:outline={!toFix} href={`#/edit/${pieceId}/${doubt.index}`} onclick={(e) => { e.stopPropagation(); onfix?.(); }}
      title="Write what the page prints. The editor shows this same page, and comes back here."><FileMusic size={16} strokeWidth={1.5} />Correct this bar</a>
  {/if}
</div>

<style>
  .work { display: flex; flex-direction: column; gap: var(--s2); margin-top: var(--s2); cursor: default; }
  .strip { display: flex; align-items: center; justify-content: space-between; min-height: 28px; }
  .larger { height: 32px; width: 36px; padding: 0; justify-content: center; }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-muted); }
  .ask { margin: var(--s1) 0 0; font-size: var(--text-control); color: var(--text-strong); font-weight: 600; }
  .cards { display: grid; gap: var(--s2); grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr)); }
  .choice {
    display: flex; flex-direction: column; gap: 6px; text-align: left; font: inherit; color: var(--text);
    padding: var(--s2); min-height: 96px; cursor: pointer;
    background: var(--window); border: 1px solid var(--line); border-radius: var(--r-card);
    transition: border-color var(--t-hover), box-shadow var(--t-hover);
  }
  .choice:hover:not(:disabled) { border-color: var(--accent-dim); }
  .choice:focus-visible { outline: none; box-shadow: 0 0 0 2px var(--accent-ring); }
  .choice.on { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); background: var(--accent-tint); }
  .choice:disabled { opacity: .6; cursor: progress; }
  .top { display: flex; align-items: baseline; gap: 6px; flex-wrap: wrap; }
  .name { color: var(--text-strong); font-size: var(--text-control); font-weight: 600; }
  .sub { color: var(--text-dim); font-size: var(--text-tiny); margin-left: auto; }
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
  .other .btn { min-height: 40px; padding: 0 var(--s3); gap: 6px; flex: 1 1 auto; justify-content: center; }
  .other.plain .btn { flex: 1 1 96px; }
  .other .btn.on { background: var(--control); color: var(--text-strong); border-color: var(--accent); }
  .fix { align-self: flex-start; min-height: 36px; gap: 6px; }
  :global(html.tablet) .other .btn { min-height: 46px; }
  :global(html.tablet) .larger { height: 40px; width: 44px; }
  :global(html.tablet) kbd { display: none; }          /* a touch screen has no keys to hint at */
</style>
