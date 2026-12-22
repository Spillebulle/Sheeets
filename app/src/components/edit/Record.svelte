<script lang="ts" module>
  /** Where a take goes and how its keys are written, from the editor. */
  export type Place = {
    part: string; p: number; staff: number; measure: number; name: string; drums: boolean;
    /** The bars from `measure` on: quarters and beat (`take.beatOf`). */
    metre: (measure: number) => { quarters: number; beat: number };
    write: (key: number) => Pitch | null;
    /** On drums, the feet (written in the second voice). */
    lower: (key: number) => boolean;
  };
</script>

<script lang="ts">
  // Recording a take from a MIDI keyboard in Edit (house style: a strip at the
  // foot, like the sign and rest strips).  To a click with a count-in, from
  // the piece's own tempo and metre at the bar the take starts at (the desk's
  // `sound`), or following the player with no click.  A take is one edit
  // (`record`), so one step to undo; the bars that were a close call become
  // doubts with the other way offered.  The last minutes of playing are kept,
  // so a take can be kept after it was played.  Step entry (a key at a time)
  // is EditSurface's; while this records it hears nothing.
  import { onDestroy } from "svelte";
  import { CircleDot, CircleStop, KeyboardMusic, X } from "@lucide/svelte";
  import Dropdown from "../Dropdown.svelte";
  import Toggle from "../Toggle.svelte";
  import { midi, type Message } from "../../lib/midi";
  import { sharedContext } from "../../lib/audio";
  import type { Sound } from "../../lib/player";
  import { audioTimeOf, calibrated, Click, clickTimes, Keys, Kept, loadRecord, saveRecord, type RecordSettings } from "../../lib/recorder";
  import { follow, gridOf, quantiseWithDoubts, recordOp, type GridBar, type Pitch } from "../../lib/take";
  import type { Op } from "../../lib/editor";

  let { place, sound, ontake, onclose, recording = $bindable(false), kept }: {
    place: () => Place | null;
    sound: () => Promise<Sound>;
    /** The take as one edit; true when it was made. */
    ontake: (op: Op, said: string) => Promise<boolean>;
    onclose: () => void;
    recording?: boolean;
    /** The last minutes of playing (EditSurface keeps them while Edit is open). */
    kept: Kept;
  } = $props();

  const set = $state(loadRecord());
  $effect(() => saveRecord($state.snapshot(set)));

  type Stage = "idle" | "loading" | "counting" | "recording" | "calibrating";
  let stage = $state<Stage>("idle");
  let said = $state("");
  let beat = $state(-1);                      // the click heard last (count-in shown)
  let notes = $state(0);
  let midiTick = $state(0);
  const stopWatch = midi.watch(() => (midiTick += 1));
  const ports = $derived((void midiTick, midi.ports.filter((p) => p.kind === "input" && p.connected)));
  const status = $derived((void midiTick, midi.status));

  let keys = new Keys(), click: Click | null = null, zero = 0, ctx: AudioContext | null = null, grid: GridBar[] = [];
  let where: Place | null = null, taps: number[] = [], clicks: number[] = [];
  let stopHear = midi.hear(heard);
  onDestroy(() => { stopHear(); stopWatch(); click?.stop(); recording = false; });

  $effect(() => { recording = stage === "counting" || stage === "recording" || stage === "calibrating"; });

  async function connect() { await midi.start(); }

  /** The piece's bars from the take's first, as the click plays them. */
  function barsFrom(s: Sound, at: Place, many: number) {
    const seen = new Map<number, number>();
    for (const [measure, start, end] of s.bars) if (!seen.has(measure)) seen.set(measure, end - start);
    let last = seen.get(at.measure) ?? 2;
    return Array.from({ length: many }, (_, k) => {
      const m = at.measure + k, metre = at.metre(m), seconds = seen.get(m) ?? (last / at.metre(m - 1 < at.measure ? at.measure : m - 1).quarters) * metre.quarters;
      last = seconds;
      return { seconds, quarters: metre.quarters, beat: metre.beat };
    });
  }

  async function start() {
    if (stage !== "idle") return;
    if (status !== "ready") await connect();
    where = place();
    if (!where) { said = "Tap the bar the take is to begin in first."; return; }
    ctx = sharedContext();
    if (ctx.state === "suspended") await ctx.resume();
    keys = new Keys(); notes = 0; said = "";
    if (set.mode === "follow") { stage = "recording"; zero = 0; grid = []; said = "Play: the first note is the first beat."; return; }
    stage = "loading";
    try {
      const s = await sound();
      grid = gridOf(barsFrom(s, where, 400), set.rate, 400);
    } catch (e) { stage = "idle"; said = (e as Error).message || "The tempo could not be had."; return; }
    if (stage !== "loading") return;
    zero = ctx.currentTime + 0.25 + set.countIn * grid[0].seconds;
    const times = clickTimes(grid, set.countIn), counting = set.countIn * Math.max(1, Math.round(grid[0].quarters / grid[0].beat));
    stage = set.countIn ? "counting" : "recording";
    click = new Click(ctx, times, zero);
    click.start((k) => {
      const at = zero + times[k].at, wait = Math.max(0, (at - ctx!.currentTime) * 1000);
      setTimeout(() => { beat = k; if (k >= counting && stage === "counting") stage = "recording"; }, wait);
    });
  }

  function heard(m: Message) {
    if (m.kind !== "on" && m.kind !== "off") return;
    if (stage === "calibrating") { if (m.kind === "on" && ctx) taps.push(audioTimeOf(ctx, m.time)); return; }
    if (stage !== "recording" && stage !== "counting") return;
    if (set.mode === "follow") {
      const at = m.time / 1000;
      if (m.kind === "on") { keys.on(m.a, at, m.b); notes++; } else keys.off(m.a, at);
      return;
    }
    const at = audioTimeOf(ctx!, m.time) - set.offset / 1000 - zero;
    if (m.kind === "on") { keys.on(m.a, at, m.b); notes++; } else keys.off(m.a, at);
  }

  async function stop() {
    click?.stop(); click = null;
    if (stage === "loading") { stage = "idle"; return; }
    if (stage !== "recording" && stage !== "counting") return;
    const now = set.mode === "follow" ? performance.now() / 1000 : audioTimeOf(ctx!, performance.now()) - set.offset / 1000 - zero;
    const played = keys.close(now);
    stage = "idle";
    if (!played.length) { said = "Nothing was played."; return; }
    await keep(played, set.mode === "follow");
  }

  /** A take written in, to the click's bars or to the bars found in it. */
  async function keep(played: ReturnType<Keys["close"]>, following: boolean) {
    const at = where ?? place();
    if (!at) { said = "Tap the bar the take is to begin in first."; return; }
    let bars = grid;
    if (following) {
      let s: Sound | null = null;
      try { s = await sound(); } catch { s = null; }
      const plan = barsFrom(s ?? { bars: [] } as unknown as Sound, at, 400);
      const first = plan[0], beatSeconds = (first.seconds / first.quarters) * first.beat / set.rate;
      const start = Math.min(...played.map((p) => p.on));
      const shifted = played.map((p) => ({ ...p, on: p.on - start, off: p.off === null ? null : p.off - start }));
      const span = Math.max(...shifted.map((p) => p.off ?? p.on));
      const many = Math.min(400, Math.ceil(span / (first.seconds / set.rate)) + 4);
      bars = follow(shifted, beatSeconds, plan.slice(0, many), many, { grid: set.grid });
      played = shifted;
    }
    const q = quantiseWithDoubts(played, bars, { grid: set.grid, triplets: set.triplets, voices: set.voices, drums: at.drums, lower: at.lower });
    if (!q.notes.length) { said = "Nothing was played inside the bars."; return; }
    const op = recordOp(q, { part: at.part, measure: at.measure, staff: at.staff }, at.write, bars, q.unsure) as Op;
    const n = q.notes.reduce((s, x) => s + x.keys.length, 0);
    const doubtful = q.unsure.length ? ` ${q.unsure.length} ${q.unsure.length === 1 ? "bar was a close call and is" : "bars were close calls and are"} listed to check.` : "";
    const ok = await ontake(op, `Recorded ${n} note${n === 1 ? "" : "s"} over ${q.bars} bar${q.bars === 1 ? "" : "s"}.${doubtful}`);
    if (!ok) said = "The take could not be written there.";
  }

  /** What was just played, kept after the fact: the last stretch with no
   *  long gap, its tempo found from it. */
  async function keepLast() {
    if (stage !== "idle") return;
    const played = kept.last();
    if (!played.length) { said = "Nothing has been played since Edit was opened."; return; }
    where = place();
    await keep(played, true);
  }

  /** Taps along to clicks: how late keys come against the click as heard. */
  async function calibrate() {
    if (stage !== "idle") return;
    if (status !== "ready") await connect();
    ctx = sharedContext();
    if (ctx.state === "suspended") await ctx.resume();
    const begin = ctx.currentTime + 0.4;
    clicks = Array.from({ length: 12 }, (_, k) => begin + k * 0.6);
    taps = [];
    stage = "calibrating";
    said = "Play any key with each click (12 clicks).";
    click = new Click(ctx, clicks.map((at, k) => ({ at: at - begin, downbeat: k % 4 === 0 })), begin);
    click.start();
    setTimeout(() => {
      click?.stop(); click = null;
      const found = calibrated(clicks, taps);
      stage = "idle";
      if (found === null) { said = "Too few keys came with the clicks to tell. Try again."; return; }
      set.offset = found; set.calibrated = true;
      said = found >= 0 ? `Your keys came ${found} ms after the click. Takes are moved back by that.` : `Your keys came ${-found} ms before the click. Takes are moved on by that.`;
    }, (clicks[clicks.length - 1] - ctx.currentTime + 0.6) * 1000);
  }

  const GRIDS: [number, string][] = [[1, "Quarters"], [0.5, "Eighths"], [0.25, "Sixteenths"], [0.125, "32nds"]];

  // For a keyboard's own buttons (the M32's Rec, Stop, Quantize, Metro, Loop: EditSurface).
  /** Record, or stop and write the take. */
  export function toggle() { if (stage === "idle") void start(); else void stop(); }
  /** Stop and write the take; false where nothing was being recorded. */
  export function halt(): boolean { if (stage === "idle" || stage === "calibrating") return false; void stop(); return true; }
  /** The shortest note a take is written in, round the four; its name. */
  export function nextGrid(): string {
    if (stage !== "idle") return "";
    const k = GRIDS.findIndex(([v]) => v === set.grid);
    set.grid = GRIDS[(k + 1) % GRIDS.length][0];
    return GRIDS[(k + 1) % GRIDS.length][1];
  }
  /** To a click, or following: true for a click. */
  export function nextMode(): boolean { if (stage === "idle") set.mode = set.mode === "click" ? "follow" : "click"; return set.mode === "click"; }
  export function keepPlayed() { void keepLast(); }
  /** Whether takes go to a click (the M32's Metro light). */
  export function toClick(): boolean { return set.mode === "click"; }
  let unfolded = $state(false);   // the settings, on a phone
  const RATES = [0.5, 0.6, 0.75, 0.9, 1, 1.1, 1.25];
  const counting = $derived(stage === "counting" && beat >= 0 ? `Counting in: ${beat + 1}` : "");
  const line = $derived(counting || (stage === "recording" ? `Recording · ${notes} note${notes === 1 ? "" : "s"}` : stage === "loading" ? "Getting the tempo…" : said));
</script>

<div class="record" role="group" aria-label="Record from a MIDI keyboard" data-record>
  <div class="row main">
    {#if stage === "recording" || stage === "counting" || stage === "loading"}
      <button class="btn danger" type="button" onclick={stop} title="Stop and write the take"><CircleStop size={18} strokeWidth={1.75} />Stop</button>
    {:else}
      <button class="btn primary" type="button" disabled={stage === "calibrating"} onclick={start} title={set.mode === "click" ? "Count in, then record to the click from the bar selected" : "Record from the bar selected; the first note is its first beat"}>
        <CircleDot size={18} strokeWidth={1.75} />Record</button>
      <button class="btn outline" type="button" disabled={stage !== "idle"} onclick={keepLast} title="Write in what was just played on the keyboard, from the bar selected, its tempo found from the playing">Keep what I played</button>
    {/if}
    <span class="said" class:live={stage !== "idle"} aria-live="polite">{line}</span>
    <span class="grow"></span>
    {#if status === "ready" && ports.length}
      <span class="device" title="The MIDI keyboard heard"><KeyboardMusic size={16} strokeWidth={1.5} />{ports.map((p) => p.name).join(", ")}</span>
    {:else}
      <button class="btn outline" type="button" disabled={status === "asking"} onclick={connect}><KeyboardMusic size={16} strokeWidth={1.5} />{status === "ready" ? "No keyboard found" : "Use a MIDI keyboard"}</button>
    {/if}
    <button class="btn ghost unfold" type="button" aria-expanded={unfolded} onclick={() => (unfolded = !unfolded)}>{unfolded ? "Fewer" : "Settings"}</button>
    <button class="vbtn" type="button" onclick={() => { void stop(); onclose(); }} title="Close recording" aria-label="Close recording"><X size={18} strokeWidth={1.75} /></button>
  </div>
  <div class="row opts" class:unfolded>
    <div class="seg" role="group" aria-label="How the beat is found">
      <button class:on={set.mode === "click"} aria-pressed={set.mode === "click"} disabled={stage !== "idle"} onclick={() => (set.mode = "click")} title="A click and a count-in from the piece's own tempo">To a click</button>
      <button class:on={set.mode === "follow"} aria-pressed={set.mode === "follow"} disabled={stage !== "idle"} onclick={() => (set.mode = "follow")} title="No click: the tempo is found from the playing">Following me</button>
    </div>
    <label class="opt"><span>Shortest</span>
      <Dropdown class="opt-box" bind:value={set.grid} disabled={stage !== "idle"} options={GRIDS.map(([value, label]) => ({ value, label }))} /></label>
    <span class="opt"><span id="rec-triplets">Triplets</span><Toggle on={set.triplets} labelledby="rec-triplets" disabled={stage !== "idle"} onchange={(on) => (set.triplets = on)} title="Beats may be written as triplets" /></span>
    <span class="opt"><span id="rec-voices">Two voices</span><Toggle on={set.voices === 2} labelledby="rec-voices" disabled={stage !== "idle"} onchange={(on) => (set.voices = on ? 2 : 1)} title="Notes held under others, or the feet on drums, in a voice of their own" /></span>
    {#if set.mode === "click"}
      <label class="opt"><span>Count-in</span>
        <Dropdown class="opt-box" bind:value={set.countIn} disabled={stage !== "idle"} options={[{ value: 0, label: "None" }, { value: 1, label: "1 bar" }, { value: 2, label: "2 bars" }]} /></label>
    {/if}
    <label class="opt"><span>Tempo</span>
      <Dropdown class="opt-box" bind:value={set.rate} disabled={stage !== "idle"} options={RATES.map((r) => ({ value: r, label: r === 1 ? "As written" : `${Math.round(r * 100)} %` }))} /></label>
    <button class="btn ghost" type="button" disabled={stage !== "idle"} onclick={calibrate}
      title="Play a key with each of twelve clicks: how late keys come is taken out of every take">{set.calibrated ? `Delay ${set.offset} ms` : "Set the delay…"}</button>
  </div>
</div>

<style>
  .record { flex: none; display: flex; flex-direction: column; gap: 6px; padding: 8px 12px; background: var(--popover); border-top: 1px solid var(--line-popover); }
  .row { display: flex; align-items: center; gap: var(--s2); flex-wrap: wrap; }
  .row .btn { height: 42px; }
  .said { color: var(--text-muted); font-size: var(--text-control); min-width: 0; }
  .said.live { color: var(--text-strong); font-weight: 600; font-variant-numeric: tabular-nums; }
  .grow { flex: 1; }
  .device { display: inline-flex; align-items: center; gap: 6px; color: var(--text-dim); font-size: var(--text-small); max-width: 40vw; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .opts { color: var(--text-muted); font-size: var(--text-small); }
  .opt { display: inline-flex; align-items: center; gap: 6px; }
  /* (as wide whatever is chosen: the row does not move) */
  .opt > :global(.opt-box) { height: var(--h-button); width: 9.5em; }
  :global(html.tablet) .opt > :global(.opt-box) { height: var(--h-nav); }
  .seg button { height: var(--h-button); padding: 0 12px; }
  :global(html.tablet) .seg button { height: var(--h-nav); }
  .unfold { display: none; }
  @media (max-width: 520px) {
    .device { display: none; }
    .unfold { display: inline-flex; }
    .main { flex-wrap: nowrap; gap: 6px; }
    .main .btn { padding: 0 10px; }
    .said:empty { display: none; }
    .opts:not(.unfolded) { display: none; }
  }
</style>
