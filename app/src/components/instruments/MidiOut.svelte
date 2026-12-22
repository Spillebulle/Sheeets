<script lang="ts">
  // Where what is played can be sent over MIDI, so another program makes the
  // sound (Komplete Kontrol, Kontakt, a DAW): which port, what goes there, on
  // which channel, and how much later.  The settings are this device's.
  import { Cable, KeyboardMusic } from "@lucide/svelte";
  import Dropdown from "../Dropdown.svelte";
  import Slider from "../Slider.svelte";
  import Toggle from "../Toggle.svelte";
  import type { Port } from "../../lib/midi";
  import type { OutSettings } from "../../lib/midiout";

  let { ready, asking, ports, out, onout, onconnect, ontest, shellNote = "" }: {
    ready: boolean; asking: boolean;
    ports: Port[];
    out: OutSettings;
    onout: (s: OutSettings) => void;
    onconnect: () => void;
    /** A note and a drum sent, to hear that it arrives. */
    ontest: () => void;
    shellNote?: string;
  } = $props();

  const outputs = $derived(ports.filter((p) => p.kind === "output" && p.connected));
  const there = $derived(outputs.find((p) => p.name === out.port) ?? null);
  const set = (change: Partial<OutSettings>) => onout({ ...out, ...change });
  const signed = (v: number) => (v === 0 ? "None" : `${v > 0 ? "+" : ""}${v} ms`);
</script>

<h2 class="pane out">MIDI out</h2>
<p class="hint">Send what is played to another program over MIDI, so that it makes the sound: Komplete Kontrol, Kontakt or a music program. To reach a program on this computer, make a virtual MIDI port (loopMIDI, or the loopback of Windows MIDI Services), choose it here and as the input in the other program.</p>
{#if !ready}
  <button class="btn primary" type="button" disabled={asking} onclick={onconnect}><KeyboardMusic size={16} strokeWidth={1.5} />Connect to MIDI devices</button>
  {#if shellNote}<p class="error">{shellNote}</p>{/if}
{:else}
  <div class="rows" data-midi-out>
    <div class="row2"><label class="label" for="out-port">Send to</label>
      <Dropdown id="out-port" value={out.port ?? ""} onpick={(v) => set({ port: v || null })} options={[{ value: "", label: "Nothing: play on this device" },
        ...outputs.filter((p, k) => outputs.findIndex((o) => o.name === p.name) === k).map((p) => ({ value: p.name, label: `${p.name}${p.manufacturer ? `, ${p.manufacturer}` : ""}` })),
        ...(out.port && !there ? [{ value: out.port, label: `${out.port} (not plugged in)` }] : [])]} /></div>
    {#if !outputs.length}<p class="hint">No MIDI output is plugged in or made.</p>{/if}
    {#if out.port}
      <div class="row2 tog"><span class="label" id="out-live">What is played here</span>
        <div class="sl"><Toggle on={out.live} labelledby="out-live" onchange={(on) => set({ live: on })} /></div></div>
      <div class="row2 tog"><span class="label" id="out-score">Score playback</span>
        <div class="sl"><Toggle on={out.score} labelledby="out-score" onchange={(on) => set({ score: on })} /></div></div>
      <div class="row2 tog"><span class="label" id="out-here">Also sound on this device</span>
        <div class="sl"><Toggle on={out.alsoHere} labelledby="out-here" onchange={(on) => set({ alsoHere: on })} /></div></div>
      <div class="row2"><label class="label" for="out-channel">Channel for what is played here</label>
        <Dropdown id="out-channel" class="narrow" value={out.channel} onpick={(v) => set({ channel: v })}
          options={Array.from({ length: 16 }, (_, k) => ({ value: k + 1, label: `${k + 1}${k === 9 ? " (drums)" : ""}` }))} /></div>
      <p class="hint">Struck instruments and the drum kit go to channel 10 as the drums of General MIDI. In score playback each part has a channel of its own, from 1 upwards, past 10.</p>
      <div class="row2 tog"><span class="label" id="out-programs">Tell each channel its instrument</span>
        <div class="sl"><Toggle on={out.programs} labelledby="out-programs" onchange={(on) => set({ programs: on })} /></div></div>
      <p class="hint">A program change of General MIDI (marimba, vibraphone, timpani and so on). Turn it off where the other program chooses its own sounds.</p>
      <div class="row2"><span class="label" id="out-offset">Delay</span>
        <div class="sl"><Slider value={out.offset} min={-200} max={500} step={5} mark={0} markWord="None" labelledby="out-offset" format={signed} onchange={(v) => set({ offset: v })} /></div></div>
      <p class="hint">Score playback is sent when this device would sound it. Make it later where the click is heard before the other program, earlier where the other program is behind.</p>
      <div><button class="btn outline" type="button" disabled={!there} onclick={ontest}><Cable size={16} strokeWidth={1.5} />Send a test note</button></div>
    {/if}
  </div>
{/if}

<style>
  .pane { font-size: var(--text-control); font-weight: 600; color: var(--text-strong); margin: 0; }
  .pane.out { margin-top: var(--s4); padding-top: var(--s4); border-top: 1px solid var(--line-soft); }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-muted); max-width: 640px; }
  .label { font-size: var(--text-control); color: var(--text-muted); }
  .rows { display: flex; flex-direction: column; gap: var(--s3); max-width: 640px; }
  .row2 { display: grid; grid-template-columns: 11em minmax(0, 1fr); align-items: center; gap: var(--s3); }
  .row2 > :global(.dropdown) { max-width: 100%; }
  .row2 > :global(.narrow) { width: 8em; }
  .sl { display: flex; align-items: flex-start; gap: var(--s3); min-width: 0; }
  @media (max-width: 599px) { .row2 { grid-template-columns: minmax(0, 1fr); gap: var(--s1); } .row2.tog { grid-template-columns: minmax(0, 1fr) auto; } }
</style>
