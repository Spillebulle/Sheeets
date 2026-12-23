<script lang="ts">
  // new or changed sounds in the packs downloaded ahead and not kept up to date by themselves (`soundpacks.svelte.ts`)
  let soundUpdate = $state("");
  $effect(() => {
    if (!/"(packs":\["|all":true)/.test(localStorage.getItem("sheeets.soundpacks") ?? "")) return;
    void import("../lib/soundpacks.svelte").then(async (m) => {
      if (m.packs.chosen.auto) return;
      await m.look();
      const u = m.updateOf(m.packs.list, m.packs.chosen, m.packs.kept);
      if (u.sounds) soundUpdate = `${u.sounds} new or updated ${u.sounds === 1 ? "sound" : "sounds"} to download.`;
    }).catch(() => {});
  });
  import Downloading from "../components/Downloading.svelte";
  // The Instruments tab: every recording the app has, played from the keys on
  // the screen, a computer's keys or a MIDI keyboard.  How it is played, the
  // keyboards' knobs, buttons and screen included, is `liveplay.svelte.ts`,
  // which Play's keys panel plays through too; the sound and the MIDI
  // connection live in modules (`instrument.ts`, `midi.ts`), so a note held
  // and a keyboard plugged in outlive this screen.
  import { Check, KeyboardMusic, Metronome as MetronomeIcon, PackagePlus, Search, Square } from "@lucide/svelte";
  import { onDestroy, onMount } from "svelte";
  import Keys from "../components/instruments/Keys.svelte";
  import Pads from "../components/instruments/Pads.svelte";
  import EditSound from "../components/instruments/EditSound.svelte";
  import MidiOut from "../components/instruments/MidiOut.svelte";
  import BringIn from "../components/instruments/BringIn.svelte";
  import Slider from "../components/Slider.svelte";
  import Toggle from "../components/Toggle.svelte";
  import Tabs from "../components/Tabs.svelte";
  import ResizeHandle from "../components/ResizeHandle.svelte";
  import { following } from "../lib/after.svelte";
  import { shell } from "../lib/client.svelte";
  import { KIT, KITS } from "../lib/catalogue";
  import { bindings, HID_ROLES, isDawPort, ROLES } from "../lib/controllers";
  import { live, touchless, type Curve } from "../lib/instrument";
  import { loadKept, saveKept, type Kept } from "../lib/variants";
  import { described, hexOf, midi, noteName, saying } from "../lib/midi";
  import { forgetM32, learnM32, m32, m32Controls, connectM32, resetM32 } from "../lib/hid/live.svelte";
  import { LivePlay } from "../lib/liveplay.svelte";
  import { hidThere, listen, type Report } from "../lib/hid";

  const play = new LivePlay({ where: "tab" });
  play.effects();
  // what the template reads of it, by the names it had here
  const set = play.set, down = play.down;
  const list = $derived(play.list), chosen = $derived(play.chosen), found = $derived(play.found), groups = $derived(play.groups);
  const keys = $derived(play.keys), range = $derived(play.range), pads = $derived(play.pads);
  const sending = $derived(play.sending), outPort = $derived(play.outPort), ports = $derived(play.ports), inputs = $derived(play.inputs);
  const awake = $derived(play.awake), loading = $derived(play.loading), loadingText = $derived(play.loadingText), lost = $derived(play.lost), unhad = $derived(play.unhad);
  const ticking = $derived(play.ticking), pedal = $derived(play.pedal), learning = $derived(play.learning), allFull = $derived(play.allFull);
  const handled = $derived(play.handled), menu = $derived(play.menu), menuMarked = $derived(play.menuMarked), kept = $derived(play.kept), out = $derived(play.out);
  const choose = (key: string) => { listOpen = false; return play.choose(key); };
  const press = (id: number, note: number, velocity: number, stamp?: number, drums = false, pad = false) => play.press(id, note, velocity, stamp, drums, pad);
  const release = (id: number) => play.release(id);
  const panic = () => play.panic(), metronome = (on?: boolean) => play.metronome(on), tap = () => play.tap(), connect = () => play.connect();
  const testOut = () => play.testOut(), forget = (device: string, input: string) => play.forget(device, input);
  const knobsOf = play.knobsOf, profileOf = play.profileOf;

  let tab = $state<"sound" | "edit" | "keyboard" | "monitor">("sound");
  /** The page shown: a frame behind its tab, which is marked at once. */
  const page = following(() => tab);
  // the variants are the account's: kept here, and sent to the server a moment after a change
  let syncedAs = JSON.stringify(loadKept()), pushing: ReturnType<typeof setTimeout> | undefined;
  $effect(() => {
    const k = $state.snapshot(play.kept) as Kept, now = JSON.stringify(k);
    saveKept(k);
    if (now === syncedAs) return;
    syncedAs = now;
    import("../lib/sampler/sync").then((s) => s.changedVariants());
    clearTimeout(pushing);
    pushing = setTimeout(pushKept, 1500);
  });
  function adopt(k: Kept) { saveKept(k); const tidied = loadKept(); syncedAs = JSON.stringify(tidied); play.kept = tidied; }
  async function pushKept() {
    try {
      const sent = await (await import("../lib/sampler/sync")).pushVariants($state.snapshot(play.kept) as Kept);
      if (JSON.stringify(sent) !== JSON.stringify($state.snapshot(play.kept))) adopt(sent);
    } catch { /* offline: sent with the next change or visit */ }
  }
  /** The account's libraries and variants, from the server and to it. */
  async function syncSounds() {
    try {
      const s = await import("../lib/sampler/sync");
      if (localStorage.getItem("sheeets.variants.dirty")) await pushKept();
      else { const theirs = await s.pullVariants<Kept>(); if (theirs) adopt(theirs); }
      if ((await s.reconcile()).changed) await play.loadBrought(true);
    } catch { /* no server here, or not reached: what is on this device plays */ }
  }
  let bringing = $state(false);
  let listOpen = $state(false);

  // the hub is a plain module: what the screen shows of it, again at each change
  const hub = $derived((void play.midiTick, { status: midi.status, sysex: midi.sysex, log: [...midi.log].reverse().slice(0, 60), count: midi.log.length, ids: new Map(midi.identities) }));

  // A controller's own USB interface, read only: what its buttons send where
  // they send nothing over MIDI (the M32 without Native Instruments' software).
  let hidNames = $state<string[]>([]);
  let hidLog = $state<{ device: string; r: Report }[]>([]);
  let hidError = $state("");
  async function readButtons() {
    hidError = "";
    try {
      hidNames = await listen(null, (device, r) => { hidLog = [{ device, r }, ...hidLog].slice(0, 80); });
      if (!hidNames.length) hidError = "No device was chosen.";
    } catch (e) { hidError = (e as Error).message || "The device could not be opened."; }
  }

  // the chosen row, or the one the menu is on, kept in sight in the list
  $effect(() => {
    const k = menu?.kind === "instruments" && menuMarked && !menuMarked.children ? menuMarked.id : chosen?.key;
    if (!k || !panel) return;
    panel.querySelector<HTMLElement>(`[data-instrument="${CSS.escape(k)}"]`)?.scrollIntoView({ block: "nearest" });
  });
  const hidBound = $derived(new Map(m32Controls().filter((c) => c.role).map((c) => [c.role!, c] as const)));

  // ---------------------------------------------------------------- the panel

  let side = $state(Number(localStorage.getItem("sheeets.side.instruments")) || 280);
  let panel: HTMLElement | undefined = $state();

  let stop = () => {};
  onMount(() => {
    stop = play.attach();
    play.start().then(syncSounds);
    // the press that opened this tab counts: the sound may start without another
    play.wake();
  });
  onDestroy(() => { stop(); learnM32(null); });

  const latency = $derived.by(() => { void play.midiTick; void play.awake; return live.latency(); });
  const ms = (v: number) => `${Math.round(v)} ms`;
</script>

<svelte:window onkeydown={(e) => play.keydown(e)} onkeyup={(e) => play.keyup(e)} onpointerdown={() => { if (!play.awake) play.wake(); }} />

<div class="instruments">
  <aside class="side" bind:this={panel} style:--side="{side}px" class:open={listOpen} aria-label="Instruments">
    <label class="search"><Search size={17} strokeWidth={1.5} />
      <input class="field" type="search" bind:value={play.text} placeholder="Find an instrument" aria-label="Find an instrument" autocomplete="off" spellcheck="false" /></label>
    <div class="list" role="listbox" aria-label="Instruments">
      {#each groups as g (g.family)}
        <div class="eyebrow">{g.family}</div>
        {#each g.list as i (i.key)}
          <button type="button" class="row" class:on={chosen?.key === i.key} class:marked={menu?.kind === "instruments" && menuMarked?.id === i.key} role="option" aria-selected={chosen?.key === i.key} data-instrument={i.key} onclick={() => choose(i.key)}>
            <span>{i.name}</span>{#if chosen?.key === i.key}<Check size={16} strokeWidth={2} />{/if}
          </button>
        {/each}
      {/each}
      {#if play.text.trim() && !found.length}<p class="muted">No instrument is called that.</p>{/if}
    </div>
    <div class="foot"><button class="btn outline" type="button" onclick={() => (bringing = true)} data-bring><PackagePlus size={16} strokeWidth={1.5} />Sample libraries</button></div>
    <div class="handle"><ResizeHandle edge="right" label="Instrument list" measure={() => panel?.getBoundingClientRect().width ?? side}
      limits={() => ({ min: 200, max: Math.min(480, innerWidth * 0.45) })}
      onset={(px) => { side = px ?? 280; localStorage.setItem("sheeets.side.instruments", String(side)); }} /></div>
  </aside>

  <section class="play">
    <header class="head">
      <div class="title">
        <h1>{chosen?.name ?? "Instruments"}</h1>
        <p class="lede">{#if !chosen}Loading the instruments…{:else if chosen.key === KIT}Pads for the drums of General MIDI; a MIDI keyboard plays them on the usual keys.{:else if KITS[chosen.key]}A whole kit on the pads, recorded together; a MIDI keyboard plays it on the usual keys of General MIDI, and what the kit has no drum for plays the General MIDI kit's.{:else if chosen.set}Brought in from {chosen.set}{chosen.recorded ? `: recorded from ${noteName(chosen.recorded[0])} to ${noteName(chosen.recorded[1])}, played from ${noteName(chosen.low)} to ${noteName(chosen.high)}` : chosen.pitched ? `, from ${noteName(chosen.low)} to ${noteName(chosen.high)}` : ""}.{:else if chosen.pitched}Recorded from {noteName(chosen.low + 3)} to {noteName(chosen.high - 3)}; the keys a little past that are the nearest recordings made higher or lower.{keys?.shift ? ` The keys are the notes as written: each sounds ${keys.shift === 24 ? "two octaves higher" : keys.shift === 12 ? "an octave higher" : keys.shift === -12 ? "an octave lower" : `${keys.shift} half tones away`}.` : ""}{keys?.playable ? ` Keys past what the instrument has (${noteName(keys.playable[0])} to ${noteName(keys.playable[1])}, as written) play nothing.` : ""}{chosen.held ? " A key held sounds on." : ""}{:else}Struck: every key plays it.{/if}</p>
      </div>
      <button class="btn outline change" type="button" onclick={() => (listOpen = !listOpen)}>{listOpen ? "Close the list" : "Change instrument"}</button>
    </header>

    {#if !awake}
      <p class="note">Press anywhere here to start the sound. A browser lets no sound start without a press.</p>
    {/if}

    <div class="bar">
      {#if chosen?.pitched}<div class="group" role="group" aria-label="Octave">
        <button class="btn outline" type="button" onclick={() => (set.octave = Math.max(-4, set.octave - 1))} disabled={set.octave <= -4}>Octave lower</button>
        <span class="figure octave" aria-live="polite">{set.octave > 0 ? `+${set.octave}` : set.octave}</span>
        <button class="btn outline" type="button" onclick={() => (set.octave = Math.min(4, set.octave + 1))} disabled={set.octave >= 4}>Octave higher</button>
      </div>{/if}
      <div class="group">
        <span class="label" id="sustain-label">Sustain</span>
        <Toggle on={pedal} labelledby="sustain-label" onchange={(on) => play.setPedal(on)} />
      </div>
      <div class="group" role="group" aria-label="Metronome">
        <span class="label" id="metro-label"><MetronomeIcon size={16} strokeWidth={1.5} />Metronome</span>
        <Toggle on={ticking} labelledby="metro-label" onchange={(on) => metronome(on)} />
        <input class="field bpm figure" type="number" min="30" max="300" step="1" value={set.bpm} aria-label="Metronome tempo, beats a minute"
          onchange={(e) => { const v = Math.round(Number((e.currentTarget as HTMLInputElement).value)); if (v >= 30 && v <= 300) set.bpm = v; else (e.currentTarget as HTMLInputElement).value = String(set.bpm); }} />
        <button class="btn outline" type="button" onclick={tap} title="Tap two or more times in time: the metronome takes that tempo">Tap</button>
      </div>
      <button class="btn danger" type="button" onclick={panic} title="Stop every sound at once."><Square size={16} strokeWidth={1.5} />All notes off</button>
    </div>

    {#if chosen?.pitched}
      <Keys low={range[0]} high={range[1]} reach={keys?.playable ?? null} {down} onpress={(id, n, v) => press(id, n, v)} onrelease={(id) => release(id)} />
    {:else if chosen}
      <Pads {pads} {down} onpress={(id, n, v) => press(id, n, v, undefined, false, true)} onrelease={(id) => release(id)} />
    {/if}
    {#if soundUpdate}<p class="muted small" data-sound-update>{soundUpdate} <a href="#/settings">Update in Settings</a></p>{/if}
    {#if loading && play.having}<Downloading got={play.having.got} total={play.having.total} />
    {:else if loading}<p class="muted small" aria-live="polite">Getting the recordings ready…{loadingText ? ` ${loadingText}.` : ""}</p>{/if}
    {#if !loading && unhad}<p class="muted small">The recording is not downloaded yet. {unhad} Connect to the server to download it; nothing sounds until then.</p>{/if}
    {#if !loading && lost}<p class="error">{lost === 1 ? "One recording" : `${lost} recordings`} of this instrument could not be read on this device.</p>{/if}
    {#if sending}<p class="hint">Sent to {outPort?.name}{out.alsoHere ? ", and sounding here too" : ""}. Change it under MIDI.</p>{/if}

    <Tabs id="instrument-tabs" label="Instrument settings" value={tab} onpick={(t) => (tab = t)}
      tabs={[{ id: "sound", name: "Sound" }, { id: "edit", name: "Edit" }, { id: "keyboard", name: "MIDI" }, { id: "monitor", name: "Monitor" }]} />
    <div class="panel" id="instrument-tabs-panel" role="tabpanel">
      {#if page.now === "sound"}
        <h2 class="pane">Sound</h2>
        <div class="rows">
          <div class="row2"><span class="label" id="touch-label">Touch</span>
            <div class="seg" role="radiogroup" aria-labelledby="touch-label">
              {#each [["soft", "Soft"], ["normal", "Normal"], ["hard", "Hard"], ["fixed", "Fixed"]] as [c, name] (c)}
                <button type="button" role="radio" aria-checked={set.curve === c} class:on={set.curve === c} onclick={() => (set.curve = c as Curve)}>{name}</button>
              {/each}
            </div>
          </div>
          <p class="hint">Soft makes a light touch louder, hard asks for a firmer one; fixed plays every key alike.</p>
          {#if chosen && touchless(chosen.key)}<p class="hint" data-touchless>{chosen.name} sounds the same however hard a key is pressed, as the real one does: Touch changes nothing here.</p>{/if}
          {#if allFull}<p class="note" data-all-full>The keyboard sends every key at full strength, so Touch changes nothing. On a Komplete Kontrol, Shift with Octave down turns its fixed strength off.</p>{/if}
          {#if set.curve === "fixed"}
            <div class="row2"><span class="label" id="fixed-label">Every key at</span>
              <div class="sl"><Slider value={set.fixed} min={1} max={127} labelledby="fixed-label" format={(v) => String(v)} onchange={(v) => (set.fixed = v)} /></div></div>
          {/if}
          <div class="row2"><span class="label" id="volume-label">Volume</span>
            <div class="sl"><Slider value={Math.round(set.volume * 100)} min={0} max={100} mark={80} labelledby="volume-label" format={(v) => `${v} %`}
              onmove={(v) => live.setVolume(v / 100)} onchange={(v) => { set.volume = v / 100; live.setVolume(set.volume); }} /></div></div>
          <div class="row2"><span class="label" id="bright-label">Brightness</span>
            <div class="sl"><Slider value={Math.round(set.bright * 100)} min={0} max={100} mark={100} labelledby="bright-label" format={(v) => `${v} %`}
              onmove={(v) => live.setBright(v / 100)} onchange={(v) => { set.bright = v / 100; live.setBright(set.bright); }} /></div></div>
          <div class="row2"><span class="label" id="room-label">Room</span>
            <div class="sl"><Slider value={Math.round(set.reverb * 100)} min={0} max={100} mark={16} labelledby="room-label" format={(v) => `${v} %`}
              onmove={(v) => live.setReverb(v / 100)} onchange={(v) => { set.reverb = v / 100; live.setReverb(set.reverb); }} /></div></div>
          {#if chosen?.set}
            <div class="row2"><span class="label" id="on-label">Played on</span>
              <div class="seg" role="radiogroup" aria-labelledby="on-label">
                {#each [["keys", "Keys"], ["pads", "Pads"]] as [k, word] (k)}
                  <button type="button" role="radio" aria-checked={(chosen.pitched ? "keys" : "pads") === k} class:on={(chosen.pitched ? "keys" : "pads") === k}
                    onclick={() => play.setPlayedOn(chosen!.key, k as "keys" | "pads")}>{word}</button>
                {/each}
              </div></div>
            <p class="hint">Keys for an instrument with a pitch; pads for a drum kit or sounds laid out a key each.</p>
          {/if}
          {#if chosen && !chosen.pitched && !chosen.set}
            <div class="row2"><span class="label" id="roll-label">Hold a pad to roll</span>
              <div class="sl"><Toggle on={set.roll} labelledby="roll-label" onchange={(on) => (set.roll = on)} /></div></div>
          {/if}
          <p class="hint">These are for everything played here. To change one instrument, for score playback too, use Edit.</p>
          <p class="hint">On a computer the letters A to L play the white keys from C and the row above them the black keys; Z and X change the octave, C and V play softer and harder.</p>
          {#each inputs.slice(0, 1) as p (p.id)}
            {@const knobs = knobsOf(p.id)}
            {#if knobs.length}<p class="hint" data-knobs>On {p.name}: {knobs.join(", ")}.{#if profileOf(p.id).id === "ni-kk-m32"} Preset up and down: the instrument. The 4-D encoder marks one in the list, its press chooses it. Octave − and +: the keys.{/if} Change them under MIDI.</p>{/if}
          {/each}
          <p class="hint" data-latency>{#if latency}Delay after a key: {ms(latency.base + latency.output + (handled ?? 0))} (the sound's buffer {ms(latency.base)}, the device {ms(latency.output)}{#if handled !== null}, taking in the key {ms(handled)}{/if}).{:else}The delay after a key is shown once the sound has started.{/if}</p>
        </div>
      {:else if page.now === "edit"}
        {#if chosen && chosen.key !== KIT && !KITS[chosen.key]}
          <EditSound instrument={chosen} {kept}
            onkept={(k) => { play.kept = k; play.hearing = null; }} onhear={(v) => (play.hearing = v)} />
        {:else}
          <h2 class="pane">Edit</h2>
          <p class="hint">A drum kit is many instruments: choose one of its drums in the list to change it.</p>
        {/if}
      {:else if page.now === "keyboard"}
        <h2 class="pane">MIDI keyboard</h2>
        {#if hub.status === "idle" || hub.status === "asking"}
          <p class="hint">Plug in a MIDI keyboard or controller and connect to it. The browser may ask whether this site may use MIDI devices.</p>
          <button class="btn primary" type="button" disabled={hub.status === "asking"} onclick={connect}><KeyboardMusic size={16} strokeWidth={1.5} />Connect a MIDI keyboard</button>
        {:else if hub.status !== "ready"}
          <p class="error">{saying(hub.status, shell)}</p>
          {#if hub.status === "refused" || hub.status === "error"}<button class="btn outline" type="button" onclick={() => { midi.status = "idle"; connect(); }}>Try again</button>{/if}
        {:else if !inputs.length}
          <p class="hint">No MIDI keyboard is plugged in. Plug one in: it is found as it comes.</p>
        {:else}
          {#each inputs as p (p.id)}
            {@const profile = profileOf(p.id)}
            {@const bound = bindings(profile, play.learntOf(p.name))}
            <div class="card device" data-device={p.name}>
              <div class="dhead"><KeyboardMusic size={18} strokeWidth={1.5} /><strong>{p.name}</strong><span class="badge">{profile.name}</span>
                {#if p.busy}<span class="badge caution">In use by another program</span>{/if}</div>
              {#if p.busy}<p class="hint">Another program has this keyboard open (on Windows one program at a time can). Close it, for example Komplete Kontrol or a music program, then plug the keyboard in again.</p>{/if}
              <p class="hint">{profile.notes}</p>
              <div class="controls">
                {#each ROLES as r (r.role)}
                  {@const b = bound.get(r.role)}
                  <div class="control">
                    <span class="what">{r.name}</span>
                    <span class="how">{learning === r.role ? "Move the control now" : b ? b.label : "Not set"}</span>
                    {#if b?.learnt}<button class="btn ghost" type="button" onclick={() => forget(p.name, b.input)}>Forget</button>{:else}<span></span>{/if}
                    <button class="btn outline" type="button" aria-pressed={learning === r.role} onclick={() => (play.learning = learning === r.role ? null : r.role)}>{learning === r.role ? "Stop" : "Learn"}</button>
                  </div>
                {/each}
              </div>
              <details class="tech"><summary>Technical details</summary>
                <p class="hint">{profile.source} Port: {p.name}{p.manufacturer ? `, by ${p.manufacturer}` : ""}.{#if hub.ids.get(p.id)} Identity: maker {hexOf(hub.ids.get(p.id)!.manufacturer)}, family {hub.ids.get(p.id)!.family}, model {hub.ids.get(p.id)!.model}.{/if}</p>
              </details>
            </div>
          {/each}
        {/if}
        {#if hub.status === "ready"}
          <MidiOut ready={true} asking={false} {ports} {out} onout={(s) => (play.out = s)} onconnect={connect} ontest={testOut} />
        {/if}
        <div class="card device" data-m32>
          <div class="dhead"><KeyboardMusic size={18} strokeWidth={1.5} /><strong>Komplete Kontrol M32 buttons</strong>
            {#if m32.connected}<span class="badge good">Connected</span>{/if}</div>
          {#if !m32.connected}
            <p class="hint">The M32's buttons, 4-D encoder, lights and screen reach the app over USB, with no Native Instruments software.{m32.way === "none" ? " Chrome, Edge and the desktop app can reach them; this browser cannot." : m32.way === "desktop" ? " The app connects to them by itself whenever the keyboard is plugged in." : " The browser asks once which keyboard to use; after that they connect by themselves."}</p>
            {#if m32.way !== "none"}<div><button class="btn primary" type="button" onclick={() => connectM32(true)} data-m32-connect>Connect the buttons and screen</button></div>{/if}
            {#if m32.problem}<p class="error">{m32.problem}</p>{/if}
          {:else}
            <p class="hint" data-m32-map>Here, out of the box: the knobs are the sound (above, under MIDI keyboard); Preset up and down, the next and previous instrument; Octave − and +, the keys; Browser, the instrument menu and Plug-in, the sound menu, on the keyboard's screen, walked with the 4-D encoder (turn or up and down through a level, right or press into one, left back; press on an instrument plays it); Play, Stop, Metro and Tempo, the metronome; Rec, Loop, Undo and Quantize work in Edit. A lit button does something, here or in Edit; a dark one does nothing.</p>
            <p class="hint">What each button does, here and in Edit. Press Learn, then the button; any button can be given any of these, the spare ones (Scale, Arp, Ideas, Browser, Plug-in, Track) too. A button that does nothing stays dark.</p>
            <div class="controls">
              {#each HID_ROLES as r (r.role)}
                {@const c = hidBound.get(r.role)}
                <div class="control" title={r.does}>
                  <span class="what">{r.name}</span>
                  <span class="how">{m32.learning === r.role ? (r.role === "navTurn" ? "Turn the encoder now" : "Press the button now") : c ? c.label : "Not set"}</span>
                  {#if c && c.in in m32.learnt}<button class="btn ghost" type="button" onclick={() => forgetM32(c.in)}>Forget</button>{:else}<span></span>{/if}
                  <button class="btn outline" type="button" aria-pressed={m32.learning === r.role} onclick={() => learnM32(m32.learning === r.role ? null : r.role)}>{m32.learning === r.role ? "Stop" : "Learn"}</button>
                </div>
              {/each}
            </div>
            {#if Object.keys(m32.learnt).length}<div><button class="btn ghost" type="button" onclick={resetM32}>Every button as it came</button></div>{/if}
          {/if}
        </div>
      {:else}
        <h2 class="pane">MIDI monitor</h2>
        <p class="hint">Everything the MIDI devices send, as it comes: to see what a key, knob or button sends.</p>
        {#if hub.status !== "ready"}
          <button class="btn primary" type="button" disabled={hub.status === "asking"} onclick={connect}><KeyboardMusic size={16} strokeWidth={1.5} />Connect a MIDI keyboard</button>
          {#if hub.status !== "idle" && hub.status !== "asking"}<p class="error">{saying(hub.status, shell)}</p>{/if}
        {:else}
          <div class="mon-acts">
            <button class="btn outline" type="button" disabled={!hub.sysex} title={hub.sysex ? "Ask every device to say what it is." : "System exclusive messages were not allowed, so a device cannot be asked what it is."} onclick={() => midi.askIdentity()}>Ask what each device is</button>
            <button class="btn ghost" type="button" onclick={() => midi.clear()}>Clear</button>
          </div>
          <table class="ports">
            <thead><tr><th>Port</th><th>Way</th><th>State</th><th>Profile</th></tr></thead>
            <tbody>
              {#each ports as p (p.kind + p.id)}
                <tr><td>{p.name}{p.manufacturer ? ` (${p.manufacturer})` : ""}</td><td>{p.kind === "input" ? "In" : "Out"}</td>
                  <td>{p.busy ? "In use elsewhere" : p.connected ? "Plugged in" : "Gone"}</td><td>{p.kind === "input" ? (isDawPort(p.name) ? "Second port (not used yet)" : profileOf(p.id).name) : ""}</td></tr>
              {:else}<tr><td colspan="4" class="muted">No ports.</td></tr>{/each}
            </tbody>
          </table>
          <div class="log figure" data-monitor aria-live="off">
            {#each hub.log as m, k (hub.count - k)}
              <div class="msg"><span class="raw">{hexOf(m.data.slice(0, 24))}{m.data.length > 24 ? " …" : ""}</span><span>{described(m)}</span><span class="dim">{midi.nameOf(m.port)}</span></div>
            {:else}<p class="muted">Nothing yet. Press a key or move a knob.</p>{/each}
          </div>
        {/if}
        {#if hidThere()}
          <h2 class="pane">The keyboard's own buttons</h2>
          <p class="hint">Some keyboards send their buttons, encoder and screen touches over USB and not as MIDI (Komplete Kontrol without Native Instruments' software). Choose the keyboard to see what they send. Nothing is sent to it.</p>
          <div class="mon-acts"><button class="btn outline" type="button" onclick={readButtons}>Read the keyboard's buttons</button>
            {#if hidLog.length}<button class="btn ghost" type="button" onclick={() => (hidLog = [])}>Clear</button>{/if}</div>
          {#if hidError}<p class="error">{hidError}</p>{/if}
          {#if hidNames.length}<p class="hint">Reading {hidNames.join(", ")}.</p>{/if}
          <div class="log figure" data-hid>
            {#each hidLog as h, k (hidLog.length - k)}
              <div class="msg"><span class="raw">Report {h.r.id}: {#each h.r.data as byte, at (at)}<span class:hot={h.r.changed.includes(at)}>{byte.toString(16).toUpperCase().padStart(2, "0")} </span>{/each}</span><span>{h.r.changed.length ? `Bytes ${h.r.changed.join(", ")} changed` : "First, or the same"}</span><span class="dim">{h.device}</span></div>
            {:else}<p class="muted">Nothing yet.</p>{/each}
          </div>
        {/if}
      {/if}
    </div>
  </section>
</div>

{#if bringing}<BringIn onclose={() => (bringing = false)} onchanged={() => play.loadBrought(true)} />{/if}

<style>
  /* The page fills the content area exactly and each side scrolls on its own,
     so the list's foot (Sample libraries) is always in sight: before, the list
     was 100vh - 140 px tall under the top bar and the button's lower edge fell
     below the window (the owner's desktop window, 2026-12-20). */
  .instruments { display: flex; gap: 0; height: calc(100% + 2 * var(--s5)); margin: calc(-1 * var(--s5)); }
  .side { position: relative; flex: none; width: var(--side); border-right: 1px solid var(--line); display: flex; flex-direction: column; min-height: 0; background: var(--chrome); }
  .handle { position: absolute; top: 0; bottom: 0; right: 0; }
  .search { display: flex; align-items: center; gap: var(--s2); padding: var(--s2) var(--s3); color: var(--text-dim); border-bottom: 1px solid var(--line-soft); }
  .list { flex: 1; overflow-y: auto; padding: var(--s2); min-height: 0; }
  .list .eyebrow { padding: var(--s3) var(--s2) var(--s1); }
  .foot { padding: var(--s2) var(--s3); border-top: 1px solid var(--line-soft); }
  .foot .btn { width: 100%; justify-content: center; }
  .row { width: 100%; display: flex; align-items: center; justify-content: space-between; gap: var(--s2); min-height: var(--h-button); padding: 0 var(--s2);
    border: 0; border-radius: var(--r-ctl); background: transparent; color: var(--text); font: var(--text-control) var(--font-ui); text-align: left; cursor: pointer; }
  :global(html.tablet) .row { min-height: var(--h-nav); }
  :global(:where(html:not(.tablet))) .row:hover { background: var(--control-hover); }
  .row.on { background: var(--control); color: var(--text-strong); font-weight: 600; }
  .row.marked { outline: 2px solid var(--accent); outline-offset: -2px; }
  .play > :global(*) { flex-shrink: 0; }
  .play { flex: 1; min-width: 0; min-height: 0; overflow-y: auto; padding: var(--s5); display: flex; flex-direction: column; gap: var(--s4); }
  .head { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--s3); }
  .change { display: none; }
  .note { margin: 0; padding: var(--s2) var(--s3); border-radius: var(--r-ctl); background: var(--caution-bg); color: var(--text); font-size: var(--text-control); }
  .bar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s3); }
  .group { display: flex; align-items: center; gap: var(--s2); }
  .octave { min-width: 2.5em; text-align: center; font-size: var(--text-control); }
  .bpm { width: 5.5em; }
  .label { display: inline-flex; align-items: center; gap: 6px; }
  .label { font-size: var(--text-control); color: var(--text-muted); }
  .small { font-size: var(--text-small); margin: 0; }
  .panel { display: flex; flex-direction: column; gap: var(--s3); }
  .pane { font-size: var(--text-control); font-weight: 600; color: var(--text-strong); margin: 0; }
  .rows { display: flex; flex-direction: column; gap: var(--s3); max-width: 640px; }
  .row2 { display: grid; grid-template-columns: 9em minmax(0, 1fr); align-items: center; gap: var(--s3); }
  .sl { display: flex; align-items: flex-start; gap: var(--s3); min-width: 0; }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-muted); }
  .device { padding: var(--s3); display: flex; flex-direction: column; gap: var(--s2); max-width: 760px; }
  .dhead { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s2); color: var(--text-strong); }
  .controls { display: flex; flex-direction: column; gap: var(--s1); }
  .control { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr) auto auto; align-items: center; gap: var(--s2); font-size: var(--text-control); }
  .control .how { color: var(--text-muted); }
  .tech summary { cursor: pointer; font-size: var(--text-small); color: var(--text-muted); }
  .mon-acts { display: flex; gap: var(--s2); flex-wrap: wrap; }
  .ports { border-collapse: collapse; font-size: var(--text-small); width: 100%; max-width: 760px; }
  .ports th, .ports td { text-align: left; padding: var(--s1) var(--s2); border-bottom: 1px solid var(--line-soft); }
  .ports th { color: var(--text-muted); font-weight: 600; }
  .log { max-height: 320px; overflow: auto; border: 1px solid var(--line); border-radius: var(--r-card); padding: var(--s2); background: var(--field); }
  .msg { display: grid; grid-template-columns: minmax(9em, 14em) minmax(0, 1fr) minmax(0, 12em); gap: var(--s3); padding: 2px 0; }
  .raw { color: var(--text-strong); overflow-wrap: anywhere; }
  .hot { color: var(--accent); font-weight: 600; }
  @media (max-width: 1023px) {
    .instruments { margin: calc(-1 * var(--s4)); flex-direction: column; height: auto; min-height: calc(100% + 2 * var(--s4)); }
    .side { display: none; width: auto; border-right: 0; border-bottom: 1px solid var(--line); }
    .side.open { display: flex; }
    .handle { display: none; }
    .list { max-height: 50vh; }
    .change { display: inline-flex; }
    .play { padding: var(--s4); overflow-y: visible; }
  }
  @media (max-width: 599px) {
    .head { flex-direction: column; }
    .row2 { grid-template-columns: minmax(0, 1fr); gap: var(--s1); }
    .control { grid-template-columns: minmax(0, 1fr) auto auto; }
    .control .how { grid-column: 1; grid-row: 2; font-size: var(--text-small); }
    .msg { grid-template-columns: minmax(0, 1fr); gap: 0; }
    .ports th:nth-child(2), .ports td:nth-child(2) { display: none; }
  }
</style>
