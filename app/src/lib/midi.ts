// MIDI coming in: keyboards and controllers, through whatever the platform
// gives.  Today that is Web MIDI (Chromium browsers, WebView2 on Windows, the
// Android System WebView); a native bridge (Linux's WebKitGTK has no Web MIDI,
// Android's own MIDI service as a fallback) would be another `Source`.  What
// comes out is one shape of message whatever the source, stamped on
// performance.now()'s clock, and one list of ports that follows plugging in
// and out.  A module, not a component: the ports stay open across screens.

export type Kind = "on" | "off" | "cc" | "bend" | "pressure" | "touch" | "program" | "sysex" | "clock" | "other";

export type Message = {
  kind: Kind;
  /** 1 to 16; 0 for a system message. */
  channel: number;
  /** Note or controller number, program; `b` the velocity or value. */
  a: number; b: number;
  /** Pitch bend: -1 to 1. */
  bend?: number;
  data: number[];
  /** performance.now() when it came in (as the platform stamps it). */
  time: number;
  port: string;
};

export type Port = {
  id: string; name: string; manufacturer: string; kind: "input" | "output";
  /** Plugged in. */
  connected: boolean;
  /** Another program holds it: Windows lets one program open a port at a time. */
  busy: boolean;
};

export type Status =
  | "idle"         // not asked yet
  | "asking"
  | "ready"
  | "unsupported"  // this browser or app has no Web MIDI (Linux app, Safari, Firefox without the add-on)
  | "insecure"     // Web MIDI only on https or the app itself
  | "refused"      // the person (or a setting) said no
  | "error";

/** One way of reaching MIDI devices. */
export interface Source {
  start(): Promise<{ status: Status; sysex: boolean; detail?: string }>;
  ports(): Port[];
  /** `at`: when, on performance.now()'s clock (now if left out or past). */
  send(port: string, data: number[], at?: number): boolean;
  onmessage: (m: Message) => void;
  onchange: () => void;
}

/** A pitch class by its usual name. */
const NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];
/** A MIDI note by name and octave: 60 is C4. */
export const noteName = (n: number): string => `${NAMES[((n % 12) + 12) % 12]}${Math.floor(n / 12) - 1}`;

const hex = (n: number) => n.toString(16).toUpperCase().padStart(2, "0");
export const hexOf = (data: number[]): string => data.map(hex).join(" ");

/** One message from its bytes.  A note on at velocity 0 is a note off, as the
 *  standard says. */
export function parse(data: ArrayLike<number>, time: number, port: string): Message {
  const bytes = Array.from(data), status = bytes[0] ?? 0, a = bytes[1] ?? 0, b = bytes[2] ?? 0;
  const base = { channel: (status & 0x0f) + 1, a, b, data: bytes, time, port };
  switch (status & 0xf0) {
    case 0x90: return { ...base, kind: b === 0 ? "off" : "on" };
    case 0x80: return { ...base, kind: "off" };
    case 0xb0: return { ...base, kind: "cc" };
    case 0xe0: { const v = (b << 7) | a; return { ...base, kind: "bend", bend: v >= 8192 ? (v - 8192) / 8191 : (v - 8192) / 8192 }; }
    case 0xd0: return { ...base, kind: "pressure" };
    case 0xa0: return { ...base, kind: "touch" };
    case 0xc0: return { ...base, kind: "program" };
  }
  if (status === 0xf0) return { ...base, channel: 0, kind: "sysex" };
  if (status === 0xf8 || status === 0xfa || status === 0xfb || status === 0xfc) return { ...base, channel: 0, kind: "clock" };
  return { ...base, channel: 0, kind: "other" };
}

/** A message in words, for the monitor. */
export function described(m: Message): string {
  const note = noteName;
  switch (m.kind) {
    case "on": return `Note on ${note(m.a)} (${m.a}), velocity ${m.b}, channel ${m.channel}`;
    case "off": return `Note off ${note(m.a)} (${m.a}), channel ${m.channel}`;
    case "cc": return `Control ${m.a} = ${m.b}, channel ${m.channel}`;
    case "bend": return `Pitch bend ${(m.bend ?? 0).toFixed(2)}, channel ${m.channel}`;
    case "pressure": return `Pressure ${m.a}, channel ${m.channel}`;
    case "touch": return `Key pressure ${note(m.a)} ${m.b}, channel ${m.channel}`;
    case "program": return `Program ${m.a + 1}, channel ${m.channel}`;
    case "sysex": return `System exclusive, ${m.data.length} bytes`;
    case "clock": return "Clock";
    default: return "Other";
  }
}

/** The universal identity request (needs system exclusive). */
export const IDENTITY_REQUEST = [0xf0, 0x7e, 0x7f, 0x06, 0x01, 0xf7];

export type Identity = { manufacturer: number[]; family: number; model: number; version: number[] };

/** An identity reply: F0 7E <device> 06 02 <maker: 1 or 3 bytes> <family 2> <model 2> <version 4> F7. */
export function identityOf(data: number[]): Identity | null {
  if (data[0] !== 0xf0 || data[1] !== 0x7e || data[3] !== 0x06 || data[4] !== 0x02) return null;
  const long = data[5] === 0, maker = long ? data.slice(5, 8) : data.slice(5, 6), at = long ? 8 : 6;
  if (data.length < at + 9) return null;
  return { manufacturer: maker, family: data[at] | (data[at + 1] << 7), model: data[at + 2] | (data[at + 3] << 7), version: data.slice(at + 4, at + 8) };
}

// ------------------------------------------------------------- Web MIDI

type WebInput = { id: string; name: string | null; manufacturer: string | null; state: string; connection: string; type: string;
  open?: () => Promise<unknown>; onmidimessage: ((e: { data: Uint8Array; timeStamp: number }) => void) | null; send?: (d: number[], at?: number) => void };
type Access = { inputs: Map<string, WebInput>; outputs: Map<string, WebInput>; onstatechange: ((e: unknown) => void) | null; sysexEnabled?: boolean };

export class WebMidi implements Source {
  onmessage: (m: Message) => void = () => {};
  onchange: () => void = () => {};
  private access: Access | null = null;
  private busy = new Set<string>();
  private opened = new Set<string>();

  constructor(private nav: { requestMIDIAccess?: (o: { sysex: boolean }) => Promise<unknown> } = typeof navigator !== "undefined" ? (navigator as never) : {},
    private secure = typeof isSecureContext === "undefined" ? true : isSecureContext) {}

  async start(): Promise<{ status: Status; sysex: boolean; detail?: string }> {
    if (!this.nav.requestMIDIAccess) return { status: this.secure ? "unsupported" : "insecure", sysex: false };
    let sysex = true, detail: string | undefined;
    try {
      this.access = (await this.nav.requestMIDIAccess({ sysex: true })) as Access;
    } catch (e) {
      // without system exclusive (no identity requests), which some say yes to
      detail = (e as Error)?.message;
      sysex = false;
      try { this.access = (await this.nav.requestMIDIAccess({ sysex: false })) as Access; } catch (again) {
        const name = (again as Error)?.name;
        return { status: name === "SecurityError" || name === "NotAllowedError" ? "refused" : "error", sysex: false, detail: (again as Error)?.message ?? detail };
      }
    }
    this.access.onstatechange = () => { this.wire(); this.onchange(); };
    this.wire();
    return { status: "ready", sysex, detail };
  }

  /** Every input listened to; each opened, and one that will not open is busy. */
  private wire() {
    if (!this.access) return;
    for (const input of this.access.inputs.values()) {
      if (input.onmidimessage === null || !this.opened.has(input.id)) {
        this.opened.add(input.id);
        input.onmidimessage = (e) => this.onmessage(parse(e.data, e.timeStamp, input.id));
        input.open?.().then(() => { if (this.busy.delete(input.id)) this.onchange(); }).catch(() => { this.busy.add(input.id); this.onchange(); });
      }
      if (input.state === "disconnected") this.opened.delete(input.id);
    }
  }

  ports(): Port[] {
    if (!this.access) return [];
    const one = (p: WebInput, kind: "input" | "output"): Port => ({
      id: p.id, name: p.name ?? "MIDI device", manufacturer: p.manufacturer ?? "", kind, connected: p.state === "connected", busy: this.busy.has(p.id),
    });
    return [...[...this.access.inputs.values()].map((p) => one(p, "input")), ...[...this.access.outputs.values()].map((p) => one(p, "output"))];
  }

  send(port: string, data: number[], at?: number): boolean {
    const out = this.access?.outputs.get(port);
    if (!out?.send) return false;
    try { if (at === undefined) out.send(data); else out.send(data, at); return true; } catch { return false; }
  }
}

// ------------------------------------------------------------- the hub

type Listener = () => void;

/** Left on the device while MIDI is being asked for.  Still there at the next
 *  start: the app ended while it asked. */
const ASKING = "sheeets.midi.asking";
const store = (): Storage | null => { try { return typeof localStorage === "undefined" ? null : localStorage; } catch { return null; } };

/** The app's MIDI: one source, its ports, the last messages (for the monitor)
 *  and who wants to hear of them. */
export class Hub {
  status: Status = "idle";
  sysex = false;
  detail = "";
  ports: Port[] = [];
  /** The last messages, newest last (the monitor). */
  log: Message[] = [];
  identities = new Map<string, Identity>();
  private hearers = new Set<(m: Message) => void>();
  private watchers = new Set<Listener>();
  private source: Source | null = null;

  constructor(private make: () => Source = () => new WebMidi()) {}

  /** Ask for MIDI, once (a second call while ready changes nothing). */
  async start(): Promise<Status> {
    if (this.status === "ready" || this.status === "asking") return this.status;
    this.status = "asking";
    this.told();
    const source = (this.source = this.make());
    source.onmessage = (m) => this.heard(m);
    source.onchange = () => { this.ports = source.ports(); this.told(); };
    try { store()?.setItem(ASKING, "1"); } catch { /* a full store */ }
    const { status, sysex, detail } = await source.start();
    store()?.removeItem(ASKING);
    this.status = status;
    this.sysex = sysex;
    this.detail = detail ?? "";
    this.ports = source.ports();
    this.told();
    return status;
  }

  /** Asked for by a screen as it opens, not by a press.  Not where the app
   *  ended the last time it asked: such a screen could then never be opened
   *  again (Edit on the owner's tablet, 2026-12-22).  A press still asks. */
  async startAgain(): Promise<Status> {
    if (this.status === "idle" && store()?.getItem(ASKING)) return this.status;
    return this.start();
  }

  /** Every message, as it comes; returns how to stop. */
  hear(f: (m: Message) => void): () => void { this.hearers.add(f); return () => this.hearers.delete(f); }
  /** Any change of status, ports or log; returns how to stop. */
  watch(f: Listener): () => void { this.watchers.add(f); return () => this.watchers.delete(f); }

  send(port: string, data: number[], at?: number): boolean { return !!this.source?.send(port, data, at); }

  /** An output by its name (ids change between visits), plugged in. */
  outputNamed(name: string | null): Port | null {
    return name === null ? null : this.ports.find((p) => p.kind === "output" && p.connected && p.name === name) ?? null;
  }

  /** Ask every output for its identity (the replies come in as system exclusive). */
  askIdentity(): number {
    let asked = 0;
    for (const p of this.ports) if (p.kind === "output" && p.connected && this.send(p.id, IDENTITY_REQUEST)) asked++;
    return asked;
  }

  clear() { this.log = []; this.told(); }

  /** The input's name, for a message's port. */
  nameOf(port: string): string { return this.ports.find((p) => p.id === port)?.name ?? port; }

  private heard(m: Message) {
    if (m.kind === "clock") return;               // 24 a beat: nothing to show or play
    if (m.kind === "sysex") { const id = identityOf(m.data); if (id) this.identities.set(m.port, id); }
    this.log.push(m);
    if (this.log.length > 200) this.log.splice(0, this.log.length - 200);
    for (const f of this.hearers) f(m);
    this.told();
  }

  private pending = false;
  private told() {
    // many messages a frame are one change for a screen
    if (this.pending) return;
    this.pending = true;
    const go = () => { this.pending = false; for (const f of this.watchers) f(); };
    if (typeof requestAnimationFrame === "function") requestAnimationFrame(go); else queueMicrotask(go);
  }
}

/** The one hub of the app. */
export const midi = new Hub();

/** What to say about a status that is not "ready", in words for the screen. */
export function saying(status: Status, shell: boolean): string {
  switch (status) {
    case "unsupported": return shell ? "This app cannot reach MIDI devices on this system yet." : "This browser cannot reach MIDI devices. Chrome and Edge can.";
    case "insecure": return "MIDI devices can only be reached over a secure connection (https).";
    case "refused": return "MIDI devices were not allowed. Allow them in the browser's site settings and try again.";
    case "error": return "MIDI devices could not be reached.";
    default: return "";
  }
}
