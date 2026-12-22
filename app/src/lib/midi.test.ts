// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { described, hexOf, Hub, identityOf, parse, saying, WebMidi, type Source } from "./midi";

describe("MIDI messages", () => {
  it("reads a note on, and a note on at no velocity as a note off", () => {
    expect(parse([0x90, 60, 100], 5, "p")).toMatchObject({ kind: "on", channel: 1, a: 60, b: 100, time: 5, port: "p" });
    expect(parse([0x99, 38, 0], 5, "p")).toMatchObject({ kind: "off", channel: 10, a: 38 });
    expect(parse([0x80, 69, 70], 5, "p").kind).toBe("off");
  });
  it("reads a pitch bend as -1 to 1 with the middle at nothing", () => {
    expect(parse([0xe0, 0, 64], 0, "p").bend).toBe(0);
    expect(parse([0xe0, 127, 127], 0, "p").bend).toBe(1);
    expect(parse([0xe0, 0, 0], 0, "p").bend).toBe(-1);
  });
  it("reads controllers, programs and system exclusive", () => {
    expect(parse([0xb0, 64, 127], 0, "p")).toMatchObject({ kind: "cc", a: 64, b: 127 });
    expect(parse([0xc2, 4], 0, "p")).toMatchObject({ kind: "program", channel: 3, a: 4 });
    expect(parse([0xf0, 1, 2, 0xf7], 0, "p")).toMatchObject({ kind: "sysex", channel: 0 });
  });
  it("says a message in words for the monitor", () => {
    expect(described(parse([0x90, 60, 90], 0, "p"))).toBe("Note on C4 (60), velocity 90, channel 1");
    expect(described(parse([0xb0, 14, 3], 0, "p"))).toBe("Control 14 = 3, channel 1");
    expect(hexOf([0xf0, 0x7e, 0x7f])).toBe("F0 7E 7F");
  });
  it("reads the identity the owner's Komplete Kontrol M32 gave (2026-12-20)", () => {
    const reply = [0xf0, 0x7e, 0x7f, 0x06, 0x02, 0x00, 0x21, 0x09, 0x60, 0x18, 0x20, 0x00, 0x05, 0x04, 0x00, 0x00, 0xf7];
    expect(identityOf(reply)).toEqual({ manufacturer: [0, 0x21, 0x09], family: 0x60 | (0x18 << 7), model: 0x20, version: [5, 4, 0, 0] });
  });
  it("reads a one-byte maker's identity, and nothing from what is not one", () => {
    expect(identityOf([0xf0, 0x7e, 0x10, 0x06, 0x02, 0x41, 1, 0, 2, 0, 1, 2, 3, 4, 0xf7])?.manufacturer).toEqual([0x41]);
    expect(identityOf([0xf0, 0x7e, 0x10, 0x06, 0x01, 0xf7])).toBeNull();
    expect(identityOf([0x90, 1, 2])).toBeNull();
  });
});

const port = (id: string, name: string, extra: Record<string, unknown> = {}) => ({ id, name, manufacturer: "Maker", state: "connected", connection: "closed", type: "input",
  onmidimessage: null as null | ((e: { data: Uint8Array; timeStamp: number }) => void), open: async () => {}, ...extra });

describe("Web MIDI as a source", () => {
  it("says there is no MIDI where the browser has none, and why where it is not a secure page", async () => {
    expect((await new WebMidi({}, true).start()).status).toBe("unsupported");
    expect((await new WebMidi({}, false).start()).status).toBe("insecure");
  });
  it("asks without system exclusive when that is refused, and says refused when both are", async () => {
    const asked: boolean[] = [];
    const once = new WebMidi({ requestMIDIAccess: async (o) => { asked.push(o.sysex); if (o.sysex) throw new Error("no"); return { inputs: new Map(), outputs: new Map(), onstatechange: null }; } });
    expect(await once.start()).toMatchObject({ status: "ready", sysex: false });
    expect(asked).toEqual([true, false]);
    const never = new WebMidi({ requestMIDIAccess: async () => { throw Object.assign(new Error("denied"), { name: "NotAllowedError" }); } });
    expect((await never.start()).status).toBe("refused");
  });
  it("hears every input, and calls one that will not open busy", async () => {
    const free = port("a", "Keys"), held = port("b", "Held", { open: async () => { throw new Error("in use"); } });
    const src = new WebMidi({ requestMIDIAccess: async () => ({ inputs: new Map([["a", free], ["b", held]]), outputs: new Map(), onstatechange: null }) });
    const got: string[] = [];
    src.onmessage = (m) => got.push(`${m.port} ${m.kind}`);
    await src.start();
    await new Promise((r) => setTimeout(r, 0));
    free.onmidimessage!({ data: new Uint8Array([0x90, 60, 1]), timeStamp: 3 });
    expect(got).toEqual(["a on"]);
    expect(src.ports().map((p) => [p.name, p.busy])).toEqual([["Keys", false], ["Held", true]]);
  });
});

describe("the hub", () => {
  it("keeps the last messages, takes in identities and drops the clock", async () => {
    let send: (d: number[]) => void = () => {};
    const fake: Source = { onmessage: () => {}, onchange: () => {}, ports: () => [{ id: "o", name: "Out", manufacturer: "", kind: "output", connected: true, busy: false }],
      start: async () => ({ status: "ready", sysex: true }), send: (_p, d) => { send(d); return true; } };
    const hub = new Hub(() => fake), heard: string[] = [];
    hub.hear((m) => heard.push(m.kind));
    expect(await hub.start()).toBe("ready");
    send = () => fake.onmessage(parse([0xf0, 0x7e, 0x7f, 0x06, 0x02, 0x00, 0x21, 0x09, 0x60, 0x18, 0x20, 0x00, 5, 4, 0, 0, 0xf7], 1, "i"));
    expect(hub.askIdentity()).toBe(1);
    fake.onmessage(parse([0xf8], 2, "i"));
    expect(heard).toEqual(["sysex"]);
    expect(hub.identities.get("i")?.model).toBe(0x20);
    for (let k = 0; k < 250; k++) fake.onmessage(parse([0x90, 60, 1], k, "i"));
    expect(hub.log.length).toBe(200);
  });
  it("words each way MIDI can be missing", () => {
    expect(saying("unsupported", false)).toMatch(/browser/);
    expect(saying("unsupported", true)).toMatch(/app/);
    expect(saying("refused", false)).toMatch(/site settings/);
  });
});

describe("MIDI asked for as a screen opens", () => {
  // The owner's tablet, 2026-12-22: the app ended when MIDI was asked for, and Edit asked for it on every opening.
  const hub = (done: Promise<{ status: "ready"; sysex: boolean }>) => {
    let asked = 0;
    const one = new Hub(() => ({ onmessage() {}, onchange() {}, ports: () => [], send: () => true, start: () => { asked += 1; return done; } }) as unknown as Source);
    return { one, asked: () => asked };
  };
  const ready = Promise.resolve({ status: "ready" as const, sysex: true });

  it("is asked for again where it was answered the last time", async () => {
    localStorage.clear();
    await hub(ready).one.start();
    const next = hub(ready);
    expect(await next.one.startAgain()).toBe("ready");
    expect(next.asked()).toBe(1);
  });

  it("is not asked for where the app ended while asking, until it is pressed for", async () => {
    localStorage.clear();
    void hub(new Promise(() => {})).one.start();          // (and the app ends)
    const next = hub(ready);
    expect(await next.one.startAgain()).toBe("idle");
    expect(next.asked()).toBe(0);
    expect(await next.one.start()).toBe("ready");
    expect(await hub(ready).one.startAgain()).toBe("ready");
  });
});
