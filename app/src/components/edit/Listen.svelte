<script lang="ts">
  // Playing the piece back while it is edited: from the bar that is selected,
  // with the edits that are not saved yet.  And while it is read (`onclose`): then
  // the controls stay, and the bar to go on from is the one that was tapped.
  import { onDestroy } from "svelte";
  import Dropdown from "../Dropdown.svelte";
  import { Metronome, Minus, Play, Plus, RotateCcw, SlidersHorizontal, Square, Users, X } from "@lucide/svelte";
  import { GLYPHS } from "../../lib/glyphs";
  import { Player, rateWithin, startOf, tempoAt, type Sound } from "../../lib/player";
  import type { Having } from "../../lib/samples";
  import Downloading from "../Downloading.svelte";
  import { soundName } from "../../lib/catalogue";

  let { load, from, onbar, onfail, onclose, small = false, onmore, onplaying }: {
    /** `small`: only the button, over the music; `onmore` asks for the rest. */
    onclose?: () => void; small?: boolean; onmore?: () => void;
    /** Told when it starts and stops (a keyboard's Play light). */
    onplaying?: (on: boolean) => void;
    load: () => Promise<Sound>; from: () => number; onbar: (measure: number | null) => void; onfail: (why: string) => void;
  } = $props();

  let playing = $state(false);
  $effect(() => { const on = playing; onplaying?.(on); });
  let opening = $state(false);
  let rate = $state(1);                 // how fast against what is written; the count shown is made of it
  let at = $state(0);                   // which second of the piece the tempo is shown for
  let click = $state(false);
  let who = $state(false);
  let sound = $state.raw<Sound | null>(null);
  let muted = $state.raw(new Set<number>());
  let wanted = 0;
  // what a part's sound may be played with instead (variants, brought-in
  // instruments: `variants.ts`), read only once the list of parts is opened
  let offered = $state.raw<{ value: string; name: string }[]>([]);
  let choices = $state.raw<Record<string, string>>({});
  let sentTo = $state("");
  /** Whether there is anything a part could be played with instead: then the
   *  list of parts is offered for a piece of one part too. */
  let canOffer = $state(false);

  const player = new Player({ bar: (measure) => {
    if (measure === null) { playing = false; who = false; } else at = player.position();
    onbar(measure);
  } });
  onDestroy(() => { player.close(); release(); });

  const written = $derived(sound ? tempoAt(sound, at) : null);
  const count = $derived(written ? Math.round(written[1] * rate) : null);
  const NOTES: Record<string, string> = { whole: "E1D2", half: "E1D3", quarter: "E1D5", eighth: "E1D7", "16th": "E1D9" };
  const SAID: Record<string, string> = { whole: "whole notes", half: "half notes", quarter: "quarter notes", eighth: "eighth notes", "16th": "sixteenth notes" };
  const note = $derived(GLYPHS[NOTES[(written?.[2] ?? "quarter").replace(".", "")] ?? "E1D5"]);
  const dotted = $derived(!!written?.[2].endsWith("."));
  const beats = $derived(`${dotted ? "dotted " : ""}${SAID[(written?.[2] ?? "quarter").replace(".", "")] ?? "beats"} a minute`);

  export async function toggle() {
    if (playing || opening) { stop(); return; }
    player.wake();
    const mine = ++wanted;
    opening = true;
    try {
      const got = await load();
      if (mine !== wanted) return;
      if (!got.notes.length && !got.strokes.length && !got.rolls.length) { onfail("There is nothing to play yet."); return; }
      const start = startOf(got, from());
      if (!(await ready(got, start, mine))) return;
      if (sound?.at !== got.at) { for (const k of muted) player.mute(k, false); muted = new Set(); }     // another printed part's instruments
      sound = got;
      at = startOf(got, from());
      player.play(got, startOf(got, from()));
      playing = player.playing;
    } catch (e) { onfail((e as Error).message); }
    finally { if (mine === wanted) { opening = false; having = null; } }
  }
  export function stop() { wanted++; opening = false; having = null; player.stop(); }

  // Every recording the piece plays is decoded before it starts, the progress
  // shown meanwhile; nothing plays in place of one that is not (the owner,
  // 2026-12-23: "I never want to hear the wrong sound, it should then show
  // "Downloading..." with a progress bar instead").
  let having = $state<Having | null>(null);
  async function ready(got: Sound, start: number, mine: number): Promise<boolean> {
    const told = (h: Having) => { if (mine === wanted && h.total) having = h; };
    const missing = await player.prepare(got, false, start, told);
    missing.push(...(await otherwise(got, start, told)));
    if (mine !== wanted) return false;
    if (missing.length) {
      const names = [...new Set(missing)].map(soundName);
      onfail(`${names.length === 1 ? `The recording of ${names[0]} is` : `The recordings of ${names.slice(0, -1).join(", ")} and ${names[names.length - 1]} are`} not on this device yet. Connect to the server to download ${names.length === 1 ? "it" : "them"}.`);
      return false;
    }
    return true;
  }
  /** Slower than it was got ready for: got ready again from where it is, then on. */
  async function again() {
    const now = sound, from = player.position(), mine = ++wanted;
    if (!now) return;
    player.stop();
    opening = true;
    try {
      if (!(await ready(now, from, mine))) return;
      player.play(now, from);
      playing = player.playing;
    } finally { if (mine === wanted) { opening = false; having = null; } }
  }

  /** Parts played otherwise than written, and the piece sent over MIDI, where
   *  the owner chose so.  Read from this device's settings before each play;
   *  nothing of it is loaded where nothing is chosen. */
  async function otherwise(got: Sound, start: number, told?: (h: Having) => void): Promise<string[]> {
    let kept: string | null = null, outs: string | null = null;
    try { kept = localStorage.getItem("sheeets.variants"); outs = localStorage.getItem("sheeets.midiout"); } catch { /* none */ }
    const changing = !!kept && /"score":\{"/.test(kept), sending = !!outs && /"score":true/.test(outs) && /"port":"/.test(outs);
    try { canOffer = /"list":\[\{/.test(kept ?? "") || Number(localStorage.getItem("sheeets.brought")) > 0; } catch { canOffer = false; }
    player.change(new Map());
    player.out = null;
    sentTo = "";
    if (!changing && !sending) return [];
    const chose = await (await import("../../lib/scoresound")).prepareFor(player, got, changing, sending, start, told);
    sentTo = chose.sentTo;
    if (chose.missing) onfail(chose.missing);
    return chose.unhad;
  }

  /** The sounds a part may be given, once the list of parts is opened. */
  async function offer() {
    const got = await (await import("../../lib/scoresound")).offers();
    offered = got.offered;
    choices = got.choices;
  }
  async function give(of: string, to: string) {
    choices = (await import("../../lib/scoresound")).give(of, to);
    // heard on from where it is, with the new sound
    if (playing && sound) { const now = sound, at = player.position(); await otherwise(now, at); player.play(now, at); playing = player.playing; }
  }

  /** On from another bar, if it plays; else from there when it does. */
  export function seek(measure: number) {
    if (!sound) return;
    at = startOf(sound, measure);
    if (playing) { player.play(sound, at); playing = player.playing; }
  }

  function go(to: number) { rate = rateWithin(to, written?.[1] ?? null); if (player.setRate(rate) && playing) void again(); }
  /** So many a minute from here; the tempos after it change by as much. */
  function set(to: number) { if (written && to > 0) go(to / written[1]); }
  function typed(e: Event) {
    const box = e.currentTarget as HTMLInputElement;
    set(Number.parseInt(box.value, 10) || 0);
    box.value = String(count ?? "");
  }
  // One step a press, and on while it is held.
  let timer: ReturnType<typeof setTimeout> | undefined, ran = false;
  function hold(by: number) {
    release(); ran = false;
    const on = () => { ran = true; set(count! + by); timer = setTimeout(on, 70); };
    timer = setTimeout(on, 450);
  }
  function release() { clearTimeout(timer); timer = undefined; }
  function step(by: number) { release(); if (!ran) set(count! + by); ran = false; }
  function silence(part: number) {
    const next = new Set(muted);
    if (!next.delete(part)) next.add(part);
    muted = next;
    player.mute(part, next.has(part));
  }
  /** Only this one, or all of them again. */
  function alone(part: number) {
    const all = sound!.parts.map((_, k) => k), only = all.every((k) => muted.has(k) === (k !== part));
    muted = new Set(only ? [] : all.filter((k) => k !== part));
    all.forEach((k) => player.mute(k, muted.has(k)));
  }
</script>

{#snippet controls()}
    {#if who && sound}
      <div class="who">
        {#each sound.parts as p, k}
          <div class="row"><button class="name" class:off={muted.has(k)} aria-pressed={!muted.has(k)} onclick={() => silence(k)} title={muted.has(k) ? "Let it sound" : "Silence it"}>{p.name || `Instrument ${k + 1}`}</button>
            <button class="btn ghost" onclick={() => alone(k)}>Alone</button></div>
          {#if p.standin}<p class="sent" data-standin={k}>No {p.standin} recording: played with the {soundName(p.sound).toLowerCase()}.</p>{/if}
          {#if offered.length}
            <Dropdown class="sound" label={`What ${p.name || `instrument ${k + 1}`} is played with`} value={choices[p.sound] ?? ""} onpick={(v) => give(p.sound, v)} data-part-sound={k}
              options={[{ value: "", label: "As written" }, ...offered.map((o) => ({ value: o.value, label: o.name }))]} />
          {/if}
        {/each}
        {#if sentTo}<p class="sent">Sent to {sentTo} over MIDI.</p>{/if}
      </div>
    {/if}
    <div class="line">
      {#if onclose}{@render press()}{/if}
      {#snippet pace(by: number, says: string, Icon: typeof Minus)}
        <button class="vbtn small" disabled={count === null} title={says} aria-label={says} onclick={() => step(by)}
          onpointerdown={() => hold(by)} onpointerup={release} onpointerleave={release} onpointercancel={release} oncontextmenu={(e) => e.preventDefault()}><Icon size={17} strokeWidth={1.75} /></button>
      {/snippet}
      {@render pace(-1, "Slower", Minus)}
      <label class="figure" title={`How fast: ${beats}.${written && rate !== 1 ? ` Written: ${Math.round(written[1])}.` : ""}`}>
        <svg viewBox={`-20 -900 ${note.w + (dotted ? 240 : 60)} 1080`} aria-hidden="true"><g transform="scale(1 -1)" fill="currentColor"><path d={note.d} />
          {#if dotted}<path d={GLYPHS.E1E7.d} transform={`translate(${note.w + 70} 20)`} />{/if}</g></svg>
        <span aria-hidden="true">=</span>
        <input class="num" inputmode="numeric" enterkeyhint="done" maxlength="3" value={count ?? "–"} disabled={count === null} aria-label={`How fast, in ${beats}`} data-tempo
          onfocus={(e) => e.currentTarget.select()} onchange={typed} onkeydown={(e) => { e.stopPropagation(); if (e.key === "Enter") e.currentTarget.blur(); }} /></label>
      {@render pace(1, "Faster", Plus)}
      {#if rate !== 1}<button class="vbtn small" onclick={() => go(1)} title="The tempo written" aria-label="The tempo written"><RotateCcw size={17} strokeWidth={1.75} /></button>{/if}
      <button class="vbtn small" class:on={click} aria-pressed={click} onclick={() => { click = !click; player.click = click; }} title="A click on every beat" aria-label="Click"><Metronome size={18} strokeWidth={1.75} /></button>
      {#if (sound?.parts.length ?? 0) > 1 || (canOffer && sound)}
        <button class="vbtn small" class:on={who} aria-expanded={who} onclick={() => { who = !who; if (who) offer(); }} title="Which instruments sound" aria-label="Instruments"><Users size={18} strokeWidth={1.75} /></button>
      {/if}
      {#if onclose}<button class="vbtn small" onclick={() => { stop(); onclose(); }} title="Stop listening" aria-label="Stop listening"><X size={18} strokeWidth={1.75} /></button>{/if}
    </div>
{/snippet}

{#snippet press()}
<button class="vbtn small" class:on={playing} onclick={toggle} title={playing ? "Stop (Space)" : "Play from here (Space)"} aria-label={playing ? "Stop" : "Play"} data-play={playing}>
  {#if playing || opening}<Square size={17} strokeWidth={1.75} fill="currentColor" />{:else}<Play size={19} strokeWidth={1.75} />{/if}</button>

{/snippet}

{#snippet loading()}
  {#if opening && having}<div class="loading"><Downloading got={having.got} total={having.total} compact /></div>{/if}
{/snippet}

{#if onclose}
  <div class="listen docked" class:corner={small} data-listen>
    {@render loading()}
    {#if small}<div class="line">{@render press()}<button class="vbtn small" onclick={onmore} title="How fast, and the rest" aria-label="How fast, and the rest"><SlidersHorizontal size={18} strokeWidth={1.75} /></button></div>
    {:else}{@render controls()}{/if}</div>
{:else}
  {@render press()}
  {#if playing}<div class="listen">{@render controls()}</div>
  {:else if opening && having}<div class="listen">{@render loading()}</div>{/if}
{/if}

<style>
  .vbtn { flex: none; min-width: 40px; height: 40px; padding: 0 6px; border: 1px solid transparent; border-radius: 999px; background: transparent; color: var(--text);
    display: inline-flex; align-items: center; justify-content: center; cursor: pointer; }
  :global(:where(html:not(.tablet))) .vbtn:hover:not(:disabled) { background: var(--control-hover); }
  .vbtn.on { background: var(--control-active); color: var(--accent); }
  .vbtn:disabled { opacity: .35; }
  .listen { position: absolute; right: 0; bottom: calc(100% + 8px); background: var(--popover); border: 1px solid var(--line-popover); border-radius: 24px; box-shadow: var(--shadow-float); }
  .docked { left: 50%; right: auto; bottom: calc(18px + var(--below, 0px) + var(--safe-bottom)); transform: translateX(-50%); z-index: 11; max-width: calc(100% - 16px); }
  .docked.corner { left: auto; right: 10px; bottom: calc(10px + var(--below, 0px) + var(--safe-bottom)); transform: none; opacity: .86; }
  .docked .vbtn { min-width: 48px; height: 48px; }
  .docked .line { gap: 4px; padding: 4px 6px; }
  .line { display: flex; align-items: center; gap: 2px; padding: 3px 5px; justify-content: flex-end; }
  .figure { height: 40px; padding: 0 2px; display: inline-flex; align-items: center; gap: 4px; color: var(--text); cursor: text; }
  .figure svg { height: 22px; width: auto; }
  .figure input { width: 4ch; height: 32px; padding: 0; box-sizing: content-box; text-align: center; color: var(--text); background: none; border: 0; border-bottom: 1px solid var(--line); border-radius: 0; font: inherit; }
  .figure input:focus { outline: none; border-bottom-color: var(--accent); }
  .who { max-height: 45vh; overflow: auto; padding: 10px 8px 6px 14px; border-bottom: 1px solid var(--line); min-width: 230px; }
  .row { display: flex; align-items: center; gap: var(--s2); }
  .name { flex: 1; min-height: 42px; text-align: left; background: none; border: 0; color: var(--text); font: var(--text-control) var(--font-ui); cursor: pointer; }
  .name.off { color: var(--text-dim); text-decoration: line-through; }
  .who > :global(.sound) { width: 100%; margin: 0 0 var(--s2); font-size: var(--text-small); }
  .sent { margin: var(--s1) 0; font-size: var(--text-small); color: var(--text-muted); }
  .loading { padding: 10px 14px; min-width: 280px; }
</style>
