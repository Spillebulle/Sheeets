<script lang="ts">
  // The Komplete Kontrol M32's buttons, encoder, lights and screen, reached
  // over USB without Native Instruments' software (`lib/hid`).  The keys,
  // strips and knobs come over MIDI and are not here.
  import Toggle from "../Toggle.svelte";
  import { connectM32, disconnectM32, m32, setM32Screen } from "../../lib/hid/live.svelte";

  const where = $derived(
    m32.way === "browser" ? "Chrome and Edge ask once which keyboard this page may use; after that it connects by itself."
    : m32.way === "desktop" ? "The app connects to it by itself whenever it is plugged in; Disconnect stops that until Connect."
    : "This browser or device cannot reach a keyboard's own buttons: use Chrome or Edge, or the desktop app.");
</script>

<div class="setting">
  <div class="grow">
    <div class="title" id="m32-title">Komplete Kontrol M32 buttons
      {#if m32.connected}<span class="badge good">Connected</span>{/if}</div>
    <div class="hint">Transport, preset, octave and the 4-D encoder, its lights and its screen, in Instruments and in Edit; what each button does is set in Instruments, under MIDI. {where}</div>
    {#if m32.problem}<div class="hint problem">{m32.problem}</div>{/if}
  </div>
  {#if m32.connected}
    <button class="btn outline" onclick={disconnectM32}>Disconnect</button>
  {:else}
    <button class="btn outline" disabled={m32.way === "none"} onclick={() => connectM32(true)}>Connect</button>
  {/if}
</div>
{#if m32.way !== "none"}
  <div class="setting">
    <div class="grow">
      <div class="title" id="m32-screen">Use the keyboard's screen</div>
      <div class="hint">Shows the instrument in Instruments, the bar in Edit, and what a button just did. On unless turned off; off, the keyboard shows its own MIDI screen.</div>
    </div>
    <Toggle on={m32.screen} labelledby="m32-screen" onchange={setM32Screen} />
  </div>
{/if}
{#if m32.connected}
  <div class="heard" aria-live="polite">
    {#each m32.heard as h, k (k)}<span>{h}</span>{:else}<span class="hint">Press a button on the keyboard.</span>{/each}
  </div>
{/if}

<style>
  .setting {
    display: flex; align-items: center; justify-content: space-between; gap: var(--s4);
    padding: var(--s3) 0; border-bottom: 1px solid var(--line-soft);
  }
  .grow { flex: 1; min-width: 0; }
  .title { color: var(--text-strong); font-size: var(--text-control); display: flex; gap: 6px; align-items: center; }
  .hint { font-size: var(--text-small); color: var(--text-dim); }
  .problem { color: var(--danger, var(--text-strong)); }
  .heard { display: flex; flex-wrap: wrap; gap: 6px; padding: var(--s2) 0; font-family: var(--font-figure); font-size: var(--text-small); color: var(--text-strong); }
  .heard span { padding: 2px 8px; border: 1px solid var(--line); border-radius: var(--r-ctl); }
</style>
