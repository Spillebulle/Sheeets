<script lang="ts">
  // Check's one sidebar: at the top the bar or bars selected and the answers
  // on them, the same for a doubt and for proofreading (`ReadingAnswers`, the
  // owner on 2026-12-08): a doubt selected shows its place on the original,
  // the readings and the answers (`DoubtChoices`); bars with no doubt shown,
  // or several selected together, the original's bar and the same answers
  // over all of them (`BarFeedback`).  With editing on, the bar's facts too;
  // under a line, the list of doubts, with the last answer and Undo.  What it
  // does is `Checking`'s (`lib/piece/checking.svelte.ts`); this is how it looks.
  // Correcting in place (from "Reading is wrong"), a strip at the top says
  // what is being corrected, with "Done" for when the bar matches the
  // original (the owner, 2026-12-10).
  import { tick, untrack } from "svelte";
  import { Check, ChevronLeft, ChevronRight, History, Undo2, X } from "@lucide/svelte";
  import { about, warningsSaid } from "../../lib/about";
  import { doneLine, headings, keyMeaning, neighbour, placesOf, wholePage, type Choice } from "../../lib/choices";
  import { barsSaid, correctedSince, doubtsOn, numberOf as doubtNo, type Doubt } from "../../lib/doubts";
  import { lengthLine, type Bar } from "../../lib/editor";
  import { MISSING, type Remark } from "../../lib/feedback";
  import type { Checking } from "../../lib/piece/checking.svelte";
  import type { EditSession } from "../../lib/piece/editsession.svelte";
  import BarFeedback from "../BarFeedback.svelte";
  import Compare from "../Compare.svelte";
  import DoubtChoices from "../DoubtChoices.svelte";
  import { afterFrame } from "../../lib/after.svelte";
  import DoubtRow from "../DoubtRow.svelte";
  import ScanCrop from "../ScanCrop.svelte";
  import { partSaid, type Sheet } from "../../lib/piece/papers";
  import { InSight } from "../../lib/insight.svelte";
  import { AFTER_PRESS } from "../../lib/quiet";

  let { checking, active, editing, session, bar, scanUrl, scanPage, pictureOf, sheets, place = null, offline = false, pin = null, onunpin, onfix, ondone, onstop, onhistory }: {
    checking: Checking;
    /** Check is on the screen (its keys are taken only then). */
    active: boolean;
    /** Editing is switched on in Check. */
    editing: boolean;
    session: EditSession | null;
    /** The bar the selection is in while editing (`EditSurface.onbar`). */
    bar: Bar | null;
    /** The original's page shown, as a picture, and its number: the bars of it the choices are cut out of. */
    scanUrl: string; scanPage: number;
    /** Any page of the original, as a picture: a doubt's place on a page not shown. */
    pictureOf?: (page: number) => Promise<string>;
    /** Of several printed parts laid out one after another: each one's name. */
    sheets?: Sheet[];
    /** Where the bars selected are on the original: its page and their box. */
    place?: { page: number; box: [number, number, number, number] } | null;
    /** No connection: a choice made waits to be sent. */
    offline?: boolean;
    /** A place tapped on the original away from its bars, to say what the reading lacks there. */
    pin?: { page: number; x: number; y: number } | null;
    onunpin?: () => void;
    /** "Correct it now": editing in place, at a doubt's bar (or, null, the bar selected),
     *  from the reading or from another reading's card. */
    onfix: (d: Doubt | null, from?: Choice | null) => void;
    /** Correcting is done: the bar matches the original now. */
    ondone?: () => void;
    /** Correcting stops, nothing said. */
    onstop?: () => void;
    /** The piece's history; not offered while nothing opens it (Task 18). */
    onhistory?: () => void;
  } = $props();

  let rowsBox: HTMLDivElement | undefined = $state();
  let larger = $state(false);
  let pinText = $state("");

  const order = $derived(checking.order);
  const heads = $derived(headings(order));
  const version = $derived(checking.version);
  const current = $derived(version.doubts.find((d) => d.index === checking.selected) ?? null);
  const look = $derived(checking.look?.index === checking.selected ? checking.look : null);
  const parts = $derived(new Set(version.doubts.map((d) => d.part).filter(Boolean)).size);
  const warnings = $derived(warningsSaid(version.warnings ?? []));
  const last = $derived(checking.done.at(-1));
  const picked = $derived(checking.bar);
  const feedback = $derived(checking.feedback);
  // The doubts on the bar selected; a doubt about no bar is the selection by itself.
  const here = $derived(picked ? doubtsOn(order, picked.part, picked.measure, picked.upTo) : current ? [current] : []);
  const numberOf = (part: string, measure: number) => feedback?.bars.find((b) => b.part === part)?.numbers[measure] ?? String(measure + 1);
  // Its own pictures of the original are cut out of its page: the page shown,
  // or the page fetched for it (a whole page left unread is another page than
  // the one shown, and was a blank before: the owner, 2026-12-10).
  const placePage = $derived(placesOf(look)[0]?.page ?? scanPage);
  let fetched = $state<{ page: number; url: string } | null>(null);
  $effect(() => {
    const page = placePage;
    if (page === scanPage || !pictureOf || fetched?.page === page) return;
    let live = true;
    pictureOf(page).then((url) => { if (live) fetched = { page, url }; }, () => {});
    return () => { live = false; };
  });
  const placeUrl = $derived(placePage === scanPage ? scanUrl : fetched?.page === placePage ? fetched.url : "");
  const fixing = $derived(editing ? checking.correcting : null);
  const fixingName = $derived(!fixing ? "" : fixing.bar.upTo > fixing.bar.measure
    ? `bars ${numberOf(fixing.bar.part, fixing.bar.measure)} to ${numberOf(fixing.bar.part, fixing.bar.upTo)}` : `bar ${numberOf(fixing.bar.part, fixing.bar.measure)}`);
  const named = $derived(!picked ? "" : picked.upTo > picked.measure
    ? `Bars ${numberOf(picked.part, picked.measure)} to ${numberOf(picked.part, picked.upTo)}` : `Bar ${numberOf(picked.part, picked.measure)}`);
  /** How many bars are selected together; 1 for one bar or a multi-bar rest. */
  const count = $derived(picked?.wide ? picked.upTo - picked.measure + 1 : 1);
  // The doubt whose answers stand at the top: the one selected, on the bar
  // selected; with several bars selected together, none: the answers are the bars'.
  const shown = $derived(current && !picked?.wide && here.some((d) => d.index === current.index) ? current : null);
  const editedHere = (d: Doubt) => correctedSince(d, feedback?.changes);
  const barsState = $derived(picked && feedback ? checking.barsState(picked) : null);
  const barsEdited = $derived(picked && feedback ? checking.edited(picked) : false);
  /** The original's bar, for proofreading: cut out of the page shown. */
  const crop = $derived(place && place.page === scanPage && scanUrl ? place.box : null);
  const line = $derived(editing && bar ? lengthLine(bar) : null);
  const partOf = (part: string | null) => (part && (sheets || parts > 1) ? partSaid({ sheets }, part) : null);
  const partName = (part: string | null, said = partOf(part)) => (said ? ` · ${said}` : "");
  // (a choice online is made within a round trip: said only while it really waits)
  const waits = (d: Doubt) => offline && checking.waiting.includes(d.index);

  // The list is in blocks of a few rows, each with its place in it from the
  // start, and only those in sight or a list's height away are made, in slices
  // that give way to a press (`InSight`).  Made behind Play too, once it is
  // quiet: Check is then only shown.  All of them made was the largest part of
  // what the sidebar cost, for a list of 300 of which eight are in sight.
  const BLOCK = 6;
  const blocks = $derived(Array.from({ length: Math.ceil(order.length / BLOCK) }, (_, k) => order.slice(k * BLOCK, (k + 1) * BLOCK)));
  const near = new InSight<number>({ quiet: () => (active ? -1 : AFTER_PRESS) });
  $effect(() => (rowsBox ? near.scroller(rowsBox) : undefined));
  // (on the screen before anything of it is made: what is in sight at once)
  $effect.pre(() => { if (active && order.length) near.make([0, 1]); });
  /** About how tall a block is before it is made, in rows and headings. */
  const heightOf = (block: Doubt[]) => `${block.length * 52 + block.filter((d) => heads.has(d.index)).length * 84}px`;

  // The selected doubt's row is brought to the top of the list, the page left as it is.
  $effect(() => {
    const at = checking.selected;
    if (at === null) return;
    // (made at once where it is not yet: a doubt picked far down the list)
    const k = untrack(() => order.findIndex((d) => d.index === at));
    if (k >= 0) near.make([Math.floor(k / BLOCK)]);
    const bring = () => {
      const row = rowsBox?.querySelector<HTMLElement>(`[data-doubt="${at}"]`);
      if (!row || !rowsBox) return;
      const r = row.getBoundingClientRect(), b = rowsBox.getBoundingClientRect();
      if (r.top < b.top || r.bottom > b.bottom) rowsBox.scrollTop += r.top - b.top - 4;
    };
    if (untrack(() => active)) { void tick().then(bring); return; }
    // Behind Play: once a frame has laid the list out, not by laying it out here
    // (58 ms of the tablet's main thread as a piece opened, 2026-12-21).
    let t: ReturnType<typeof setTimeout> | undefined;
    const f = requestAnimationFrame(() => { t = setTimeout(bring, 0); });
    return () => { cancelAnimationFrame(f); clearTimeout(t); };
  });

  function say(kind: Remark["kind"], what = "") {
    if (!pin) return;
    checking.say(kind, what, { ...pin, text: pinText });
    pinText = "";
    onunpin?.();
  }
  function move(by: 1 | -1) {
    const to = neighbour(order, going ?? checking.selected, by);
    if (to) goTo(to);
  }
  // The row pressed is marked in the first frame; what follows it (its
  // readings, the bar on the original and on the reading) is 300 ms at x6 on
  // the PC and comes in the next ones.
  let going = $state<number | null>(null);
  let went: (() => void) | null = null;
  function goTo(d: Doubt) {
    went?.();
    went = null;
    if (checking.selected === d.index) { going = null; return; }
    going = d.index;
    went = afterFrame(() => { went = null; going = null; void checking.pick(d); });
  }
  $effect(() => () => went?.());

  // The keys: 1 to 9 choose a reading where they differ, else 1 is "Reading
  // is correct"; 0 or N "Reading is wrong", C "I have corrected the reading"
  // (where it is offered); the arrows move, Z undoes, Enter the larger view,
  // Esc calls off a text waiting for its bar.  The same keys for
  // a doubt and for bars with none shown.  Never while typing, with Ctrl, Alt
  // or the command key, or while editing.
  function onkey(event: KeyboardEvent) {
    if (!active || editing || event.ctrlKey || event.altKey || event.metaKey) return;
    const target = event.target as HTMLElement | null;
    if (target?.closest("input, textarea, select, [contenteditable]")) return;
    if ((event.key === "Enter" || event.key === " ") && target?.closest("button, a, summary")) return;
    const d = larger ? current : shown;
    const cards = d && d.state !== "taken" ? look?.choices ?? [] : [];
    const meant = keyMeaning(event.key, cards.length);
    if (!meant) return;
    if (meant.do === "close") {
      if (larger) larger = false;
      else if (checking.writing) checking.cancelWrite();
      else return;
      event.preventDefault();
      return;
    }
    event.preventDefault();
    if (meant.do === "move") return move(meant.by);
    if (meant.do === "undo") { void checking.undo(); return; }
    if (checking.busy) return;
    if (!d) {
      // Bars with no doubt shown: what is said of all of them.
      if (!picked || !feedback || meant.do === "larger" || meant.do === "choose") return;
      if (meant.do === "corrected" && !barsEdited && barsState !== "corrected") return;
      checking.sayBars(meant.do);
      return;
    }
    if (meant.do === "larger") { larger = true; return; }
    if (!look || d.state === "taken") return;
    if (meant.do === "choose") void checking.choose(cards[meant.card]);
    else if (meant.do === "corrected" && !editedHere(d) && d.state !== "corrected") return;
    else checking.answer(d, d.state === meant.do ? "open" : meant.do);
  }
</script>

<svelte:window onkeydown={onkey} />

<div class="sidebar" data-sidebar>
  <section class="top" data-selected={picked ? `${picked.part}.${picked.measure}` : ""}>
    {#if editing}
      <div class="fixing pad" data-correcting>
        <p class="fix-line">{fixing ? `Correcting ${fixingName}. Press Done when it matches the original.` : "Correcting the reading."} It is saved by itself as you go.</p>
        <div class="fix-acts">
          {#if fixing && ondone}<button class="btn primary" onclick={ondone} disabled={checking.busy} data-done
            title="The bar now matches the original: it is marked corrected, and on to the next doubt."><Check size={16} strokeWidth={1.75} />Done, it matches</button>{/if}
          {#if onstop}<button class="btn outline" onclick={onstop} data-stop
            title={fixing ? "Stop correcting. What you changed is kept, and the bar stays marked wrong." : "Stop correcting. What you changed is kept."}>Stop correcting</button>{/if}
        </div>
      </div>
    {/if}
    {#if pin}
      <div class="pad form" data-pin>
        <div class="row-head"><b>What is printed here that the reading lacks?</b>
          <button class="btn ghost shut" onclick={onunpin} title="Close." aria-label="Close"><X size={18} strokeWidth={1.5} /></button></div>
        <div class="chips">
          {#each MISSING as thing (thing.what)}<button class="btn" onclick={() => say("missing", thing.what)}>{thing.label}</button>{/each}
        </div>
        <form class="note" onsubmit={(e) => { e.preventDefault(); if (pinText.trim()) say("note"); }}>
          <input class="field" placeholder="Or a note about this place" bind:value={pinText} aria-label="A note about this place" />
          <button class="btn" disabled={!pinText.trim()}>Add note</button>
        </form>
      </div>
    {:else if picked || current}
      <div class="row-head pad">
        <b class="which">{picked ? named : current?.number ? `Bar ${current.number}` : current?.page ? `Page ${current.page}` : "The whole piece"}{partName(picked?.part ?? null)}{#if count > 1}<span class="count" data-count>{" · "}{count} bars selected</span>{/if}</b>
      </div>
      {#if editing && bar && line}
        <div class="facts pad" data-bar-facts>
          <p class="fact" class:warn={line.warn}>{line.text}</p>
          {#if bar.voices.length > 1}<p class="fact dim">{#each bar.voices as v, k}{k ? " · " : ""}voice {v.voice}: {v.length} quarter notes{/each}</p>{/if}
          {#if line.warn}<p class="fact dim">It is kept as it is. Nothing is filled in or trimmed for you.</p>{/if}
          {#if session?.history?.done.length}<p class="fact dim">Edited here; saved by itself a few seconds after the last change.</p>{/if}
        </div>
      {/if}
      {#if shown}
        {@const d = shown}
        <div class="doubt on" data-bar-doubt={d.index}>
          <div class="d-title">{#if d.no}<span class="no">{doubtNo(d)} </span>{/if}{about(d).title}</div>
          {#if d.bars && d.bars.length > 1 && picked}
            <!-- (one cause in many bars: one answer, and each bar to look at) -->
            <div class="steps" data-steps>
              <button class="btn outline" onclick={() => checking.step(-1)} title="The one before of the bars this is about." aria-label="The bar before"><ChevronLeft size={16} strokeWidth={1.75} /></button>
              <span class="step-said">Bar {numberOf(picked.part, picked.measure)}<span class="dim">{" · "}{d.bars.indexOf(picked.measure) + 1} of {d.bars.length}</span></span>
              <button class="btn outline" onclick={() => checking.step(1)} title="The next of the bars this is about." aria-label="The next bar"><ChevronRight size={16} strokeWidth={1.75} /></button>
              <span class="hint">One answer holds for all {d.bars.length} bars.</span>
            </div>
          {/if}
          <DoubtChoices doubt={d} {look} at={picked && picked.measure !== d.measure && d.bars ? { page: place?.page ?? null, box: crop, drawn: d.number } : null} scanUrl={placeUrl} busy={checking.busy} waiting={waits(d)} edited={editedHere(d)} writing={checking.writing}
            why={about(d).text}
            onchoose={(c) => void checking.choose(c)} onstate={(state) => checking.answer(d, state)} oninstrument={(key) => void checking.take(d.index, key)}
            onlarger={() => (larger = true)} onfix={editing ? undefined : (from) => onfix(d, from)}
            onwrite={(text) => checking.startWrite(d, text)} onwritehere={(text) => void checking.writeHere(d, text)} oncancelwrite={() => checking.cancelWrite()} />
        </div>
        {#if picked && feedback}
          <div class="pad said">
            <BarFeedback versionId={checking.versionId} part={picked.part} measure={picked.measure} upTo={picked.upTo} number={numberOf(picked.part, picked.measure)}
              {feedback} onsay={(next, send) => checking.tell(next, send)} answers={false} />
          </div>
        {/if}
      {:else if picked && feedback}
        <div class="pad said" data-proofread>
          <BarFeedback versionId={checking.versionId} part={picked.part} measure={picked.measure} upTo={picked.upTo} number={numberOf(picked.part, picked.measure)}
            {feedback} onsay={(next, send) => checking.tell(next, send)} answered={barsState} edited={barsEdited} busy={checking.busy}
            onanswer={(said) => checking.sayBars(said)} onfix={editing ? undefined : () => onfix(null)}>
            {#if crop && !wholePage(crop)}
              <span class="name">On the original · Page {scanPage}</span>
              <ScanCrop url={scanUrl} box={crop} label={`The original at ${named.toLowerCase()}`} />
            {/if}
          </BarFeedback>
        </div>
      {/if}
      {#each here.filter((d) => d.index !== shown?.index) as d (d.index)}
        <div class="doubt" data-bar-doubt={d.index}>
          <button class="link" onclick={() => void checking.pick(d)}>{count > 1 && d.number ? `${barsSaid(d)} · ` : ""}{about(d).title}</button>
        </div>
      {/each}
    {:else}
      <p class="hint pad">Tap a bar of the reading or of the original to say whether it is correct. To answer several bars at once, tap the first and press and hold the last (Shift and a click on a computer). Tap the original away from its bars to mark something the reading lacks.</p>
    {/if}
  </section>

  <section class="list">
    <div class="list-head">
      <span class="figure" title="Doubts still to answer, of all that are listed">{checking.left} to answer · {version.doubts.length}</span>
      {#if onhistory}<button class="btn ghost" onclick={onhistory} title="Everything done to the piece." aria-label="History"><History size={18} strokeWidth={1.5} /></button>{/if}
    </div>
    {#if last}
      <div class="last">
        <span class="said-line">{doneLine(last)}</span>
        <button class="btn outline undo" onclick={() => void checking.undo()} disabled={checking.busy} title="Take the last choice back (Z)."><Undo2 size={16} strokeWidth={1.5} />Undo</button>
      </div>
    {/if}
    {#if checking.error}<p class="note bad" role="alert">{checking.error}</p>{:else if checking.note}<p class="note">{checking.note}</p>{/if}
    <div class="rows" bind:this={rowsBox}>
      {#if warnings.length}
        <details class="warnings">
          <summary class="warn-title">{warnings.length} {warnings.length === 1 ? "warning" : "warnings"} from the reading</summary>
          {#each warnings as warning}<p>{warning}</p>{/each}
        </details>
      {/if}
      {#each blocks as block, k (k)}
        {@const made = near.has(k)}
        <div style:min-height={made ? null : heightOf(block)} {@attach near.place(k)}>
          {#if made}
            {#each block as d (d.index)}
              {@const head = heads.get(d.index)}
              {#if head}<div class="heading"><div class="heading-title">{head.title}</div><p>{head.text}</p></div>{/if}
              <DoubtRow doubt={d} part={partOf(d.part)} selected={(going ?? checking.selected) === d.index} look={null} scanUrl="" busy={checking.busy} choices={false}
                onselect={() => goTo(d)} onstate={(state) => checking.answer(d, state)}
                oninstrument={(key) => void checking.take(d.index, key)} onchoose={(c) => void checking.choose(c)} onlarger={() => (larger = true)} onfix={() => onfix(d)} />
            {/each}
          {/if}
        </div>
      {:else}
        <p class="empty">No doubts. Still put the reading beside the original before trusting it.</p>
      {/each}
    </div>
  </section>
</div>

{#if larger && current && active}
  <Compare doubt={current} {look} scanUrl={placeUrl} busy={checking.busy} left={checking.left} edited={editedHere(current)} onchoose={(c) => void checking.choose(c)}
    onstate={(state) => checking.answer(current, state)} oninstrument={(key) => void checking.take(current.index, key)} onmove={move}
    onclose={() => (larger = false)} onfix={(from) => { larger = false; onfix(current, from); }} />
{/if}

<style>
  .sidebar { flex: 1; min-height: 0; display: flex; flex-direction: column; }
  .top { flex: 0 1 auto; max-height: 72%; overflow: auto; border-bottom: 1px solid var(--line); }
  .pad { padding: var(--s2) var(--s3); }
  .row-head { display: flex; align-items: center; justify-content: space-between; gap: var(--s2); color: var(--text-strong); font-size: var(--text-body); }
  .row-head.pad { padding-bottom: 0; }
  .which { flex: 1; min-width: 0; }
  /* Correcting: what, and the way out, before anything else. */
  .fixing { display: flex; flex-direction: column; gap: var(--s2); padding-bottom: var(--s2); border-bottom: 1px solid var(--line-soft); background: var(--window);
    position: sticky; top: 0; z-index: 2; }
  .fix-line { margin: 0; font-size: var(--text-small); color: var(--text-strong); }
  .fix-acts { display: flex; flex-wrap: wrap; gap: var(--s2); }
  .fix-acts .btn { min-height: var(--h-button); gap: 6px; flex: 1 1 140px; justify-content: center; }
  .count { color: var(--text-muted); font-weight: 400; }
  /* (the space after the number is the margin: Svelte trims one inside the span) */
  .no { color: var(--text-dim); font-weight: 400; margin-right: 0.3em; }
  .said .name { display: block; margin-bottom: 4px; color: var(--text-strong); font-size: var(--text-control); font-weight: 600; }
  .said :global(.crop) { margin-bottom: var(--s2); }
  .shut { height: var(--h-button); padding: 0 8px; flex: none; }
  .facts { padding-bottom: 0; }
  .fact { margin: 4px 0 0; font-size: var(--text-small); color: var(--text-muted); }
  .fact.warn { color: var(--caution); }
  .dim { color: var(--text-dim); }
  .said { padding-top: 6px; }
  .doubt { padding: var(--s2) var(--s3); border-top: 1px solid var(--line-soft); }
  .d-title { color: var(--text-strong); font-size: var(--text-control); font-weight: 600; }
  .steps { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s2); margin: 6px 0; }
  .steps .btn { height: var(--h-button); width: var(--h-button); padding: 0; justify-content: center; flex: none; }
  .step-said { min-width: 7.5em; text-align: center; color: var(--text-strong); font-size: var(--text-small); font-variant-numeric: tabular-nums; }
  .steps .hint { flex: 1 1 140px; }
  :global(html.tablet) .steps .btn { height: var(--h-nav); width: var(--h-nav); }
  .link { background: transparent; border: 0; padding: 4px 0; color: var(--text-muted); font: var(--text-small) var(--font-ui); cursor: pointer; text-align: left; }
  :global(:where(html:not(.tablet))) .link:hover { color: var(--text-strong); }
  .hint { margin: 0; color: var(--text-muted); font-size: var(--text-small); }
  .form { display: flex; flex-direction: column; gap: var(--s2); }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chips .btn, .note .btn, .note .field { min-height: var(--h-button); height: auto; }
  form.note { display: flex; gap: var(--s2); }

  .list { flex: 1; min-height: 0; display: flex; flex-direction: column; }
  .list-head { min-height: var(--h-panelhead); flex: none; display: flex; align-items: center; justify-content: space-between; gap: var(--s2); padding: 0 var(--s3);
    border-bottom: 1px solid var(--line); color: var(--text-muted); }
  .list-head .btn { height: var(--h-button); padding: 0 8px; }
  .rows { overflow: auto; flex: 1; min-height: 0; }
  .warnings { padding: 8px var(--s3); border-bottom: 1px solid var(--line-soft); background: var(--caution-bg); }
  .warn-title { color: var(--caution); font-size: var(--text-small); font-weight: 600; cursor: pointer; }
  .warnings p { margin: 4px 0 0; font-size: var(--text-small); color: var(--text); overflow-wrap: anywhere; }
  p.note { margin: 0; padding: 8px var(--s3); font-size: var(--text-small); color: var(--text-muted); border-bottom: 1px solid var(--line-soft); }
  p.note.bad { color: var(--critical); }
  .last { flex: none; display: flex; align-items: center; gap: var(--s2); flex-wrap: wrap; padding: 6px var(--s3); border-bottom: 1px solid var(--line-soft); background: var(--window); }
  .said-line { flex: 1; min-width: 140px; font-size: var(--text-small); color: var(--text); }
  .last .btn { height: var(--h-button); gap: 6px; }
  .heading { padding: var(--s2) var(--s3); border-bottom: 1px solid var(--line-soft); background: var(--window); }
  .heading-title { font-size: var(--text-control); font-weight: 600; color: var(--text-strong); }
  .heading p { margin: 4px 0 0; font-size: var(--text-small); color: var(--text-muted); }
  .empty { color: var(--text-dim); padding: var(--s3); margin: 0; }
  /* A finger's size on a touch device: the house's touch row (--h-nav, 38 px at web scale). */
  :global(html.tablet) .last .btn, :global(html.tablet) .fix-acts .btn, :global(html.tablet) .shut, :global(html.tablet) .list-head .btn { height: var(--h-nav); }
  :global(html.tablet) .chips .btn, :global(html.tablet) .note .btn, :global(html.tablet) .note .field { min-height: var(--h-nav); }
</style>
