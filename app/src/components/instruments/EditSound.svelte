<script lang="ts">
  // Changing one instrument: a variant of it, laid over its recordings, which
  // stay as they are.  Each figure is heard while its knob moves and kept when
  // it is let go.  A variant can be played here and chosen for a part in score
  // playback.
  import { CopyPlus, TextCursor, Trash2 } from "@lucide/svelte";
  import Slider from "../Slider.svelte";
  import Toggle from "../Toggle.svelte";
  import type { Instrument } from "../../lib/catalogue";
  import type { Curve } from "../../lib/instrument";
  import { AS_RECORDED, fresh, layerName, LIMITS, tidy, type Kept, type Variant } from "../../lib/variants";

  let { instrument, kept, onkept, onhear }: {
    instrument: Instrument;
    kept: Kept;
    /** What is kept has changed (a variant made, changed, chosen, deleted). */
    onkept: (k: Kept) => void;
    /** Hear a variant as it is being changed, before it is kept (null: as recorded). */
    onhear: (v: Variant | null) => void;
  } = $props();

  const mine = $derived(kept.list.filter((v) => v.base === instrument.key));
  const chosen = $derived(mine.find((v) => v.id === kept.live[instrument.key]) ?? null);
  const levels = $derived(instrument.levels ?? []);
  let naming = $state(false);
  let name = $state("");

  function choose(id: string) {
    const live = { ...kept.live };
    if (id) live[instrument.key] = id; else delete live[instrument.key];
    onkept({ ...kept, live });
  }
  function make() {
    const v = fresh(instrument.key, instrument.name, kept.list);
    onkept({ ...kept, list: [...kept.list, v], live: { ...kept.live, [instrument.key]: v.id } });
  }
  function put(change: Partial<Variant>) {
    if (!chosen) return;
    const v = tidy({ ...chosen, ...change });
    onkept({ ...kept, list: kept.list.map((x) => (x.id === v.id ? v : x)) });
  }
  function hear(change: Partial<Variant>) { if (chosen) onhear(tidy({ ...chosen, ...change })); }
  function drop() {
    if (!chosen) return;
    const id = chosen.id, live = { ...kept.live }, score = { ...kept.score };
    delete live[instrument.key];
    for (const [k, to] of Object.entries(score)) if (to === `v:${id}`) delete score[k];
    onkept({ list: kept.list.filter((v) => v.id !== id), live, score });
  }
  function rename() {
    if (chosen && name.trim()) put({ name: name.trim() });
    naming = false;
  }
  const forScore = $derived(!!chosen && kept.score[instrument.key] === `v:${chosen.id}`);
  function useForScore(on: boolean) {
    if (!chosen) return;
    const score = { ...kept.score };
    if (on) score[instrument.key] = `v:${chosen.id}`; else delete score[instrument.key];
    onkept({ ...kept, score });
  }

  const signed = (v: number, unit: string) => `${v > 0 ? "+" : ""}${v} ${unit}`;
  const ms = (s: number) => (s >= 1 ? `${(Math.round(s * 100) / 100).toFixed(2)} s` : `${Math.round(s * 1000)} ms`);
  const panned = (v: number) => (v === 0 ? "Middle" : v < 0 ? `${-v} % left` : `${v} % right`);
</script>

<h2 class="pane">Edit</h2>
<p class="hint">Changes go into a variant of {instrument.name}. The recordings themselves stay as they are, and the instrument as recorded is always there to go back to.</p>

<div class="pick">
  <label class="label" for="variant-pick">Variant</label>
  <select id="variant-pick" class="field" value={chosen?.id ?? ""} onchange={(e) => choose(e.currentTarget.value)} data-variant-pick>
    <option value="">As recorded</option>
    {#each mine as v (v.id)}<option value={v.id}>{v.name}</option>{/each}
  </select>
  <button class="btn outline" type="button" onclick={make} title="A new variant of this instrument, as recorded to begin with." data-variant-new><CopyPlus size={16} strokeWidth={1.5} />New variant</button>
  {#if chosen}
    <button class="btn ghost" type="button" onclick={() => { name = chosen!.name; naming = !naming; }}><TextCursor size={16} strokeWidth={1.5} />Rename</button>
    <button class="btn ghost" type="button" onclick={drop} title="Delete this variant. The instrument as recorded stays."><Trash2 size={16} strokeWidth={1.5} />Delete</button>
  {/if}
</div>
{#if naming && chosen}
  <form class="pick" onsubmit={(e) => { e.preventDefault(); rename(); }}>
    <input class="field" bind:value={name} maxlength="80" aria-label="The variant's name" onkeydown={(e) => e.stopPropagation()} />
    <button class="btn primary" type="submit">Keep the name</button>
    <button class="btn ghost" type="button" onclick={() => (naming = false)}>Cancel</button>
  </form>
{/if}

{#if !chosen}
  <p class="hint">Make a variant to change how {instrument.name} sounds: louder or softer, placed left or right, tuned to another A, transposed, slower to start or to end, duller, fewer loudness layers, more or less room.</p>
{:else}
  {@const v = chosen}
  <div class="rows" data-variant-editor>
    <h3 class="eyebrow">Level and place</h3>
    <div class="row2"><span class="label" id="v-volume">Volume</span>
      <div class="sl"><Slider value={v.volume} min={LIMITS.volume[0]} max={LIMITS.volume[1]} mark={0} markWord="As recorded" labelledby="v-volume" format={(x) => signed(x, "dB")}
        onmove={(x) => hear({ volume: x })} onchange={(x) => put({ volume: x })} /></div></div>
    <div class="row2"><span class="label" id="v-pan">Place</span>
      <div class="sl"><Slider value={Math.round(v.pan * 100)} min={-100} max={100} step={5} mark={0} markWord="Middle" labelledby="v-pan" format={panned}
        onmove={(x) => hear({ pan: x / 100 })} onchange={(x) => put({ pan: x / 100 })} /></div></div>
    <div class="row2"><span class="label" id="v-room">Room</span>
      <div class="sl"><Slider value={Math.round(v.room * 100)} min={0} max={100} mark={Math.round(AS_RECORDED.room * 100)} markWord="As recorded" labelledby="v-room" format={(x) => `${x} %`}
        onmove={(x) => hear({ room: x / 100 })} onchange={(x) => put({ room: x / 100 })} /></div></div>
    <div class="row2"><span class="label" id="v-bright">Brightness</span>
      <div class="sl"><Slider value={Math.round(v.bright * 100)} min={0} max={100} mark={100} markWord="As recorded" labelledby="v-bright" format={(x) => `${x} %`}
        onmove={(x) => hear({ bright: x / 100 })} onchange={(x) => put({ bright: x / 100 })} /></div></div>

    {#if instrument.pitched}
      <h3 class="eyebrow">Pitch</h3>
      <div class="row2"><span class="label" id="v-transpose">Transpose</span>
        <div class="sl"><Slider value={v.transpose} min={LIMITS.transpose[0]} max={LIMITS.transpose[1]} mark={0} markWord="As recorded" labelledby="v-transpose" format={(x) => signed(x, Math.abs(x) === 1 ? "half tone" : "half tones")}
          onmove={(x) => hear({ transpose: x })} onchange={(x) => put({ transpose: x })} /></div></div>
      <div class="row2"><span class="label" id="v-a4">A above middle C</span>
        <div class="sl"><Slider value={v.a4} min={LIMITS.a4[0]} max={LIMITS.a4[1]} mark={440} markWord="440" labelledby="v-a4" format={(x) => `${x} Hz`}
          onmove={(x) => hear({ a4: x })} onchange={(x) => put({ a4: x })} /></div></div>
      <div class="row2"><span class="label" id="v-tune">Fine tuning</span>
        <div class="sl"><Slider value={v.tune} min={LIMITS.tune[0]} max={LIMITS.tune[1]} mark={0} markWord="As recorded" labelledby="v-tune" format={(x) => signed(x, "cents")}
          onmove={(x) => hear({ tune: x })} onchange={(x) => put({ tune: x })} /></div></div>
    {:else if !instrument.set}
      <h3 class="eyebrow">Pitch</h3>
      <div class="row2"><span class="label" id="v-transpose">Higher or lower</span>
        <div class="sl"><Slider value={v.transpose} min={-12} max={12} mark={0} markWord="As recorded" labelledby="v-transpose" format={(x) => signed(x, Math.abs(x) === 1 ? "half tone" : "half tones")}
          onmove={(x) => hear({ transpose: x })} onchange={(x) => put({ transpose: x })} /></div></div>
    {/if}

    <h3 class="eyebrow">Touch</h3>
    <div class="row2"><span class="label" id="v-curve">How hard a note sounds</span>
      <div class="seg" role="radiogroup" aria-labelledby="v-curve">
        {#each [["soft", "Soft"], ["normal", "As played"], ["hard", "Hard"], ["fixed", "Fixed"]] as [c, word] (c)}
          <button type="button" role="radio" aria-checked={v.curve === c} class:on={v.curve === c} onclick={() => put({ curve: c as Curve })}>{word}</button>
        {/each}
      </div></div>
    {#if v.curve === "fixed"}
      <div class="row2"><span class="label" id="v-fixed">Every note at</span>
        <div class="sl"><Slider value={v.fixed} min={1} max={127} labelledby="v-fixed" format={String} onchange={(x) => put({ fixed: x })} /></div></div>
    {/if}

    <h3 class="eyebrow">Start and end</h3>
    <div class="row2"><span class="label" id="v-attack">Attack</span>
      <div class="sl"><Slider value={Math.round(v.attack * 1000)} min={0} max={2000} step={10} mark={0} markWord="As recorded" labelledby="v-attack" format={(x) => (x ? ms(x / 1000) : "As recorded")}
        onmove={(x) => hear({ attack: x / 1000 })} onchange={(x) => put({ attack: x / 1000 })} /></div></div>
    <div class="row2"><span class="label" id="v-sustain">Sustain</span>
      <div class="sl"><Slider value={Math.round(v.sustain * 100)} min={0} max={100} mark={100} markWord="As recorded" labelledby="v-sustain" format={(x) => (x === 100 ? "As recorded" : `${x} %`)}
        onmove={(x) => hear({ sustain: x / 100 })} onchange={(x) => put({ sustain: x / 100 })} /></div></div>
    {#if v.sustain < 1}
      <div class="row2"><span class="label" id="v-decay">Decay to it</span>
        <div class="sl"><Slider value={Math.round(v.decay * 1000)} min={20} max={5000} step={10} labelledby="v-decay" format={(x) => ms(x / 1000)}
          onmove={(x) => hear({ decay: x / 1000 })} onchange={(x) => put({ decay: x / 1000 })} /></div></div>
    {/if}
    <div class="row2 tog"><span class="label" id="v-release-own">Release as recorded</span>
      <div class="sl"><Toggle on={v.release === null} labelledby="v-release-own" onchange={(on) => put({ release: on ? null : 0.5 })} /></div></div>
    {#if v.release !== null}
      <div class="row2"><span class="label" id="v-release">Release</span>
        <div class="sl"><Slider value={Math.round(v.release * 1000)} min={20} max={8000} step={10} labelledby="v-release" format={(x) => ms(x / 1000)}
          onmove={(x) => hear({ release: x / 1000 })} onchange={(x) => put({ release: x / 1000 })} /></div></div>
    {/if}
    <p class="hint">Attack: how long a note takes to reach full loudness. Sustain: how loud it stays while it lasts, after the decay. Release: how long it takes to die away once it ends.</p>

    {#if levels.length > 1}
      <h3 class="eyebrow">Loudness layers</h3>
      <p class="hint">Each layer is a recording at one loudness. A layer turned off is played by the nearest one left.</p>
      {#each levels as l (l)}
        <div class="row2 tog"><span class="label" id="v-layer-{l}">{layerName(l, levels)}</span>
          <div class="sl"><Toggle on={!v.muted.includes(l)} labelledby="v-layer-{l}" disabled={!v.muted.includes(l) && levels.filter((x) => !v.muted.includes(x)).length === 1}
            title={!v.muted.includes(l) && levels.filter((x) => !v.muted.includes(x)).length === 1 ? "One layer has to stay." : undefined}
            onchange={(on) => put({ muted: on ? v.muted.filter((x) => x !== l) : [...v.muted, l] })} /></div></div>
      {/each}
    {/if}

    <h3 class="eyebrow">Score playback</h3>
    <div class="row2 tog"><span class="label" id="v-score">Play parts written for {instrument.name} with this variant</span>
      <div class="sl"><Toggle on={forScore} labelledby="v-score" onchange={useForScore} /></div></div>
    <p class="hint">A part played by another instrument can be given this variant too: in a piece, open listening, then Which instruments sound.</p>
  </div>
{/if}

<style>
  .pick { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s2); }
  .pick select { width: auto; flex: 0 1 22em; min-width: 0; }
  .label { font-size: var(--text-control); color: var(--text-muted); }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-muted); max-width: 640px; }
  .pane { font-size: var(--text-control); font-weight: 600; color: var(--text-strong); margin: 0; }
  .rows { display: flex; flex-direction: column; gap: var(--s3); max-width: 640px; }
  .rows .eyebrow { margin: var(--s2) 0 0; }
  .row2 { display: grid; grid-template-columns: 11em minmax(0, 1fr); align-items: center; gap: var(--s3); }
  .sl { display: flex; align-items: flex-start; gap: var(--s3); min-width: 0; }
  @media (max-width: 599px) {
    .row2 { grid-template-columns: minmax(0, 1fr); gap: var(--s1); }
    .row2.tog { grid-template-columns: minmax(0, 1fr) auto; }
  }
</style>
