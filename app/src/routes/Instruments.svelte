<script lang="ts">
  // The Instruments tab: every recording the app has, played from the keys on
  // the screen, a computer's keys or a MIDI keyboard.  The sound and the MIDI
  // connection live in modules (`instrument.ts`, `midi.ts`), so a note held
  // and a keyboard plugged in outlive this screen.
  import { Check, KeyboardMusic, Metronome as MetronomeIcon, PackagePlus, Search, Square } from "@lucide/svelte";
  import { onDestroy, onMount } from "svelte";
  import { SvelteSet } from "svelte/reactivity";
  import Keys from "../components/instruments/Keys.svelte";
  import Pads from "../components/instruments/Pads.svelte";
  import EditSound from "../components/instruments/EditSound.svelte";
  import MidiOut from "../components/instruments/MidiOut.svelte";
  import BringIn from "../components/instruments/BringIn.svelte";
  import Slider from "../components/Slider.svelte";
  import Toggle from "../components/Toggle.svelte";
  import Tabs from "../components/Tabs.svelte";
  import ResizeHandle from "../components/ResizeHandle.svelte";
  import { shell } from "../lib/client.svelte";
  import { catalogue, drumOf, FAMILIES, fromKept, GM_DRUMS, GM_NAMES, KIT, type Instrument } from "../lib/catalogue";
  import { bindings, detect, HID_ROLES, isDawPort, knobSteps, labelOf, learn, loadLearnt, octaveOf, ROLES, roleOf, saveLearnt, stepOf, type Learnt, type Profile, type Role } from "../lib/controllers";
  import { curved, live, touchless, wheelName, wheelOf, type Curve } from "../lib/instrument";
  import { changeOf, loadKept, saveKept, type Kept, type Variant } from "../lib/variants";
  import { bendOf, control as cc, gmDrumOf, gmProgramOf, loadOut, noteOff, noteOn, program, saveOut, DRUM_CHANNEL, type OutSettings } from "../lib/midiout";
  import { keptInstruments } from "../lib/sampler/bring";
  import { IMPORTED } from "../lib/sampler/play";
  import { described, hexOf, midi, noteName, saying, type Message } from "../lib/midi";
  import { loadPlaying, median, savePlaying, stepped, tapped } from "../lib/playing";
  import { Metronome } from "../lib/recorder";
  import { sharedContext, overallVolume, setOverallVolume } from "../lib/audio";
  import { connectM32, forgetM32, learnM32, m32, m32Controls, m32Knob, m32KnobTwice, M32_MIDI, m32Show, m32State, onAction, resetM32 } from "../lib/hid/live.svelte";
  import type { HidAction } from "../lib/hid/driver";
  import type { Screen } from "../lib/hid/screen";
  import { typed, TYPING_DO } from "../lib/playkeys";
  import { keysOf, soundOf } from "../lib/written";
  import { back, count, enter, find, marked, move, type Item, type Place } from "../lib/hid/menu";
  import { plain } from "../lib/percussion";
  import { listed } from "../lib/samples";
  import { hidThere, listen, type Report } from "../lib/hid";

  const set = $state(loadPlaying());
  $effect(() => savePlaying($state.snapshot(set)));

  let all = $state<Instrument[]>([]);
  let text = $state("");
  let loading = $state(false);
  let awake = $state(false);
  let midiTick = $state(0);
  let tab = $state<"sound" | "edit" | "keyboard" | "monitor">("sound");
  let kept = $state<Kept>(loadKept());
  // the variants are the account's: kept here, and sent to the server a moment after a change
  let syncedAs = JSON.stringify(loadKept()), pushing: ReturnType<typeof setTimeout> | undefined;
  $effect(() => {
    const k = $state.snapshot(kept) as Kept, now = JSON.stringify(k);
    saveKept(k);
    if (now === syncedAs) return;
    syncedAs = now;
    import("../lib/sampler/sync").then((s) => s.changedVariants());
    clearTimeout(pushing);
    pushing = setTimeout(pushKept, 1500);
  });
  function adopt(k: Kept) { saveKept(k); const tidied = loadKept(); syncedAs = JSON.stringify(tidied); kept = tidied; }
  async function pushKept() {
    try {
      const sent = await (await import("../lib/sampler/sync")).pushVariants($state.snapshot(kept) as Kept);
      if (JSON.stringify(sent) !== JSON.stringify($state.snapshot(kept))) adopt(sent);
    } catch { /* offline: sent with the next change or visit */ }
  }
  /** The account's libraries and variants, from the server and to it. */
  async function syncSounds() {
    try {
      const s = await import("../lib/sampler/sync");
      if (localStorage.getItem("sheeets.variants.dirty")) await pushKept();
      else { const theirs = await s.pullVariants<Kept>(); if (theirs) adopt(theirs); }
      if ((await s.reconcile()).changed) await loadBrought(true);
    } catch { /* no server here, or not reached: what is on this device plays */ }
  }
  let out = $state<OutSettings>(loadOut());
  $effect(() => saveOut($state.snapshot(out)));
  let brought = $state.raw<Instrument[]>([]);
  let bringing = $state(false);
  let lost = $state(0);
  let listOpen = $state(false);
  let typingLevel = $state(90);
  const down = new SvelteSet<number>();
  // what each held id sounds as, for lighting keys and pads
  const held = new Map<number, number>();

  const KIT_ENTRY: Instrument = { key: KIT, name: "Drum kit (General MIDI)", family: "Drum kit", pitched: false, low: 0, high: 0, held: false, layers: 0 };
  const list = $derived(all.length ? [KIT_ENTRY, ...all, ...brought] : []);
  const chosen = $derived(list.find((i) => i.key === set.instrument) ?? list.find((i) => i.key === "piano") ?? null);
  const found = $derived.by(() => {
    const t = plain(text);
    return t ? list.filter((i) => plain(`${i.name} ${i.family}`).includes(t)) : list;
  });
  const groups = $derived.by(() => {
    const out: { family: string; list: Instrument[] }[] = [];
    for (const i of found) (out.find((g) => g.family === i.family) ?? out[out.push({ family: i.family, list: [] }) - 1]).list.push(i);
    const rank = (f: string) => { const k = FAMILIES.indexOf(f); return k < 0 ? FAMILIES.length : k; };
    return out.sort((a, b) => rank(a.family) - rank(b.family));
  });
  // a key is the note as written: a glockenspiel's octave 0 is its written one, two under what sounds (`written.ts`)
  const keys = $derived(chosen?.pitched ? keysOf(chosen) : null);
  const range = $derived(keys?.shown ?? [0, 0]);
  const gm = GM_DRUMS as Record<string, string>;
  const pads = $derived(!chosen || chosen.pitched ? [] : chosen.key === KIT
    ? Object.keys(gm).map(Number).map((note) => ({ note, name: GM_NAMES[note] ?? gm[String(note)] }))
    : chosen.pads ?? [{ note: 60, name: chosen.name }]);
  const imported = $derived(!!chosen?.key.startsWith(IMPORTED));
  // the variant played here for the chosen instrument, and one being changed (heard before it is kept)
  const variant = $derived(chosen ? kept.list.find((v) => v.id === kept.live[chosen.key]) ?? null : null);
  let hearing = $state.raw<Variant | null>(null);
  $effect(() => { const v = hearing && hearing.id === variant?.id ? hearing : variant; live.setChange(v ? changeOf(v, null) : null); });
  $effect(() => { if (chosen) live.setWheel(wheelOf(chosen.key, chosen.pitched)); });

  // ---------------------------------------------------------------- sound

  async function wake() {
    live.wake();
    awake = live.awake;
    if (!awake) setTimeout(() => (awake = live.awake), 200);
  }
  async function choose(key: string) {
    set.instrument = key;
    listOpen = false;
    await ready();
  }
  let loadingText = $state("");
  async function ready() {
    if (!chosen) return;
    loading = true;
    loadingText = "";
    try {
      lost = await live.load(chosen.key === KIT ? [...new Set(Object.values(gm))] : [chosen.key], (done, of) => (loadingText = `${done} of ${of} recordings ready`));
    } finally { loading = false; }
    awake = live.awake;
    if (out.port && out.live && out.programs && chosen.pitched) sendOut(program(out.channel, gmProgramOf(chosen.key)));
  }
  // whether a brought-in instrument is played on keys or pads, where the person said (its guess is not always right)
  let playedOn = $state<Record<string, "keys" | "pads">>((() => { try { return JSON.parse(localStorage.getItem("sheeets.brought.on") ?? "{}"); } catch { return {}; } })());
  async function loadBrought(again = false) {
    const map = await keptInstruments(again);
    brought = [...map.entries()].map(([key, { set, inst }]) => fromKept(key, set.name, playedOn[key] ? { ...inst, pitched: playedOn[key] === "keys" } : inst));
    try { localStorage.setItem("sheeets.brought", String(brought.length)); } catch { /* this visit only */ }
  }

  // ---------------------------------------------------------------- MIDI out

  const sentOut = new Map<number, [number, number]>();
  const rolling = new Map<number, ReturnType<typeof setTimeout>>();
  const outPort = $derived((void midiTick, midi.outputNamed(out.port)));
  const sending = $derived(!!outPort && out.live);
  function sendOut(data: number[]) { if (outPort) midi.send(outPort.id, data); }
  function testOut() {
    sendOut(noteOn(out.channel, 60, 100));
    setTimeout(() => sendOut(noteOff(out.channel, 60)), 400);
    setTimeout(() => { sendOut(noteOn(DRUM_CHANNEL, 38, 100)); setTimeout(() => sendOut(noteOff(DRUM_CHANNEL, 38)), 100); }, 600);
  }

  /** A note to sound, whatever it came from: the instrument decides what. */
  function press(id: number, note: number, velocity: number, stamp?: number, drums = false, pad = false) {
    if (!chosen) return;
    if (!live.awake) { live.wake(); awake = live.awake; }
    const level = curved(velocity, set.curve, set.fixed), here = !sending || out.alsoHere;
    if (drums || !chosen.pitched) {
      const what = drums || !imported ? drumOf(drums ? KIT : chosen.key, note, gm) : chosen.key;
      if (!what) return;
      if (sending) { const n = drums || chosen.key === KIT || imported ? note : gmDrumOf(what); sendOut(noteOn(DRUM_CHANNEL, n, level)); sentOut.set(id, [DRUM_CHANNEL, n]); }
      if (here) {
        // a brought-in kit is played by its keys; the app's own drums by name
        live.press(id, what, imported && !drums ? note : null, level, stamp);
        if (pad && set.roll && !imported) rolling.set(id, setTimeout(() => { rolling.delete(id); live.roll(id, what, level); }, 280));
      }
    } else {
      // the written note sounds where the instrument sounds; one it does not reach plays nothing
      const sounds = keys ? soundOf(keys, note) : note;
      if (sounds === null) return;
      if (sending) { sendOut(noteOn(out.channel, sounds, level)); sentOut.set(id, [out.channel, sounds]); }
      if (here) live.press(id, chosen.key, sounds, level, stamp);
    }
    held.set(id, note);
    down.add(note);
  }
  function release(id: number, stamp?: number) {
    clearTimeout(rolling.get(id));
    rolling.delete(id);
    const was = sentOut.get(id);
    if (was) { sendOut(noteOff(was[0], was[1])); sentOut.delete(id); }
    live.release(id, stamp);
    const note = held.get(id);
    held.delete(id);
    if (note !== undefined && ![...held.values()].includes(note)) down.delete(note);
  }
  function panic() {
    for (const [ch] of new Set([...sentOut.values()].map(([c]) => [c]))) sendOut(cc(ch, 123, 0));
    if (outPort) for (const ch of [out.channel, DRUM_CHANNEL]) { sendOut(cc(ch, 64, 0)); sendOut(cc(ch, 123, 0)); }
    sentOut.clear();
    live.panic();
    held.clear();
    down.clear();
    pedal = false;
  }

  // ---------------------------------------------------------------- MIDI

  let pedal = $state(false);
  let learning = $state<Role | null>(null);
  let learnt = $state<Record<string, Learnt>>({});
  let handled = $state<number | null>(null);
  const lastAbs = new Map<string, number>();
  let knobKept = 0;
  const ports = $derived((void midiTick, midi.ports));
  // the hub is a plain module: what the screen shows of it, again at each change
  const hub = $derived((void midiTick, { status: midi.status, sysex: midi.sysex, log: [...midi.log].reverse().slice(0, 60), count: midi.log.length, ids: new Map(midi.identities) }));
  const inputs = $derived(ports.filter((p) => p.kind === "input" && p.connected && !isDawPort(p.name)));
  const profileOf = (port: string): Profile => detect(midi.nameOf(port), midi.identities.get(port) ?? null);
  const deviceOf = (port: string): string => midi.nameOf(port);
  const learntOf = (device: string): Learnt => learnt[device] ?? loadLearnt(device);
  /** What each knob and strip of a keyboard does here, in words: "Knob 1: Volume". */
  const ROLE_NAME = new Map(ROLES.map((r) => [r.role, r.name.replace(/ \(.*\)$/, "")] as const));
  /** What the keyboard's screen calls a knob's role: a word, so the value fits beside it (the owner: "make them more concise"). */
  const SHORT: Partial<Record<string, string>> = { velocity: "Touch", bpm: "Tempo", click: "Click", length: "Length", instrument: "Sound", brightness: "Bright" };
  const knobsOf = (port: string): string[] => {
    const profile = profileOf(port), bound = bindings(profile, learntOf(midi.nameOf(port))), out: string[] = [];
    for (const c of profile.controls) {
      const role = [...bound.entries()].find(([, b]) => b.input === c.in)?.[0];
      if (c.in && c.id.startsWith("knob")) out.push(`${c.label}: ${role ? ROLE_NAME.get(role) ?? role : "nothing yet"}`);
    }
    return out;
  };

  async function connect() {
    set.midi = true;
    await midi.start();
    if (midi.sysex) midi.askIdentity();
  }

  function heard(m: Message) {
    if (m.kind === "on") press(m.a, m.a + (m.channel === 10 ? 0 : 12 * set.octave + (keys?.home ?? 0)), m.b, m.time, m.channel === 10 && chosen?.key !== KIT && !!chosen?.pitched);
    else if (m.kind === "off") release(m.a, m.time);
    else if (m.kind === "cc" || m.kind === "bend" || m.kind === "pressure") control(m);
    if (m.kind === "on") {
      handled = median(live.handling);
      // a keyboard sending every key at 127 makes Touch do nothing: say so
      fullRun = m.b === 127 ? fullRun + 1 : 0;
      const was = allFull;
      allFull = fullRun >= 8;
      if (allFull && !was) say("Keys all at full");
    }
  }
  // The owner's M32 sent every key at 127 (its fixed velocity, Shift + Octave
  // down, was on: 88 of 88 note-ons in two captures), and "key sensitivity
  // doesn't work" was that, not the curve.
  let fullRun = 0;
  let allFull = $state(false);

  function control(m: Message, device = deviceOf(m.port), profile = profileOf(m.port)) {
    // the M32's knobs come over USB while its screen is drawn: not twice if MIDI sends them too
    if (m.port && m32KnobTwice(profile, m)) return;
    if (learning && (m.kind === "cc" || m.kind === "bend")) {
      learnt[device] = learn(learntOf(device), m, learning, profile);
      saveLearnt(device, learnt[device]);
      learning = null;
      return;
    }
    const role = roleOf(m, profile, learntOf(device));
    if (!role) return;
    const level = m.b / 127, key = `${device} ${m.a}`, last = lastAbs.get(key) ?? null;
    lastAbs.set(key, m.b);
    const pct = `${Math.round(level * 100)} %`;
    switch (role) {
      case "pitchBend": live.bend(m.bend ?? 0); if (sending) sendOut(bendOf(out.channel, m.bend ?? 0)); if (m.bend) say(`Pitch bend ${m.bend > 0 ? "+" : ""}${(m.bend * live.bendRange).toFixed(1)}`); break;
      case "sustain": { const was = pedal; pedal = m.b >= 64; live.sustain(pedal); if (sending) sendOut(cc(out.channel, 64, pedal ? 127 : 0)); if (was !== pedal) say(pedal ? "Sustain on" : "Sustain off"); break; }
      case "modulation": live.modulate(level); if (sending) sendOut(cc(out.channel, 1, m.b)); { const w = wheelName(chosen ? wheelOf(chosen.key, chosen.pitched) : "none"); say(w ? `${w} ${pct}` : "Modulation: none here"); } break;
      case "volume": set.volume = level; live.setVolume(level); say(`Volume ${pct}`); break;
      case "brightness": set.bright = level; live.setBright(level); say(`Bright ${pct}`); break;
      case "reverb": set.reverb = level; live.setReverb(level); say(`Room ${pct}`); break;
      case "velocity": set.curve = (["soft", "normal", "hard"] as Curve[])[Math.min(2, Math.floor(level * 3))]; say(chosen && touchless(chosen.key) ? `Touch ${set.curve} (none here)` : `Touch ${set.curve}`); break;
      case "octave": set.octave = octaveOf(m.b); say(`Octave ${set.octave > 0 ? "+" : ""}${set.octave}`); break;
      case "bpm": if (last !== null) { set.bpm = Math.max(30, Math.min(300, set.bpm + m.b - last)); say(`Tempo ${set.bpm}`); } break;
      case "click": set.click = level; if (metro) metro.level = level; say(`Click ${pct}`); break;
      case "instrument": {
        // an absolute knob steps once every few values; a relative one each detent
        const enc = profile.controls.find((c) => c.role === "instrument")?.encoding ?? "abs7", step = stepOf(m.b, enc, last);
        if (enc !== "abs7") { if (step) browse(Math.sign(step)); break; }
        const r = knobSteps(knobKept, step);
        knobKept = r.kept;
        if (r.steps) browse(r.steps);
        break;
      }
      case "octaveUp": if (m.b >= 64) octaveBy(1); break;
      case "octaveDown": if (m.b >= 64) octaveBy(-1); break;
      case "instrumentNext": if (m.b >= 64) browse(1); break;
      case "instrumentPrevious": if (m.b >= 64) browse(-1); break;
      case "panic": if (m.b >= 64) { panic(); say("All notes off"); } break;
    }
  }

  function forget(device: string, input: string) {
    const out = { ...learntOf(device) };
    out[input] = null;                           // nothing does it now, the profile's own included
    learnt[device] = out;
    saveLearnt(device, out);
  }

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

  // ---------------------------------------------------------- the metronome

  let metro: Metronome | null = null;
  let ticking = $state(false);
  function metronome(on = !ticking) {
    if (on) {
      if (!live.awake) { live.wake(); awake = live.awake; }
      metro ??= new Metronome(sharedContext(), set.bpm);
      metro.bpm = set.bpm;
      metro.level = set.click;
      metro.start();
    } else metro?.stop();
    ticking = on;
  }
  $effect(() => { const bpm = set.bpm; if (metro) metro.bpm = bpm; });
  let taps: number[] = [];
  /** Tapped two or more times, the tempo. */
  function tap() {
    const now = performance.now();
    taps = [...taps.filter((t) => now - t < 8000), now].slice(-8);
    const bpm = tapped(taps);
    if (bpm) set.bpm = bpm;
  }

  // ------------------------------------------- the keyboard's own buttons (M32)

  // Its buttons, encoder, lights and screen over USB (`lib/hid`), connected in
  // Settings.  What each button does is learnt in the MIDI tab.
  let said = $state("");
  let saidTimer: ReturnType<typeof setTimeout> | undefined;
  function say(text: string) { said = text; clearTimeout(saidTimer); saidTimer = setTimeout(() => (said = ""), 2500); }
  let browsing: ReturnType<typeof setTimeout> | undefined;
  /** The list as it is shown (families in their order), which is the order a
   *  knob or a button goes through it: the catalogue's own order is not, and
   *  the owner saw the choice jump about the list. */
  const shownKeys = $derived(groups.flatMap((g) => g.list.map((i) => i.key)));
  /** Through the list `by` steps, round the ends: the recordings are fetched once the turning stops. */
  function browse(by: number) {
    const keys = shownKeys.length ? shownKeys : list.map((i) => i.key);
    if (!keys.length) return;
    set.instrument = stepped(keys, set.instrument, by);
    clearTimeout(browsing);
    browsing = setTimeout(ready, 250);
  }
  // Menus on the keyboard's screen, walked with the 4-D encoder (the owner's
  // design, 2026-12-20): Browser opens the instruments (families, then the
  // instruments of one), Plug-in the sound settings. Turn, up or down move
  // through a level; right or a press go in (a press on an instrument chooses
  // it, on a setting changes it with the turn); left goes back, and out at the
  // top; the same button again, or 20 s untouched, closes it. Outside a menu the
  // encoder's turn is the volume and its press opens the instruments' menu.
  type Open = { kind: "instruments" | "sound"; at: Place; editing: string | null };
  let menu = $state<Open | null>(null);
  let menuTimer: ReturnType<typeof setTimeout> | undefined;
  const CURVES: Curve[] = ["soft", "normal", "hard", "fixed"];
  const pctOf = (v: number) => `${Math.round(v * 100)} %`;
  const SOUND: { id: string; name: string; value: () => string; by: (k: number) => void }[] = [
    { id: "volume", name: "Volume", value: () => pctOf(set.volume), by: (k) => { set.volume = clamp01(set.volume + k * 0.05); live.setVolume(set.volume); } },
    { id: "bright", name: "Brightness", value: () => pctOf(set.bright), by: (k) => { set.bright = clamp01(set.bright + k * 0.05); live.setBright(set.bright); } },
    { id: "room", name: "Room", value: () => pctOf(set.reverb), by: (k) => { set.reverb = clamp01(set.reverb + k * 0.05); live.setReverb(set.reverb); } },
    { id: "touch", name: "Touch", value: () => set.curve, by: (k) => { set.curve = CURVES[(CURVES.indexOf(set.curve) + k + 4 * CURVES.length) % CURVES.length]; } },
    { id: "metronome", name: "Metronome", value: () => (ticking ? "on" : "off"), by: () => metronome() },
    { id: "tempo", name: "Tempo", value: () => `${set.bpm}`, by: (k) => { set.bpm = Math.max(30, Math.min(300, set.bpm + k)); } },
    { id: "click", name: "Metronome volume", value: () => pctOf(set.click), by: (k) => { set.click = clamp01(set.click + k * 0.05); if (metro) metro.level = set.click; } },
  ];
  const clamp01 = (v: number) => Math.round(Math.max(0, Math.min(1, v)) * 100) / 100;
  const instrumentTree = $derived<Item[]>(groups.map((g) => ({ id: `family:${g.family}`, name: g.family, children: g.list.map((i) => ({ id: i.key, name: i.name })) })));
  const soundTree: Item[] = SOUND.map((x) => ({ id: x.id, name: x.name }));
  const treeOf = (m: Open) => (m.kind === "instruments" ? instrumentTree : soundTree);
  const menuMarked = $derived(menu ? marked(treeOf(menu), menu.at) : null);
  function touchMenu() { clearTimeout(menuTimer); menuTimer = setTimeout(() => (menu = null), 20000); }
  function openMenu(kind: Open["kind"]) {
    if (menu?.kind === kind) { menu = null; return; }
    const at = kind === "instruments" ? find(instrumentTree, set.instrument) ?? [0] : [0];
    menu = { kind, at, editing: null };
    touchMenu();
  }
  function walk(a: HidAction): boolean {
    if (!menu) return false;
    const tree = treeOf(menu);
    touchMenu();
    const go = a.role === "navTurn" ? Math.sign(a.steps ?? 0) : a.role === "navDown" ? 1 : a.role === "navUp" ? -1 : 0;
    if (menu.editing) {
      const x = SOUND.find((s) => s.id === menu!.editing);
      if (go && x) { x.by(go); return true; }
      if (a.role === "navLeft" || a.role === "navPush" || a.role === "navRight") { menu = { ...menu, editing: null }; return true; }
      return false;
    }
    if (go) { menu = { ...menu, at: move(tree, menu.at, go) }; return true; }
    if (a.role === "navLeft") { const up = back(menu.at); menu = up ? { ...menu, at: up } : null; return true; }
    if (a.role === "navRight" || a.role === "navPush") {
      const r = enter(tree, menu.at);
      if (!r.chosen) { menu = { ...menu, at: r.at }; return true; }
      if (menu.kind === "instruments") { if (a.role === "navPush") { void choose(r.chosen.id); say("Chosen"); } }
      else menu = { ...menu, editing: r.chosen.id };
      return true;
    }
    return false;
  }
  const familyIcon = (family: string): Screen["icon"] => { const one = list.find((i) => i.family === family); return one ? iconOf(one) : "sound"; };
  // the chosen row, or the one the menu is on, kept in sight in the list
  $effect(() => {
    const k = menu?.kind === "instruments" && menuMarked && !menuMarked.children ? menuMarked.id : chosen?.key;
    if (!k || !panel) return;
    panel.querySelector<HTMLElement>(`[data-instrument="${CSS.escape(k)}"]`)?.scrollIntoView({ block: "nearest" });
  });
  // The M32's knobs over USB (while the app draws its screen the keyboard sends
  // them there and not as MIDI controllers: the owner, "What do the other knobs
  // do now? Seems like nothing"): each is the MIDI knob it is in MIDI mode, at
  // a level of 0-127 kept here and moved a step per detent, so its role, what
  // was learnt and what it says are the same either way. A level setting
  // starts from where it stands now; touching a knob says what it does.
  const knobLevel = new Map<number, number>();
  const CURVE_LEVEL: Partial<Record<Curve, number>> = { soft: 21, normal: 64, hard: 106 };
  function levelNow(role: Role | null): number | null {
    switch (role) {
      case "volume": return set.volume * 127;
      case "brightness": return set.bright * 127;
      case "reverb": return set.reverb * 127;
      case "click": return set.click * 127;
      default: return null;
    }
  }
  function firstLevel(role: Role | null): number {
    if (role === "velocity") return CURVE_LEVEL[set.curve] ?? 64;
    if (role === "octave") return ((set.octave + 3) / 6) * 127;
    return 64;
  }
  function valueOf(role: Role | null): string {
    switch (role) {
      case "volume": return pctOf(set.volume);
      case "brightness": return pctOf(set.bright);
      case "reverb": return pctOf(set.reverb);
      case "click": return pctOf(set.click);
      case "velocity": return set.curve;
      case "bpm": return `${set.bpm}`;
      case "octave": return `${set.octave > 0 ? "+" : ""}${set.octave}`;
      default: return "";
    }
  }
  const m32Port = (): string => inputs.find((p) => profileOf(p.id).id === "ni-kk-m32")?.id ?? "";
  function fromKnob(a: HidAction) {
    const n = a.knob!, port = m32Port(), device = port ? deviceOf(port) : M32_MIDI;
    const k = m32Knob(n, 0, device, port);
    if (!a.touch && !k.role && !learning) { say(`Knob ${n}: unset`); return; }
    if (a.touch) {
      if (!a.down || learning) return;
      const name = k.role ? SHORT[k.role] ?? ROLE_NAME.get(k.role) ?? k.role : null;
      say(name ? `${name} ${valueOf(k.role)}`.trim() : `Knob ${n}: unset`);
      return;
    }
    const was = levelNow(k.role) ?? knobLevel.get(n) ?? firstLevel(k.role);
    const free = k.role === "bpm" || k.role === "instrument";      // these follow the change, not the level
    const now = free ? was + (a.steps ?? 0) : Math.max(0, Math.min(127, Math.round(was) + (a.steps ?? 0)));
    knobLevel.set(n, now);
    lastAbs.set(`${device} ${k.m.a}`, was);
    // no port: control() drops an M32 knob from its MIDI port once knobs come over USB, and this one is that USB turn
    const m = m32Knob(n, now, device, "").m;
    control(m, device, k.profile);
  }
  const octaveBy = (by: number) => { set.octave = Math.max(-4, Math.min(4, set.octave + by)); say(`Octave ${set.octave > 0 ? "+" : ""}${set.octave}`); };
  function hid(a: HidAction) {
    if (a.knob) { fromKnob(a); return; }
    if (!a.down || !a.role) return;
    if (walk(a)) return;
    switch (a.role) {
      case "menu": openMenu("instruments"); break;
      case "soundMenu": openMenu("sound"); break;
      // outside a menu the turn is the volume (the owner: "When I turn the knob without browser enabled it should change volume")
      // the encoder turn is the volume of everything (instruments, metronome, playback); knob 1 the instrument's
      // (the owner: "the 4D one would change metronome, instruments, everything")
      case "navTurn": setOverallVolume(overallVolume() + (a.steps ?? 0) * 0.05); say(`Master ${pctOf(overallVolume())}`); break;
      case "navPush": openMenu("instruments"); break;
      case "instrumentNext": browse(1); break;
      case "instrumentPrevious": browse(-1); break;
      // the M32's own Octave buttons move its keys on the keyboard itself: the app adds nothing
      case "octaveUp": if (a.input !== "hid octaveUp") octaveBy(1); break;
      case "octaveDown": if (a.input !== "hid octaveDown") octaveBy(-1); break;
      case "metronome": metronome(); say(ticking ? `Metronome ${set.bpm}` : "Metronome off"); break;
      case "play": metronome(true); say(`Metronome ${set.bpm}`); break;
      case "stop": metronome(false); say("Metronome off"); break;
      case "tempo": tap(); say(`Tempo ${set.bpm}`); break;
      case "panic": panic(); say("All notes off"); break;
      case "record": say("Record is in Edit"); break;
    }
  }
  const iconOf = (i: Instrument): Screen["icon"] => i.set ? "sound"
    : ["Drum kit", "Drums", "Skins played by hand", "Wood and stone", "Shaken and scraped", "Body"].includes(i.family) ? "drums"
    : i.family === "Mallets and keyboards" ? (/piano|organ|harpsichord|accordion|celesta/.test(i.key) ? "piano" : "bell")
    : ["Cymbals and gongs", "Metal"].includes(i.family) ? "bell" : i.family === "Strings" ? "guitar" : "sound";
  // the screen: a menu where one is open; else the instrument, and what was
  // just changed (else the octave and the metronome)
  $effect(() => {
    if (menu && menuMarked) {
      const tree = treeOf(menu);
      if (menu.kind === "sound") {
        const x = SOUND.find((s) => s.id === menuMarked.id)!;
        m32Show({ title: x.name, icon: "sound", line: menu.editing ? `< ${x.value()} >  turn` : `${x.value()}   ${count(tree, menu.at)}` });
      } else if (menuMarked.children) m32Show({ title: menuMarked.name, icon: familyIcon(menuMarked.name), line: `Families ${count(tree, menu.at)}` });
      else {
        const one = list.find((i) => i.key === menuMarked.id);
        m32Show({ title: menuMarked.name, icon: one ? iconOf(one) : "sound", line: said || (menuMarked.id === set.instrument ? `Playing ${count(tree, menu.at)}` : `Press: play ${count(tree, menu.at)}`) });
      }
      return;
    }
    if (!chosen) return;
    const keys = m32.octave ? ` keys ${m32.octave > 0 ? "+" : ""}${m32.octave}` : "", oct = set.octave ? ` oct ${set.octave > 0 ? "+" : ""}${set.octave}` : "";
    m32Show({ title: chosen.name, icon: iconOf(chosen), line: said || `${(oct + keys).trim() || chosen.family}${ticking ? ` ${set.bpm} bpm` : ""}` });
  });
  $effect(() => m32State({ menus: true, menu: menu?.kind ?? null }));
  $effect(() => m32State({ metronome: ticking, playing: ticking }));
  const hidBound = $derived(new Map(m32Controls().filter((c) => c.role).map((c) => [c.role!, c] as const)));

  // ----------------------------------------------------- a computer's keys

  const typing = new Map<string, number>();
  function keydown(e: KeyboardEvent) {
    const t = e.target as HTMLElement | null;
    if (e.repeat || e.ctrlKey || e.metaKey || e.altKey || t?.closest("input, textarea, select, [contenteditable]")) return;
    const act = TYPING_DO[e.code];
    if (act) {
      e.preventDefault();
      if (act === "down") set.octave = Math.max(-4, set.octave - 1);
      else if (act === "up") set.octave = Math.min(4, set.octave + 1);
      else typingLevel = Math.max(10, Math.min(127, typingLevel + (act === "softer" ? -20 : 20)));
      return;
    }
    const typedNote = typed(e.code, set.octave);
    if (typedNote === null || !chosen) return;
    const note = typedNote + (chosen.pitched ? keys?.home ?? 0 : 0);
    e.preventDefault();
    const id = 1000 + note;
    typing.set(e.code, id);
    press(id, chosen.pitched ? note : padNote(note), typingLevel);
  }
  function keyup(e: KeyboardEvent) {
    const id = typing.get(e.code);
    if (id === undefined) return;
    typing.delete(e.code);
    release(id);
  }
  /** On pads, the home row plays them in order. */
  function padNote(note: number): number {
    const k = ((note - 60 - 12 * set.octave) % pads.length + pads.length) % pads.length;
    return pads[k]?.note ?? 60;
  }

  // ---------------------------------------------------------------- the panel

  let side = $state(Number(localStorage.getItem("sheeets.side.instruments")) || 280);
  let panel: HTMLElement | undefined = $state();

  let stop = () => {};
  onMount(() => {
    Promise.all([listed(), loadBrought()]).then(([r]) => { all = catalogue(r); ready(); syncSounds(); });
    const a = midi.watch(() => (midiTick += 1)), b = midi.hear(heard), c = onAction(hid);
    stop = () => { a(); b(); c(); };
    if (set.midi) connect();
    // the press that opened this tab counts: the sound may start without another
    wake();
  });
  onDestroy(() => { stop(); clearTimeout(menuTimer); for (const id of [...held.keys()]) release(id); metro?.stop(); m32State({ metronome: false, playing: false, menus: false, menu: null }); learnM32(null); clearTimeout(browsing); clearTimeout(saidTimer); });

  const latency = $derived.by(() => { void midiTick; void awake; return live.latency(); });
  const ms = (v: number) => `${Math.round(v)} ms`;
</script>

<svelte:window onkeydown={keydown} onkeyup={keyup} onpointerdown={() => { if (!awake) wake(); }} />

<div class="instruments">
  <aside class="side" bind:this={panel} style:--side="{side}px" class:open={listOpen} aria-label="Instruments">
    <label class="search"><Search size={17} strokeWidth={1.5} />
      <input class="field" type="search" bind:value={text} placeholder="Find an instrument" aria-label="Find an instrument" autocomplete="off" spellcheck="false" /></label>
    <div class="list" role="listbox" aria-label="Instruments">
      {#each groups as g (g.family)}
        <div class="eyebrow">{g.family}</div>
        {#each g.list as i (i.key)}
          <button type="button" class="row" class:on={chosen?.key === i.key} class:marked={menu?.kind === "instruments" && menuMarked?.id === i.key} role="option" aria-selected={chosen?.key === i.key} data-instrument={i.key} onclick={() => choose(i.key)}>
            <span>{i.name}</span>{#if chosen?.key === i.key}<Check size={16} strokeWidth={2} />{/if}
          </button>
        {/each}
      {/each}
      {#if text.trim() && !found.length}<p class="muted">No instrument is called that.</p>{/if}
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
        <p class="lede">{#if !chosen}Loading the instruments…{:else if chosen.key === KIT}Pads for the drums of General MIDI; a MIDI keyboard plays them on the usual keys.{:else if chosen.set}Brought in from {chosen.set}{chosen.recorded ? `: recorded from ${noteName(chosen.recorded[0])} to ${noteName(chosen.recorded[1])}, played from ${noteName(chosen.low)} to ${noteName(chosen.high)}` : chosen.pitched ? `, from ${noteName(chosen.low)} to ${noteName(chosen.high)}` : ""}.{:else if chosen.pitched}Recorded from {noteName(chosen.low + 3)} to {noteName(chosen.high - 3)}; the keys a little past that are the nearest recordings made higher or lower.{keys?.shift ? ` The keys are the notes as written: each sounds ${keys.shift === 24 ? "two octaves higher" : keys.shift === 12 ? "an octave higher" : keys.shift === -12 ? "an octave lower" : `${keys.shift} half tones away`}.` : ""}{keys?.playable ? ` Keys past what the instrument has (${noteName(keys.playable[0])} to ${noteName(keys.playable[1])}, as written) play nothing.` : ""}{chosen.held ? " A key held sounds on." : ""}{:else}Struck: every key plays it.{/if}</p>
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
        <Toggle on={pedal} labelledby="sustain-label" onchange={(on) => { pedal = on; live.sustain(on); }} />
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
    {#if loading}<p class="muted small" aria-live="polite">Getting the recordings…{loadingText ? ` ${loadingText}.` : ""}</p>{/if}
    {#if !loading && lost}<p class="error">{lost === 1 ? "One recording" : `${lost} recordings`} of this instrument could not be read on this device.</p>{/if}
    {#if sending}<p class="hint">Sent to {outPort?.name}{out.alsoHere ? ", and sounding here too" : ""}. Change it under MIDI.</p>{/if}

    <Tabs id="instrument-tabs" label="Instrument settings" value={tab} onpick={(t) => (tab = t)}
      tabs={[{ id: "sound", name: "Sound" }, { id: "edit", name: "Edit" }, { id: "keyboard", name: "MIDI" }, { id: "monitor", name: "Monitor" }]} />
    <div class="panel" id="instrument-tabs-panel" role="tabpanel">
      {#if tab === "sound"}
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
                    onclick={() => { playedOn = { ...playedOn, [chosen!.key]: k as "keys" | "pads" }; localStorage.setItem("sheeets.brought.on", JSON.stringify(playedOn)); loadBrought(); }}>{word}</button>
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
      {:else if tab === "edit"}
        {#if chosen && chosen.key !== KIT}
          <EditSound instrument={chosen} {kept}
            onkept={(k) => { kept = k; hearing = null; }} onhear={(v) => (hearing = v)} />
        {:else}
          <h2 class="pane">Edit</h2>
          <p class="hint">The drum kit of General MIDI is many instruments: choose one of its drums in the list to change it.</p>
        {/if}
      {:else if tab === "keyboard"}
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
            {@const bound = bindings(profile, learntOf(p.name))}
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
                    <button class="btn outline" type="button" aria-pressed={learning === r.role} onclick={() => (learning = learning === r.role ? null : r.role)}>{learning === r.role ? "Stop" : "Learn"}</button>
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
          <MidiOut ready={true} asking={false} {ports} {out} onout={(s) => (out = s)} onconnect={connect} ontest={testOut} />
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

{#if bringing}<BringIn onclose={() => (bringing = false)} onchanged={() => loadBrought(true)} />{/if}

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
