<script lang="ts">
  import Downloading from "../Downloading.svelte";
  // Play's keys: the Instruments tab's keys under the music, to play along
  // with the part on the stand.  The sound follows the part (its "To Xylo."
  // included) at the bar that plays, or in free play at the pages in view;
  // another can be picked.  The MIDI keyboard and the M32 play through it as
  // on the Instruments tab (`liveplay.svelte.ts`), while it is open and Play
  // is shown.  Loaded only when it is opened.
  import { Minus, Plus, X } from "@lucide/svelte";
  import { untrack } from "svelte";
  import Keys from "../instruments/Keys.svelte";
  import Pads from "../instruments/Pads.svelte";
  import { LivePlay, type Options } from "../../lib/liveplay.svelte";
  import { Following, instrumentFor } from "../../lib/following";
  import type { Sound } from "../../lib/player";

  let { load, bar, range, active, playback, onplayback, transport, onclose }: {
    /** The piece's sound, as playback has it: what each bar of each part sounds with. */
    load: () => Promise<Sound>;
    /** The bar the keys follow: the one playing, or where it stopped; else the first in view. */
    bar: number | null;
    /** The bars in view, from the first up to (not with) the second. */
    range: [number, number] | null;
    /** Play is shown, and the panel may have the keyboard. */
    active: boolean;
    /** The piece plays while one plays (else free play: nothing moves by itself). */
    playback: boolean;
    onplayback: (on: boolean) => void;
    transport?: Options["transport"];
    onclose: () => void;
  } = $props();

  const play = new LivePlay({ where: "play", transport: untrack(() => transport) });
  play.effects();
  void play.start();
  // the press that opened it counts: the sound may start without another
  play.wake();
  $effect(() => { if (active) return untrack(() => play.attach()); });

  let sound = $state.raw<Sound | null>(null);
  let failed = $state(false);
  untrack(() => load()).then((s) => (sound = s), () => (failed = true));
  let part = $state(0);
  const parts = $derived(sound?.parts ?? []);
  const following = $derived(sound ? new Following(sound, Math.min(part, Math.max(0, parts.length - 1))) : null);
  const keyList = $derived(play.list.map((i) => i.key));
  const toKey = (what: string | null) => (what ? instrumentFor(keyList, what) : null);
  const nameOf = (key: string) => play.list.find((i) => i.key === key)?.name ?? key;
  // free play: the other sounds the part has on the pages in view, one press away
  const here = $derived.by(() => {
    if (playback || !following || !range) return [];
    const out: string[] = [];
    for (const w of following.along(range[0], range[1])) { const k = toKey(w); if (k && !out.includes(k)) out.push(k); }
    return out;
  });
  let tapped = $state<string | null>(null);
  // another page, or playback: the part's own sound again
  $effect(() => { void range?.[0]; void range?.[1]; void playback; tapped = null; });
  const atBar = $derived(following && bar !== null ? toKey(following.at(bar)) : null);
  // Changed once the page that brought it is on the screen: the other keys
  // are drawn and their recordings asked for after the turn's own frame.
  $effect(() => {
    const f = tapped ?? atBar;
    if (f === untrack(() => play.follow)) return;
    let t: ReturnType<typeof setTimeout> | undefined;
    const r = requestAnimationFrame(() => { t = setTimeout(() => (play.follow = f), 0); });
    return () => { cancelAnimationFrame(r); clearTimeout(t); };
  });

  const chosen = $derived(play.chosen);
  function another(e: Event) {
    const box = e.currentTarget as HTMLSelectElement, key = box.value;
    box.value = "";
    if (key) void play.choose(key);
  }
  const octave = (by: number) => { play.set.octave = Math.max(-4, Math.min(4, play.set.octave + by)); };
</script>

<section class="keysbar" aria-label="Instruments" data-play-keys onpointerdown={() => { if (!play.awake) play.wake(); }}>
  <div class="row">
    <div class="now">
      <span class="name" data-sound={play.key}>{chosen?.name ?? "Instruments"}</span>
      {#if play.picked}<button class="vbtn text small" onclick={() => { play.followPart(); tapped = null; }} data-follow>Follow the part</button>
      {:else if failed}<span class="dim">The part's sound could not be read</span>
      {:else if sound}<span class="dim">{parts.length > 1 ? parts[part]?.name || `Part ${part + 1}` : "The part's sound"}</span>{/if}
    </div>
    <!-- shown with one sound too, so the panel keeps its height from page to page and the music does not move -->
    {#if here.length}
      <div class="seg" role="group" aria-label="Sounds on these pages">
        {#each here as k (k)}<button class:on={!play.picked && play.key === k} aria-pressed={!play.picked && play.key === k} onclick={() => { play.followPart(); tapped = k; }}>{nameOf(k)}</button>{/each}
      </div>
    {/if}
    <span class="grow"></span>
    {#if parts.length > 1}
      <select class="field" aria-label="Which part" value={String(part)} onchange={(e) => { part = Number(e.currentTarget.value); play.followPart(); }}>
        {#each parts as p, k (k)}<option value={String(k)}>{p.name || `Part ${k + 1}`}</option>{/each}
      </select>
    {/if}
    <select class="field" aria-label="Another sound" value="" onchange={another} data-another>
      <option value="">Another sound…</option>
      {#each play.groups as g (g.family)}<optgroup label={g.family}>{#each g.list as i (i.key)}<option value={i.key}>{i.name}</option>{/each}</optgroup>{/each}
    </select>
    {#if chosen?.pitched}
      <div class="oct" role="group" aria-label="Octave">
        <button class="vbtn small" onclick={() => octave(-1)} disabled={play.set.octave <= -4} title="Octave lower" aria-label="Octave lower"><Minus size={18} strokeWidth={1.75} /></button>
        <span class="figure" aria-live="polite">{play.set.octave > 0 ? `+${play.set.octave}` : play.set.octave}</span>
        <button class="vbtn small" onclick={() => octave(1)} disabled={play.set.octave >= 4} title="Octave higher" aria-label="Octave higher"><Plus size={18} strokeWidth={1.75} /></button>
      </div>
    {/if}
    <div class="seg" role="group" aria-label="Playback">
      <button class:on={!playback} aria-pressed={!playback} onclick={() => onplayback(false)} title="Nothing plays and nothing moves: the music stays where it is." data-free>Free play</button>
      <button class:on={playback} aria-pressed={playback} onclick={() => onplayback(true)} title="The piece plays, and the keys sound over it." data-with>With playback</button>
    </div>
    <button class="vbtn small" onclick={onclose} title="Close the keys" aria-label="Close the keys"><X size={20} strokeWidth={1.75} /></button>
  </div>
  {#if chosen?.pitched}
    <Keys low={play.range[0]} high={play.range[1]} reach={play.keys?.playable ?? null} down={play.down} onpress={(id, n, v) => play.press(id, n, v)} onrelease={(id) => play.release(id)} />
  {:else if chosen}
    <Pads pads={play.pads} down={play.down} onpress={(id, n, v) => play.press(id, n, v, undefined, false, true)} onrelease={(id) => play.release(id)} />
  {/if}
  {#if play.loading && play.having}<Downloading got={play.having.got} total={play.having.total} />
  {:else if play.loading}<p class="dim small" aria-live="polite">Getting the recordings ready…{play.loadingText ? ` ${play.loadingText}.` : ""}</p>{/if}
  {#if !play.loading && play.unhad}<p class="dim small">Not downloaded yet: {play.unhad} Connect to the server to download it.</p>{/if}
  {#if !play.awake}<p class="dim small">Press a key to start the sound.</p>{/if}
</section>

<style>
  /* Under the music, as the drawing tools' tray is (PlayTools): it takes from
     the stage, never from the size the pages are laid out for. */
  .keysbar { flex: none; background: var(--chrome); border-top: 1px solid var(--line); display: flex; flex-direction: column; gap: 6px;
    padding: 6px 8px calc(8px + env(safe-area-inset-bottom)); z-index: 11; max-height: 70vh; overflow-y: auto; }
  /* the keys keep their height: the row and the strip are not squeezed (Keys is two elements of its own) */
  .keysbar > :global(*) { flex-shrink: 0; }
  .row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .now { display: flex; align-items: baseline; gap: 8px; min-width: 0; padding: 0 4px; }
  .name { color: var(--text-strong); font-size: var(--text-control); font-weight: 600; white-space: nowrap; }
  .dim { color: var(--text-dim); font-size: var(--text-small); white-space: nowrap; }
  .small { margin: 0; }
  .grow { flex: 1; }
  .oct { display: flex; align-items: center; gap: 2px; }
  .oct .figure { min-width: 2.2em; text-align: center; font-size: var(--text-control); }
  select.field { max-width: 14em; }
</style>
