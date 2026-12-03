<script lang="ts">
  // Playing the piece back while it is edited: from the bar that is selected,
  // with the edits that are not saved yet.  And while it is read (`onclose`): then
  // the controls stay, and the bar to go on from is the one that was tapped.
  import { onDestroy } from "svelte";
  import { Metronome, Minus, Play, Plus, SlidersHorizontal, Square, Users, X } from "@lucide/svelte";
  import { Player, startOf, type Sound } from "../../lib/player";

  let { load, from, onbar, onfail, onclose, small = false, onmore }: {
    /** `small`: only the button, over the music; `onmore` asks for the rest. */
    onclose?: () => void; small?: boolean; onmore?: () => void;
    load: () => Promise<Sound>; from: () => number; onbar: (measure: number | null) => void; onfail: (why: string) => void;
  } = $props();

  let playing = $state(false);
  let opening = $state(false);
  let percent = $state(100);
  let click = $state(false);
  let who = $state(false);
  let sound = $state.raw<Sound | null>(null);
  let muted = $state.raw(new Set<number>());
  let wanted = 0;

  const player = new Player({ bar: (measure) => { if (measure === null) { playing = false; who = false; } onbar(measure); } });
  onDestroy(() => player.close());

  export async function toggle() {
    if (playing || opening) { stop(); return; }
    player.wake();
    const mine = ++wanted;
    opening = true;
    try {
      const got = await load();
      if (mine !== wanted) return;
      if (!got.notes.length && !got.strokes.length && !got.rolls.length) { onfail("There is nothing to play yet."); return; }
      await player.prepare(got);
      if (mine !== wanted) return;
      sound = got;
      player.play(got, startOf(got, from()));
      playing = player.playing;
    } catch (e) { onfail((e as Error).message); }
    finally { if (mine === wanted) opening = false; }
  }
  export function stop() { wanted++; opening = false; player.stop(); }

  /** On from another bar, if it plays; else from there when it does. */
  export function seek(measure: number) { if (playing && sound) player.play(sound, startOf(sound, measure)); }

  function faster(by: number) { percent = Math.min(200, Math.max(25, percent + by)); player.setRate(percent / 100); }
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
        {/each}
      </div>
    {/if}
    <div class="line">
      {#if onclose}{@render press()}{/if}
      <button class="vbtn small" onclick={() => faster(-5)} disabled={percent <= 25} title="Slower" aria-label="Slower"><Minus size={17} strokeWidth={1.75} /></button>
      <button class="figure" onclick={() => faster(100 - percent)} title="How fast, against the tempo written. Press for the tempo written.">{percent} %</button>
      <button class="vbtn small" onclick={() => faster(5)} disabled={percent >= 200} title="Faster" aria-label="Faster"><Plus size={17} strokeWidth={1.75} /></button>
      <button class="vbtn small" class:on={click} aria-pressed={click} onclick={() => { click = !click; player.click = click; }} title="A click on every beat" aria-label="Click"><Metronome size={18} strokeWidth={1.75} /></button>
      {#if (sound?.parts.length ?? 0) > 1}
        <button class="vbtn small" class:on={who} aria-expanded={who} onclick={() => (who = !who)} title="Which instruments sound" aria-label="Instruments"><Users size={18} strokeWidth={1.75} /></button>
      {/if}
      {#if onclose}<button class="vbtn small" onclick={() => { stop(); onclose(); }} title="Stop listening" aria-label="Stop listening"><X size={18} strokeWidth={1.75} /></button>{/if}
    </div>
{/snippet}

{#snippet press()}
<button class="vbtn small" class:on={playing} onclick={toggle} title={playing ? "Stop (Space)" : "Play from here (Space)"} aria-label={playing ? "Stop" : "Play"} data-play={playing}>
  {#if playing || opening}<Square size={17} strokeWidth={1.75} fill="currentColor" />{:else}<Play size={19} strokeWidth={1.75} />{/if}</button>

{/snippet}

{#if onclose}
  <div class="listen docked" class:corner={small} data-listen>
    {#if small}<div class="line">{@render press()}<button class="vbtn small" onclick={onmore} title="How fast, and the rest" aria-label="How fast, and the rest"><SlidersHorizontal size={18} strokeWidth={1.75} /></button></div>
    {:else}{@render controls()}{/if}</div>
{:else}
  {@render press()}
  {#if playing}<div class="listen">{@render controls()}</div>{/if}
{/if}

<style>
  .vbtn { flex: none; min-width: 40px; height: 40px; padding: 0 6px; border: 1px solid transparent; border-radius: 999px; background: transparent; color: var(--text);
    display: inline-flex; align-items: center; justify-content: center; cursor: pointer; }
  .vbtn:hover:not(:disabled) { background: var(--control-hover); }
  .vbtn.on { background: var(--control-active); color: var(--accent); }
  .vbtn:disabled { opacity: .35; }
  .listen { position: absolute; right: 0; bottom: calc(100% + 8px); background: var(--popover); border: 1px solid var(--line-popover); border-radius: 24px; box-shadow: var(--shadow-float); }
  .docked { left: 50%; right: auto; bottom: calc(18px + env(safe-area-inset-bottom)); transform: translateX(-50%); z-index: 11; max-width: calc(100% - 16px); }
  .docked.corner { left: auto; right: 10px; bottom: calc(10px + env(safe-area-inset-bottom)); transform: none; opacity: .86; }
  .docked .vbtn { min-width: 48px; height: 48px; }
  .docked .line { gap: 4px; padding: 4px 6px; }
  .line { display: flex; align-items: center; gap: 2px; padding: 3px 5px; justify-content: flex-end; }
  .figure { min-width: 58px; height: 40px; padding: 0; text-align: center; color: var(--text); background: none; border: 0; cursor: pointer; }
  .who { max-height: 45vh; overflow: auto; padding: 10px 8px 6px 14px; border-bottom: 1px solid var(--line); min-width: 230px; }
  .row { display: flex; align-items: center; gap: var(--s2); }
  .name { flex: 1; min-height: 42px; text-align: left; background: none; border: 0; color: var(--text); font: var(--text-control) var(--font-ui); cursor: pointer; }
  .name.off { color: var(--text-dim); text-decoration: line-through; }
</style>
