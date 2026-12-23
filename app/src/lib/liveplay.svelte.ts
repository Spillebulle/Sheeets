// Playing live, wherever it is played from: the Instruments tab and Play's
// keys panel.  The keys on the screen, a computer's keys, a MIDI keyboard and
// the M32's knobs, buttons, encoder, lights and screen all go through here, so
// they do the same in both.  Moved out of `Instruments.svelte` (0.8.0).
//
// The sound and the MIDI connection are modules of their own (`instrument.ts`
// `live`, `midi.ts`) and outlive a screen.  Who hears the keyboard is said by
// `PLAYING` (`hid/owner.ts`): of two places that play, the last to `attach`.
import { untrack } from "svelte";
import { SvelteSet } from "svelte/reactivity";
import { catalogue, drumOf, FAMILIES, fromKept, GM_DRUMS, GM_NAMES, isKit, KIT, KIT_ENTRIES, kitNotes, type Instrument } from "./catalogue";
import { bindings, detect, isDawPort, knobSteps, learn, loadLearnt, octaveOf, ROLES, roleOf, saveLearnt, stepOf, type Learnt, type Profile, type Role } from "./controllers";
import { curved, live, touchless, wheelName, wheelOf, type Curve } from "./instrument";
import { changeOf, loadKept, type Kept, type Variant } from "./variants";
import { bendOf, control as cc, gmDrumOf, gmProgramOf, loadOut, noteOff, noteOn, program, saveOut, DRUM_CHANNEL, type OutSettings } from "./midiout";
import { keptInstruments } from "./sampler/bring";
import { IMPORTED } from "./sampler/play";
import { midi, type Message } from "./midi";
import { loadPlaying, median, savePlaying, stepped, tapped } from "./playing";
import { Metronome } from "./recorder";
import { sharedContext, overallVolume, setOverallVolume } from "./audio";
import { learnM32, m32, m32Knob, m32KnobTwice, M32_MIDI, m32Show, m32State, onAction } from "./hid/live.svelte";
import type { HidAction } from "./hid/driver";
import type { Screen } from "./hid/screen";
import { typed, TYPING_DO } from "./playkeys";
import { keysOf, soundOf } from "./written";
import { back, count, enter, find, marked, move, type Item, type Place } from "./hid/menu";
import { plain } from "./percussion";
import { listed } from "./samples";
import { failed } from "./soundfiles";
import { Owner } from "./hid/owner";

/** Who plays the keyboard now: the last to `attach`. */
export const PLAYING = new Owner<LivePlay>();

const gm = GM_DRUMS as Record<string, string>;
const CURVES: Curve[] = ["soft", "normal", "hard", "fixed"];
const pctOf = (v: number) => `${Math.round(v * 100)} %`;
const clamp01 = (v: number) => Math.round(Math.max(0, Math.min(1, v)) * 100) / 100;
/** What each knob of a keyboard does, in words: "Knob 1: Volume". */
export const ROLE_NAME = new Map(ROLES.map((r) => [r.role, r.name.replace(/ \(.*\)$/, "")] as const));
/** What the keyboard's screen calls a knob's role: a word, so the value fits beside it (the owner: "make them more concise"). */
const SHORT: Partial<Record<string, string>> = { velocity: "Touch", bpm: "Tempo", click: "Click", length: "Length", instrument: "Sound", brightness: "Bright" };
const CURVE_LEVEL: Partial<Record<Curve, number>> = { soft: 21, normal: 64, hard: 106 };

export const iconOf = (i: Instrument): Screen["icon"] => i.set ? "sound"
  : ["Drum kit", "Drums", "Skins played by hand", "Wood and stone", "Shaken and scraped", "Body"].includes(i.family) || i.family.startsWith("Drum kit") ? "drums"
  : i.family === "Keyboards" ? "piano"
  : ["Mallets", "Cymbals and gongs", "Metal"].includes(i.family) ? "bell" : i.family === "Strings" ? "guitar" : "sound";

type Open = { kind: "instruments" | "sound"; at: Place; editing: string | null };

export type Options = {
  /** "tab": the Instruments tab, whose choice is kept as the instrument played
   *  there.  "play": Play's keys panel, whose sound follows the part
   *  (`follow`) unless one is picked, and whose choice is kept for no one. */
  where: "tab" | "play";
  /** The M32's Play and Stop, where they start and stop something other than the metronome. */
  transport?: { play: () => void; stop: () => void; playing: () => boolean };
};

export class LivePlay {
  readonly where: "tab" | "play";
  set = $state(loadPlaying());
  all = $state<Instrument[]>([]);
  brought = $state.raw<Instrument[]>([]);
  text = $state("");
  loading = $state(false);
  loadingText = $state("");
  /** The instrument's recordings downloading: bytes had of all. */
  having = $state.raw<{ got: number; total: number } | null>(null);
  lost = $state(0);
  /** Why the app's own recording of the instrument is not here (no network,
   *  not on the server): a stand-in sounds meanwhile.  "" where it is. */
  unhad = $state("");
  awake = $state(false);
  midiTick = $state(0);
  kept = $state<Kept>(loadKept());
  /** A variant being changed, heard before it is kept. */
  hearing = $state.raw<Variant | null>(null);
  out = $state<OutSettings>(loadOut());
  typingLevel = $state(90);
  /** The notes sounding now, for lighting keys and pads. */
  readonly down = new SvelteSet<number>();
  pedal = $state(false);
  learning = $state<Role | null>(null);
  learnt = $state<Record<string, Learnt>>({});
  handled = $state<number | null>(null);
  allFull = $state(false);
  ticking = $state(false);
  said = $state("");
  menu = $state<Open | null>(null);
  /** Whether this one hears the keyboard now (`PLAYING`). */
  owning = $state(false);
  /** Play: the sound of the part where it is, and one picked instead (null: follow the part). */
  follow = $state<string | null>(null);
  picked = $state<string | null>(null);
  // whether a brought-in instrument is played on keys or pads, where the person said (its guess is not always right)
  playedOn = $state<Record<string, "keys" | "pads">>((() => { try { return JSON.parse(localStorage.getItem("sheeets.brought.on") ?? "{}"); } catch { return {}; } })());

  readonly list = $derived(this.all.length ? [...KIT_ENTRIES, ...this.all, ...this.brought] : []);
  /** The instrument's key played now. */
  readonly key = $derived.by(() => (this.where === "play" ? this.picked ?? this.follow ?? this.set.instrument : this.set.instrument));
  readonly chosen = $derived(this.list.find((i) => i.key === this.key) ?? this.list.find((i) => i.key === "piano") ?? null);
  readonly found = $derived.by(() => {
    const t = plain(this.text);
    return t ? this.list.filter((i) => plain(`${i.name} ${i.family}`).includes(t)) : this.list;
  });
  readonly groups = $derived.by(() => {
    const out: { family: string; list: Instrument[] }[] = [];
    for (const i of this.found) (out.find((g) => g.family === i.family) ?? out[out.push({ family: i.family, list: [] }) - 1]).list.push(i);
    const rank = (f: string) => { const k = FAMILIES.indexOf(f); return k < 0 ? FAMILIES.length : k; };
    return out.sort((a, b) => rank(a.family) - rank(b.family));
  });
  // a key is the note as written: a glockenspiel's octave 0 is its written one, two under what sounds (`written.ts`)
  readonly keys = $derived(this.chosen?.pitched ? keysOf(this.chosen) : null);
  readonly range = $derived(this.keys?.shown ?? [0, 0]);
  readonly pads = $derived(!this.chosen || this.chosen.pitched ? [] : isKit(this.chosen.key)
    ? Object.entries(kitNotes(this.chosen.key, gm)).map(([note, what]) => ({ note: Number(note), name: GM_NAMES[Number(note)] ?? what }))
    : this.chosen.pads ?? [{ note: 60, name: this.chosen.name }]);
  readonly imported = $derived(!!this.chosen?.key.startsWith(IMPORTED));
  // the variant played here for the chosen instrument
  readonly variant = $derived(this.chosen ? this.kept.list.find((v) => v.id === this.kept.live[this.chosen!.key]) ?? null : null);
  readonly outPort = $derived((void this.midiTick, midi.outputNamed(this.out.port)));
  readonly sending = $derived(!!this.outPort && this.out.live);
  readonly ports = $derived((void this.midiTick, midi.ports));
  readonly inputs = $derived(this.ports.filter((p) => p.kind === "input" && p.connected && !isDawPort(p.name)));
  /** The list as it is shown (families in their order), which is the order a
   *  knob or a button goes through it: the catalogue's own order is not, and
   *  the owner saw the choice jump about the list. */
  readonly shownKeys = $derived(this.groups.flatMap((g) => g.list.map((i) => i.key)));
  readonly instrumentTree = $derived<Item[]>(this.groups.map((g) => ({ id: `family:${g.family}`, name: g.family, children: g.list.map((i) => ({ id: i.key, name: i.name })) })));
  readonly menuMarked = $derived(this.menu ? marked(this.treeOf(this.menu), this.menu.at) : null);

  private sentOut = new Map<number, [number, number]>();
  private rolling = new Map<number, ReturnType<typeof setTimeout>>();
  // what each held id sounds as, for lighting keys and pads
  private held = new Map<number, number>();
  private lastAbs = new Map<string, number>();
  private knobKept = 0;
  private fullRun = 0;
  private metro: Metronome | null = null;
  private taps: number[] = [];
  private saidTimer: ReturnType<typeof setTimeout> | undefined;
  private browsing: ReturnType<typeof setTimeout> | undefined;
  private menuTimer: ReturnType<typeof setTimeout> | undefined;
  private knobLevel = new Map<number, number>();
  private typing = new Map<string, number>();
  private transport: Options["transport"];
  private loaded = false;

  constructor(o: Options) {
    this.where = o.where;
    this.transport = o.transport;
  }

  /** The effects it keeps: called once, as the screen that has it is made. */
  effects() {
    $effect(() => savePlaying($state.snapshot(this.set)));
    $effect(() => saveOut($state.snapshot(this.out)));
    $effect(() => { const v = this.hearing && this.hearing.id === this.variant?.id ? this.hearing : this.variant; if (this.owning) live.setChange(v ? changeOf(v, null) : null); });
    $effect(() => { const c = this.chosen; if (c && this.owning) live.setWheel(wheelOf(c.key, c.pitched)); });
    $effect(() => { const bpm = this.set.bpm; if (this.metro) this.metro.bpm = bpm; });
    // Play: the recordings of the sound the part changes to, fetched as it changes
    // (a moment after the last change: a knob turned through the list fetches only where it stops)
    if (this.where === "play") $effect(() => {
      void this.chosen?.key;
      if (!this.owning) return;
      untrack(() => { clearTimeout(this.browsing); this.browsing = setTimeout(() => void this.ready(), 150); });
    });
    // the screen: a menu where one is open; else the instrument, and what was
    // just changed (else the octave and the metronome)
    $effect(() => {
      if (!this.owning) return;
      const menu = this.menu, at = this.menuMarked, said = this.said;
      if (menu && at) {
        const tree = this.treeOf(menu);
        if (menu.kind === "sound") {
          const x = this.SOUND.find((s) => s.id === at.id)!;
          m32Show({ title: x.name, icon: "sound", line: menu.editing ? `< ${x.value()} >  turn` : `${x.value()}   ${count(tree, menu.at)}` });
        } else if (at.children) m32Show({ title: at.name, icon: this.familyIcon(at.name), line: `Families ${count(tree, menu.at)}` });
        else {
          const one = this.list.find((i) => i.key === at.id);
          m32Show({ title: at.name, icon: one ? iconOf(one) : "sound", line: said || (at.id === this.key ? `Playing ${count(tree, menu.at)}` : `Press: play ${count(tree, menu.at)}`) });
        }
        return;
      }
      const chosen = this.chosen;
      if (!chosen) return;
      const keys = m32.octave ? ` keys ${m32.octave > 0 ? "+" : ""}${m32.octave}` : "", oct = this.set.octave ? ` oct ${this.set.octave > 0 ? "+" : ""}${this.set.octave}` : "";
      const following = this.where === "play" && !this.picked ? "Part · " : "";
      m32Show({ title: chosen.name, icon: iconOf(chosen), line: said || `${following}${(oct + keys).trim() || chosen.family}${this.ticking ? ` ${this.set.bpm} bpm` : ""}` });
    });
    $effect(() => { if (this.owning) m32State({ menus: true, menu: this.menu?.kind ?? null }); });
    $effect(() => { if (this.owning) m32State({ metronome: this.ticking, playing: this.ticking || !!this.transport?.playing() }); });
  }

  /** Hear the keyboard from now on (and take it from whoever had it), until
   *  the function returned is called. */
  attach(): () => void {
    const a = midi.watch(() => (this.midiTick += 1));
    // the keys and the buttons are heard only while it has them: never two listening at once
    let off = () => {};
    const release = PLAYING.claim(this, (on) => {
      this.owning = on;
      off();
      if (!on) { off = () => {}; this.letGo(); return; }
      const b = midi.hear((m) => this.heard(m)), c = onAction((x) => this.hid(x));
      off = () => { b(); c(); };
    });
    if (this.set.midi) void this.connect(true);
    return () => { a(); release(); off(); };
  }

  /** The recordings listed and the instruments brought in, then the sound made ready. */
  async start(): Promise<void> {
    if (this.loaded) return;
    this.loaded = true;
    const [r] = await Promise.all([listed(), this.loadBrought()]);
    this.all = catalogue(r);
    // Play's panel fetches the sound once it has the keyboard and knows the part's (`effects`)
    if (this.where === "tab") await this.ready();
  }

  /** Everything held let go, and the keyboard's lights as nothing plays. */
  private letGo() {
    clearTimeout(this.menuTimer);
    clearTimeout(this.browsing);
    clearTimeout(this.saidTimer);
    for (const id of [...this.held.keys()]) this.release(id);
    this.metro?.stop();
    this.ticking = false;
    this.menu = null;
    m32State({ metronome: false, playing: false, menus: false, menu: null });
    learnM32(null);
  }

  // ---------------------------------------------------------------- sound

  wake() {
    live.wake();
    this.awake = live.awake;
    if (!this.awake) setTimeout(() => (this.awake = live.awake), 200);
  }
  /** Play an instrument: on the tab it is the one played there from now on; in Play, until the part is followed again. */
  async choose(key: string) {
    if (this.where === "play") { this.picked = key; return; }       // fetched as it changes (`effects`)
    this.set.instrument = key;
    await this.ready();
  }
  /** Play: the part's own sound again. */
  followPart() { this.picked = null; }
  async ready() {
    const chosen = this.chosen;
    if (!chosen) return;
    this.loading = true;
    this.loadingText = "";
    this.having = null;
    this.unhad = "";
    const names = isKit(chosen.key) ? [...new Set(Object.values(kitNotes(chosen.key, gm)))] : [chosen.key];
    // The app's own sounds come from the server the first time (lossless, kept after: `soundfiles.ts`), the
    // whole instrument before a key plays: nothing sounds in place of a recording on its way (the owner,
    // 2026-12-23: "I never want to hear the wrong sound, it should then show "Downloading..." with a progress bar").
    try {
      this.lost = await live.load(names, (done, of) => (this.loadingText = `${done} of ${of} recordings ready`), (h) => { if (h.total && h.got < h.total) this.having = { got: h.got, total: h.total }; });
    } finally { this.loading = false; this.having = null; }
    const away = live.missing;
    if (away.length) this.unhad = failed.get(away[0]) ?? "It could not be had.";
    this.awake = live.awake;
    if (this.out.port && this.out.live && this.out.programs && chosen.pitched) this.sendOut(program(this.out.channel, gmProgramOf(chosen.key)));
  }
  async loadBrought(again = false) {
    const map = await keptInstruments(again);
    this.brought = [...map.entries()].map(([key, { set, inst }]) => fromKept(key, set.name, this.playedOn[key] ? { ...inst, pitched: this.playedOn[key] === "keys" } : inst));
    try { localStorage.setItem("sheeets.brought", String(this.brought.length)); } catch { /* this visit only */ }
  }
  setPlayedOn(key: string, on: "keys" | "pads") {
    this.playedOn = { ...this.playedOn, [key]: on };
    localStorage.setItem("sheeets.brought.on", JSON.stringify(this.playedOn));
    void this.loadBrought();
  }

  // ---------------------------------------------------------------- MIDI out

  sendOut(data: number[]) { if (this.outPort) midi.send(this.outPort.id, data); }
  testOut() {
    this.sendOut(noteOn(this.out.channel, 60, 100));
    setTimeout(() => this.sendOut(noteOff(this.out.channel, 60)), 400);
    setTimeout(() => { this.sendOut(noteOn(DRUM_CHANNEL, 38, 100)); setTimeout(() => this.sendOut(noteOff(DRUM_CHANNEL, 38)), 100); }, 600);
  }

  /** A note to sound, whatever it came from: the instrument decides what. */
  press(id: number, note: number, velocity: number, stamp?: number, drums = false, pad = false) {
    const chosen = this.chosen;
    if (!chosen) return;
    if (!live.awake) { live.wake(); this.awake = live.awake; }
    // no key sounds until its recordings are here: never another sound in their place
    if (this.loading) return;
    const set = this.set, level = curved(velocity, set.curve, set.fixed), sending = this.sending, here = !sending || this.out.alsoHere;
    if (drums || !chosen.pitched) {
      const what = drums || !this.imported ? drumOf(drums && !isKit(chosen.key) ? KIT : chosen.key, note, gm) : chosen.key;
      if (!what) return;
      if (sending) { const n = drums || isKit(chosen.key) || this.imported ? note : gmDrumOf(what); this.sendOut(noteOn(DRUM_CHANNEL, n, level)); this.sentOut.set(id, [DRUM_CHANNEL, n]); }
      if (here) {
        // a brought-in kit is played by its keys; the app's own drums by name
        live.press(id, what, this.imported && !drums ? note : null, level, stamp);
        if (pad && set.roll && !this.imported) this.rolling.set(id, setTimeout(() => { this.rolling.delete(id); live.roll(id, what, level); }, 280));
      }
    } else {
      // the written note sounds where the instrument sounds; one it does not reach plays nothing
      const sounds = this.keys ? soundOf(this.keys, note) : note;
      if (sounds === null) return;
      if (sending) { this.sendOut(noteOn(this.out.channel, sounds, level)); this.sentOut.set(id, [this.out.channel, sounds]); }
      if (here) live.press(id, chosen.key, sounds, level, stamp);
    }
    this.held.set(id, note);
    this.down.add(note);
  }
  release(id: number, stamp?: number) {
    clearTimeout(this.rolling.get(id));
    this.rolling.delete(id);
    const was = this.sentOut.get(id);
    if (was) { this.sendOut(noteOff(was[0], was[1])); this.sentOut.delete(id); }
    live.release(id, stamp);
    const note = this.held.get(id);
    this.held.delete(id);
    if (note !== undefined && ![...this.held.values()].includes(note)) this.down.delete(note);
  }
  panic() {
    for (const [ch] of new Set([...this.sentOut.values()].map(([c]) => [c]))) this.sendOut(cc(ch, 123, 0));
    if (this.outPort) for (const ch of [this.out.channel, DRUM_CHANNEL]) { this.sendOut(cc(ch, 64, 0)); this.sendOut(cc(ch, 123, 0)); }
    this.sentOut.clear();
    live.panic();
    this.held.clear();
    this.down.clear();
    this.pedal = false;
  }
  setPedal(on: boolean) { this.pedal = on; live.sustain(on); }

  // ---------------------------------------------------------------- MIDI in

  profileOf = (port: string): Profile => detect(midi.nameOf(port), midi.identities.get(port) ?? null);
  deviceOf = (port: string): string => midi.nameOf(port);
  learntOf = (device: string): Learnt => this.learnt[device] ?? loadLearnt(device);
  knobsOf = (port: string): string[] => {
    const profile = this.profileOf(port), bound = bindings(profile, this.learntOf(midi.nameOf(port))), out: string[] = [];
    for (const c of profile.controls) {
      const role = [...bound.entries()].find(([, b]) => b.input === c.in)?.[0];
      if (c.in && c.id.startsWith("knob")) out.push(`${c.label}: ${role ? ROLE_NAME.get(role) ?? role : "nothing yet"}`);
    }
    return out;
  };

  async connect(again = false) {
    this.set.midi = true;
    await (again ? midi.startAgain() : midi.start());
    if (midi.sysex) midi.askIdentity();
  }

  heard(m: Message) {
    const chosen = this.chosen;
    if (m.kind === "on") this.press(m.a, m.a + (m.channel === 10 ? 0 : 12 * this.set.octave + (this.keys?.home ?? 0)), m.b, m.time, m.channel === 10 && !isKit(chosen?.key ?? "") && !!chosen?.pitched);
    else if (m.kind === "off") this.release(m.a, m.time);
    else if (m.kind === "cc" || m.kind === "bend" || m.kind === "pressure") this.control(m);
    if (m.kind === "on") {
      this.handled = median(live.handling);
      // a keyboard sending every key at 127 makes Touch do nothing: say so.
      // The owner's M32 sent every key at 127 (its fixed velocity, Shift +
      // Octave down, was on: 88 of 88 note-ons in two captures), and "key
      // sensitivity doesn't work" was that, not the curve.
      this.fullRun = m.b === 127 ? this.fullRun + 1 : 0;
      const was = this.allFull;
      this.allFull = this.fullRun >= 8;
      if (this.allFull && !was) this.say("Keys all at full");
    }
  }

  control(m: Message, device = this.deviceOf(m.port), profile = this.profileOf(m.port)) {
    // the M32's knobs come over USB while its screen is drawn: not twice if MIDI sends them too
    if (m.port && m32KnobTwice(profile, m)) return;
    const set = this.set, chosen = this.chosen;
    if (this.learning && (m.kind === "cc" || m.kind === "bend")) {
      this.learnt[device] = learn(this.learntOf(device), m, this.learning, profile);
      saveLearnt(device, this.learnt[device]);
      this.learning = null;
      return;
    }
    const role = roleOf(m, profile, this.learntOf(device));
    if (!role) return;
    const level = m.b / 127, key = `${device} ${m.a}`, last = this.lastAbs.get(key) ?? null;
    this.lastAbs.set(key, m.b);
    const pct = `${Math.round(level * 100)} %`, sending = this.sending, out = this.out;
    switch (role) {
      case "pitchBend": live.bend(m.bend ?? 0); if (sending) this.sendOut(bendOf(out.channel, m.bend ?? 0)); if (m.bend) this.say(`Pitch bend ${m.bend > 0 ? "+" : ""}${(m.bend * live.bendRange).toFixed(1)}`); break;
      case "sustain": { const was = this.pedal; this.pedal = m.b >= 64; live.sustain(this.pedal); if (sending) this.sendOut(cc(out.channel, 64, this.pedal ? 127 : 0)); if (was !== this.pedal) this.say(this.pedal ? "Sustain on" : "Sustain off"); break; }
      case "modulation": live.modulate(level); if (sending) this.sendOut(cc(out.channel, 1, m.b)); { const w = wheelName(chosen ? wheelOf(chosen.key, chosen.pitched) : "none"); this.say(w ? `${w} ${pct}` : "Modulation: none here"); } break;
      case "volume": set.volume = level; live.setVolume(level); this.say(`Volume ${pct}`); break;
      case "brightness": set.bright = level; live.setBright(level); this.say(`Bright ${pct}`); break;
      case "reverb": set.reverb = level; live.setReverb(level); this.say(`Room ${pct}`); break;
      case "velocity": set.curve = (["soft", "normal", "hard"] as Curve[])[Math.min(2, Math.floor(level * 3))]; this.say(chosen && touchless(chosen.key) ? `Touch ${set.curve} (none here)` : `Touch ${set.curve}`); break;
      case "octave": set.octave = octaveOf(m.b); this.say(`Octave ${set.octave > 0 ? "+" : ""}${set.octave}`); break;
      case "bpm": if (last !== null) { set.bpm = Math.max(30, Math.min(300, set.bpm + m.b - last)); this.say(`Tempo ${set.bpm}`); } break;
      case "click": set.click = level; if (this.metro) this.metro.level = level; this.say(`Click ${pct}`); break;
      case "instrument": {
        // an absolute knob steps once every few values; a relative one each detent
        const enc = profile.controls.find((c) => c.role === "instrument")?.encoding ?? "abs7", step = stepOf(m.b, enc, last);
        if (enc !== "abs7") { if (step) this.browse(Math.sign(step)); break; }
        const r = knobSteps(this.knobKept, step);
        this.knobKept = r.kept;
        if (r.steps) this.browse(r.steps);
        break;
      }
      case "octaveUp": if (m.b >= 64) this.octaveBy(1); break;
      case "octaveDown": if (m.b >= 64) this.octaveBy(-1); break;
      case "instrumentNext": if (m.b >= 64) this.browse(1); break;
      case "instrumentPrevious": if (m.b >= 64) this.browse(-1); break;
      case "panic": if (m.b >= 64) { this.panic(); this.say("All notes off"); } break;
    }
  }

  forget(device: string, input: string) {
    const out = { ...this.learntOf(device) };
    out[input] = null;                           // nothing does it now, the profile's own included
    this.learnt[device] = out;
    saveLearnt(device, out);
  }

  // ---------------------------------------------------------- the metronome

  metronome(on = !this.ticking) {
    if (on) {
      if (!live.awake) { live.wake(); this.awake = live.awake; }
      this.metro ??= new Metronome(sharedContext(), this.set.bpm);
      this.metro.bpm = this.set.bpm;
      this.metro.level = this.set.click;
      this.metro.start();
    } else this.metro?.stop();
    this.ticking = on;
  }
  /** Tapped two or more times, the tempo. */
  tap() {
    const now = performance.now();
    this.taps = [...this.taps.filter((t) => now - t < 8000), now].slice(-8);
    const bpm = tapped(this.taps);
    if (bpm) this.set.bpm = bpm;
  }

  // ------------------------------------------- the keyboard's own buttons (M32)

  // Its buttons, encoder, lights and screen over USB (`lib/hid`), connected in
  // Settings.  What each button does is learnt in the MIDI tab.
  say(text: string) { this.said = text; clearTimeout(this.saidTimer); this.saidTimer = setTimeout(() => (this.said = ""), 2500); }
  /** Through the list `by` steps, round the ends: the recordings are fetched once the turning stops. */
  browse(by: number) {
    const keys = this.shownKeys.length ? this.shownKeys : this.list.map((i) => i.key);
    if (!keys.length) return;
    const next = stepped(keys, this.key, by);
    if (this.where === "play") { this.picked = next; return; }      // fetched as it changes (`effects`)
    this.set.instrument = next;
    clearTimeout(this.browsing);
    this.browsing = setTimeout(() => this.ready(), 250);
  }
  // Menus on the keyboard's screen, walked with the 4-D encoder (the owner's
  // design, 2026-12-20): Browser opens the instruments (families, then the
  // instruments of one), Plug-in the sound settings. Turn, up or down move
  // through a level; right or a press go in (a press on an instrument chooses
  // it, on a setting changes it with the turn); left goes back, and out at the
  // top; the same button again, or 20 s untouched, closes it. Outside a menu the
  // encoder's turn is the volume and its press opens the instruments' menu.
  readonly SOUND: { id: string; name: string; value: () => string; by: (k: number) => void }[] = [
    { id: "volume", name: "Volume", value: () => pctOf(this.set.volume), by: (k) => { this.set.volume = clamp01(this.set.volume + k * 0.05); live.setVolume(this.set.volume); } },
    { id: "bright", name: "Brightness", value: () => pctOf(this.set.bright), by: (k) => { this.set.bright = clamp01(this.set.bright + k * 0.05); live.setBright(this.set.bright); } },
    { id: "room", name: "Room", value: () => pctOf(this.set.reverb), by: (k) => { this.set.reverb = clamp01(this.set.reverb + k * 0.05); live.setReverb(this.set.reverb); } },
    { id: "touch", name: "Touch", value: () => this.set.curve, by: (k) => { this.set.curve = CURVES[(CURVES.indexOf(this.set.curve) + k + 4 * CURVES.length) % CURVES.length]; } },
    { id: "metronome", name: "Metronome", value: () => (this.ticking ? "on" : "off"), by: () => this.metronome() },
    { id: "tempo", name: "Tempo", value: () => `${this.set.bpm}`, by: (k) => { this.set.bpm = Math.max(30, Math.min(300, this.set.bpm + k)); } },
    { id: "click", name: "Metronome volume", value: () => pctOf(this.set.click), by: (k) => { this.set.click = clamp01(this.set.click + k * 0.05); if (this.metro) this.metro.level = this.set.click; } },
  ];
  private readonly soundTree: Item[] = this.SOUND.map((x) => ({ id: x.id, name: x.name }));
  private treeOf(m: Open) { return m.kind === "instruments" ? this.instrumentTree : this.soundTree; }
  private touchMenu() { clearTimeout(this.menuTimer); this.menuTimer = setTimeout(() => (this.menu = null), 20000); }
  openMenu(kind: Open["kind"]) {
    if (this.menu?.kind === kind) { this.menu = null; return; }
    const at = kind === "instruments" ? find(this.instrumentTree, this.key) ?? [0] : [0];
    this.menu = { kind, at, editing: null };
    this.touchMenu();
  }
  private walk(a: HidAction): boolean {
    const menu = this.menu;
    if (!menu) return false;
    const tree = this.treeOf(menu);
    this.touchMenu();
    const go = a.role === "navTurn" ? Math.sign(a.steps ?? 0) : a.role === "navDown" ? 1 : a.role === "navUp" ? -1 : 0;
    if (menu.editing) {
      const x = this.SOUND.find((s) => s.id === menu.editing);
      if (go && x) { x.by(go); return true; }
      if (a.role === "navLeft" || a.role === "navPush" || a.role === "navRight") { this.menu = { ...menu, editing: null }; return true; }
      return false;
    }
    if (go) { this.menu = { ...menu, at: move(tree, menu.at, go) }; return true; }
    if (a.role === "navLeft") { const up = back(menu.at); this.menu = up ? { ...menu, at: up } : null; return true; }
    if (a.role === "navRight" || a.role === "navPush") {
      const r = enter(tree, menu.at);
      if (!r.chosen) { this.menu = { ...menu, at: r.at }; return true; }
      if (menu.kind === "instruments") { if (a.role === "navPush") { void this.choose(r.chosen.id); this.say("Chosen"); } }
      else this.menu = { ...menu, editing: r.chosen.id };
      return true;
    }
    return false;
  }
  private familyIcon(family: string): Screen["icon"] { const one = this.list.find((i) => i.family === family); return one ? iconOf(one) : "sound"; }

  // The M32's knobs over USB (while the app draws its screen the keyboard sends
  // them there and not as MIDI controllers: the owner, "What do the other knobs
  // do now? Seems like nothing"): each is the MIDI knob it is in MIDI mode, at
  // a level of 0-127 kept here and moved a step per detent, so its role, what
  // was learnt and what it says are the same either way. A level setting
  // starts from where it stands now; touching a knob says what it does.
  private levelNow(role: Role | null): number | null {
    switch (role) {
      case "volume": return this.set.volume * 127;
      case "brightness": return this.set.bright * 127;
      case "reverb": return this.set.reverb * 127;
      case "click": return this.set.click * 127;
      default: return null;
    }
  }
  private firstLevel(role: Role | null): number {
    if (role === "velocity") return CURVE_LEVEL[this.set.curve] ?? 64;
    if (role === "octave") return ((this.set.octave + 3) / 6) * 127;
    return 64;
  }
  private valueOf(role: Role | null): string {
    const set = this.set;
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
  private m32Port = (): string => this.inputs.find((p) => this.profileOf(p.id).id === "ni-kk-m32")?.id ?? "";
  private fromKnob(a: HidAction) {
    const n = a.knob!, port = this.m32Port(), device = port ? this.deviceOf(port) : M32_MIDI;
    const k = m32Knob(n, 0, device, port);
    if (!a.touch && !k.role && !this.learning) { this.say(`Knob ${n}: unset`); return; }
    if (a.touch) {
      if (!a.down || this.learning) return;
      const name = k.role ? SHORT[k.role] ?? ROLE_NAME.get(k.role) ?? k.role : null;
      this.say(name ? `${name} ${this.valueOf(k.role)}`.trim() : `Knob ${n}: unset`);
      return;
    }
    const was = this.levelNow(k.role) ?? this.knobLevel.get(n) ?? this.firstLevel(k.role);
    const free = k.role === "bpm" || k.role === "instrument";      // these follow the change, not the level
    const now = free ? was + (a.steps ?? 0) : Math.max(0, Math.min(127, Math.round(was) + (a.steps ?? 0)));
    this.knobLevel.set(n, now);
    this.lastAbs.set(`${device} ${k.m.a}`, was);
    // no port: control() drops an M32 knob from its MIDI port once knobs come over USB, and this one is that USB turn
    const m = m32Knob(n, now, device, "").m;
    this.control(m, device, k.profile);
  }
  octaveBy(by: number) { this.set.octave = Math.max(-4, Math.min(4, this.set.octave + by)); this.say(`Octave ${this.set.octave > 0 ? "+" : ""}${this.set.octave}`); }
  hid(a: HidAction) {
    if (a.knob) { this.fromKnob(a); return; }
    if (!a.down || !a.role) return;
    if (this.walk(a)) return;
    const t = this.transport;
    switch (a.role) {
      case "menu": this.openMenu("instruments"); break;
      case "soundMenu": this.openMenu("sound"); break;
      // outside a menu the turn is the volume (the owner: "When I turn the knob without browser enabled it should change volume")
      // the encoder turn is the volume of everything (instruments, metronome, playback); knob 1 the instrument's
      // (the owner: "the 4D one would change metronome, instruments, everything")
      case "navTurn": setOverallVolume(overallVolume() + (a.steps ?? 0) * 0.05); this.say(`Master ${pctOf(overallVolume())}`); break;
      case "navPush": this.openMenu("instruments"); break;
      case "instrumentNext": this.browse(1); break;
      case "instrumentPrevious": this.browse(-1); break;
      // the M32's own Octave buttons move its keys on the keyboard itself: the app adds nothing
      case "octaveUp": if (a.input !== "hid octaveUp") this.octaveBy(1); break;
      case "octaveDown": if (a.input !== "hid octaveDown") this.octaveBy(-1); break;
      case "metronome": this.metronome(); this.say(this.ticking ? `Metronome ${this.set.bpm}` : "Metronome off"); break;
      // in Play, Play and Stop are the piece's playback where it is offered
      case "play": if (t) { t.play(); this.say("Playback"); } else { this.metronome(true); this.say(`Metronome ${this.set.bpm}`); } break;
      case "stop": if (t) { t.stop(); this.say("Stopped"); } else { this.metronome(false); this.say("Metronome off"); } break;
      case "tempo": this.tap(); this.say(`Tempo ${this.set.bpm}`); break;
      case "panic": this.panic(); this.say("All notes off"); break;
      case "record": this.say("Record is in Edit"); break;
    }
  }

  // ----------------------------------------------------- a computer's keys

  keydown(e: KeyboardEvent) {
    const t = e.target as HTMLElement | null;
    if (!this.owning || e.repeat || e.ctrlKey || e.metaKey || e.altKey || t?.closest("input, textarea, select, [contenteditable]")) return;
    const act = TYPING_DO[e.code];
    if (act) {
      e.preventDefault();
      if (act === "down") this.set.octave = Math.max(-4, this.set.octave - 1);
      else if (act === "up") this.set.octave = Math.min(4, this.set.octave + 1);
      else this.typingLevel = Math.max(10, Math.min(127, this.typingLevel + (act === "softer" ? -20 : 20)));
      return;
    }
    const chosen = this.chosen, typedNote = typed(e.code, this.set.octave);
    if (typedNote === null || !chosen) return;
    const note = typedNote + (chosen.pitched ? this.keys?.home ?? 0 : 0);
    e.preventDefault();
    const id = 1000 + note;
    this.typing.set(e.code, id);
    this.press(id, chosen.pitched ? note : this.padNote(note), this.typingLevel);
  }
  keyup(e: KeyboardEvent) {
    const id = this.typing.get(e.code);
    if (id === undefined) return;
    this.typing.delete(e.code);
    this.release(id);
  }
  /** On pads, the home row plays them in order. */
  private padNote(note: number): number {
    const pads = this.pads, k = ((note - 60 - 12 * this.set.octave) % pads.length + pads.length) % pads.length;
    return pads[k]?.note ?? 60;
  }
}
