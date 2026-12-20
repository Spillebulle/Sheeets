import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { AT, BUTTONS, changes, INPUT_REPORT, knobMoves, lightReport, LIGHTS, read, screenOut } from "./m32";
import { ascii, blank, fit, icon, ICONS, page, screenReports, text, TITLE_CHARS } from "./screen";
import { FakeLink } from "./link";
import { levelsFor, M32_CONTROLS, M32Driver, type HidAction } from "./driver";

/** Report 0x01's bytes after its id, as the keyboard lays them out. */
export function bytes(o: { pressed?: string[]; dial?: number; knobs?: number[] } = {}): number[] {
  const d = new Array(37).fill(0);
  for (const b of o.pressed ?? []) {
    const bit = BUTTONS.indexOf(b);
    if (bit < 0) throw new Error(b);
    d[AT.buttons + (bit >> 3)] |= 1 << (bit & 7);
  }
  (o.knobs ?? []).forEach((v, k) => { d[AT.knobs + 2 * k] = v & 0xff; d[AT.knobs + 2 * k + 1] = v >> 8; });
  d[AT.dial] = o.dial ?? 0;
  return d;
}
const u8 = (o: Parameters<typeof bytes>[0]) => Uint8Array.from(bytes(o));

describe("the M32's input report", () => {
  it("reads which buttons are down by their bits", () => {
    const r = read(u8({ pressed: ["play", "shift", "push"] }))!;
    expect([...r.pressed].sort()).toEqual(["play", "push", "shift"]);
  });

  it("is too short to read when the encoder's byte is missing", () => {
    expect(read(new Uint8Array(AT.dial))).toBeNull();
  });

  it("says a press, then a release, once each", () => {
    const a = read(u8({}))!, b = read(u8({ pressed: ["stop"] }))!, c = read(u8({}))!;
    expect(changes(a, b)).toEqual([{ kind: "press", button: "stop" }]);
    expect(changes(b, b)).toEqual([]);
    expect(changes(b, c)).toEqual([{ kind: "release", button: "stop" }]);
  });

  it("turns the encoder by the step of its position, round the end of the sixteen either way", () => {
    const at = (dial: number) => read(u8({ dial }))!;
    expect(changes(at(3), at(4))).toEqual([{ kind: "turn", steps: 1 }]);
    expect(changes(at(15), at(0))).toEqual([{ kind: "turn", steps: 1 }]);
    expect(changes(at(0), at(15))).toEqual([{ kind: "turn", steps: -1 }]);
    expect(changes(at(1), at(14))).toEqual([{ kind: "turn", steps: -3 }]);
  });

  it("does not take the encoder's first position for a turn", () => {
    expect(changes(null, read(u8({ dial: 9 }))!)).toEqual([]);
  });

  it("puts presses before a turn and releases after it, so Shift held for a turn counts", () => {
    const a = read(u8({ pressed: ["play"], dial: 1 }))!, b = read(u8({ pressed: ["shift"], dial: 2 }))!;
    expect(changes(a, b).map((e) => e.kind)).toEqual(["press", "turn", "release"]);
  });

  it("says when the octave buttons move the keys", () => {
    const a = read(u8({}))!, b = { ...read(u8({}))!, lowest: 0x29 };
    expect(changes(a, b)).toEqual([{ kind: "octave", lowest: 0x29 }]);
  });

  it("counts a knob in detents of eight, round the end of its thousand (kontrol-rs: 999 to 8 is one)", () => {
    const at = (v: number) => [v, 0, 0, 0, 0, 0, 0, 0];
    expect(knobMoves(at(999), at(7)).moves).toEqual([{ kind: "knob", knob: 1, steps: 1 }]);
    expect(knobMoves(at(16), at(0)).moves).toEqual([{ kind: "knob", knob: 1, steps: -2 }]);
  });

  it("steps a knob turned slowly, a few counts a report, and keeps the rest", () => {
    let anchor: number[] | null = null, last: number[] | null = null, steps = 0;
    for (let v = 500; v <= 524; v += 3) {
      const now = [0, 0, v, 0, 0, 0, 0, 0];
      const r = knobMoves(anchor, now, 8, last);
      anchor = r.anchor; last = now;
      for (const e of r.moves) if (e.kind === "knob") { expect(e.knob).toBe(3); steps += e.steps; }
    }
    expect(steps).toBe(3);   // 500 to 524 is 24 counts
  });

  it("takes a knob's first count, and a jump when the screen is taken, as where it is and not a turn", () => {
    expect(knobMoves(null, [400, 0, 0, 0, 0, 0, 0, 0]).moves).toEqual([]);
    const r = knobMoves([0, 0, 0, 0, 0, 0, 0, 0], [480, 0, 0, 0, 0, 0, 0, 0]);
    expect(r.moves).toEqual([]);
    expect(r.anchor[0]).toBe(480);
  });
});

describe("the owner's M32, as captured (2026-12-20)", () => {
  // Reports verbatim from the keyboard, one per line: the transport row, the
  // buttons left of the screen, the encoder turned and pushed.
  const reports = readFileSync(new URL("./m32-capture.txt", import.meta.url), "utf8").trim().split("\n")
    .map((l) => Uint8Array.from(l.split(" ").map((h) => parseInt(h, 16))));
  const events = (() => {
    let last = null as ReturnType<typeof read>;
    return reports.flatMap((r) => { expect(r[0]).toBe(INPUT_REPORT); expect(r.length).toBe(38); const now = read(r.slice(1))!; const e = changes(last, now); last = now; return e; });
  })();

  it("presses the buttons in the order they were pressed, each let go", () => {
    expect(events.filter((e) => e.kind === "press").map((e) => (e as { button: string }).button)).toEqual([
      "play", "record", "stop", "loop", "metro", "tempo", "undo", "quantize", "ideas", "scale", "arp",
      "up", "down", "left", "right", "down", "right", "right", "push",
    ]);
    expect(events.filter((e) => e.kind === "release").length).toBe(19);
  });

  it("turns the encoder twenty-four clicks one way and twenty-two the other", () => {
    const turns = events.flatMap((e) => (e.kind === "turn" ? [e.steps] : []));
    expect(turns.filter((s) => s > 0).reduce((a, b) => a + b, 0)).toBe(24);
    expect(turns.filter((s) => s < 0).reduce((a, b) => a + b, 0)).toBe(-22);
  });
});

describe("the M32's lights", () => {
  it("is one byte per light in button order, held to 0..127", () => {
    const r = lightReport({ shift: 200, play: 0x7c });
    expect(r.length).toBe(21);
    expect(r[LIGHTS.indexOf("shift")]).toBe(127);
    expect(r[LIGHTS.indexOf("play")]).toBe(0x7c);
  });
});

describe("the screen", () => {
  it("is two reports of two pages each, with the A-series header, inverted when asked", () => {
    const f = blank(); f[0] = 0x01; f[256] = 0x80;
    const [top, bottom] = screenReports(f, false);
    expect(Array.from(top.slice(0, 8))).toEqual([0, 0, 0, 0, 128, 0, 2, 0]);
    expect(Array.from(bottom.slice(0, 8))).toEqual([0, 0, 2, 0, 128, 0, 2, 0]);
    expect(top.length).toBe(264);
    expect(top[8]).toBe(0x01);
    expect(bottom[8]).toBe(0x80);
    expect(screenReports(f, true)[0][8]).toBe(0xfe);
    expect(screenOut(f).every((o) => o.id === 0xe0)).toBe(true);
  });

  it("draws a letter as the font has it", () => {
    const f = blank();
    text(f, 0, 0, "L");
    expect(ascii(f).split("\n").slice(0, 8).map((r) => r.slice(0, 6))).toEqual([
      "#.....", "#.....", "#.....", "#.....", "#.....", "#.....", "#####.", "......",
    ]);
  });

  it("lays out as the keyboard's own screen: a picture and a bold line over a plain one", () => {
    const rows = ascii(page({ icon: "piano", title: "Piano", line: "Vol Bright Room" })).split("\n");
    expect(rows.slice(0, 15).some((r) => r.slice(0, 15).includes("#"))).toBe(true);   // the picture, top left
    expect(rows[13].slice(18)).toContain("#");                  // two-high bold letters reach row 13
    expect(rows[16] + rows[17] + rows[18] + rows[19] + rows[20] + rows[21]).not.toContain("#");   // a gap
    expect(rows[22] + rows[28]).toContain("#");                 // the plain line
  });

  it("cuts a long name to fit beside its picture, and never draws past the edge", () => {
    const f = page({ icon: "sound", title: "A rather long instrument name" });
    expect(ascii(f).split("\n").every((r) => r.length === 128)).toBe(true);
    expect(TITLE_CHARS).toBe(12);
    expect(fit("A rather long instrument name", TITLE_CHARS)).toBe("A rather lo.");
  });

  it("draws every picture inside its 15 by 15, and none of them empty", () => {
    for (const name of ICONS) {
      const f = blank(); icon(f, 0, 0, name);
      const rows = ascii(f).split("\n");
      expect(rows.slice(15).join("")).not.toContain("#");
      expect(rows.every((r) => !r.slice(15).includes("#"))).toBe(true);
      expect(rows.slice(0, 15).join("").split("#").length - 1).toBeGreaterThan(20);
    }
  });

  it("writes a Norwegian letter, and an accented one as its letter", () => {
    const a = blank(), b = blank(), c = blank();
    text(a, 0, 0, "é"); text(b, 0, 0, "e"); text(c, 0, 0, "ø");
    expect(ascii(a)).toBe(ascii(b));
    expect(ascii(c)).not.toBe(ascii(blank()));
  });
});

describe("the driver", () => {
  const setup = (screen = false) => {
    const link = new FakeLink(), acts: HidAction[] = [];
    const d = new M32Driver(link, { act: (a) => acts.push(a), screen });
    return { link, acts, d };
  };
  const send = (link: FakeLink, o: Parameters<typeof bytes>[0]) => link.input([INPUT_REPORT, ...bytes(o)]);

  it("turns a press into its role, and Shift + Undo into Redo", () => {
    const { link, acts } = setup();
    send(link, {}); send(link, { pressed: ["play"] }); send(link, {});
    send(link, { pressed: ["shift"] }); send(link, { pressed: ["shift", "undo"] });
    expect(acts.map((a) => [a.role, a.down])).toEqual([["play", true], ["play", false], ["redo", true]]);
  });

  it("is plain Play under Shift, where nothing is bound to Shift + Play", () => {
    const { link, acts } = setup();
    send(link, {}); send(link, { pressed: ["shift"] }); send(link, { pressed: ["shift", "play"] });
    expect(acts[0].role).toBe("play");
  });

  it("turns the encoder into steps of its role", () => {
    const { link, acts } = setup();
    send(link, { dial: 5 }); send(link, { dial: 7 });
    expect(acts).toEqual([{ role: "navTurn", input: "hid turn", down: true, steps: 2 }]);
  });

  it("has the 4-D encoder's left on bit 22 and right on 23: the owner, \"left should go to family, right should go to instrument\"", () => {
    expect(BUTTONS[22]).toBe("left");
    expect(BUTTONS[23]).toBe("right");
  });

  it("passes a knob turned over USB on with its number and steps, and a knob touched and let go", () => {
    const { link, acts } = setup();
    send(link, { knobs: [0, 300] }); send(link, { knobs: [0, 316] }); send(link, { knobs: [0, 308] });
    send(link, { pressed: ["touch5"] }); send(link, {});
    expect(acts).toEqual([
      { role: null, input: "hid knob2", down: true, steps: 2, knob: 2 },
      { role: null, input: "hid knob2", down: true, steps: -1, knob: 2 },
      { role: null, input: "hid touch5", down: true, knob: 5, touch: true },
      { role: null, input: "hid touch5", down: false, knob: 5, touch: true },
    ]);
  });

  it("offers an unbound button for learning, with no role", () => {
    const { link, acts } = setup();
    send(link, {}); send(link, { pressed: ["scale"] });
    expect(acts[0]).toEqual({ role: null, input: "hid scale", down: true });
  });

  it("lights what does something dim and what is on bright, and sends the same lights once", async () => {
    const { link, d } = setup();
    await d.start();
    d.setState({ playing: true });
    d.setState({ playing: true });
    await Promise.resolve();
    const lights = link.sent.filter((s) => s.id === 0x80);
    expect(lights.length).toBe(2);
    const last = lights[1].data;
    expect(last[LIGHTS.indexOf("play")]).toBe(0x7e);
    expect(last[LIGHTS.indexOf("stop")]).toBe(0x10);
    expect(last[LIGHTS.indexOf("scale")]).toBe(0);
  });

  it("darkens Undo when there is nothing to undo", () => {
    const bound = new Map(M32_CONTROLS.map((c) => [c.in, c.role]));
    expect(levelsFor({ canUndo: false }, bound, false).undo).toBe(0);
    expect(levelsFor({ canRedo: true }, bound, true).undo).toBe(0x10);
  });

  it("lights Browser and Plug-in where their menus are, bright while one is open: the owner saw the top right buttons stay dark", () => {
    const bound = new Map(M32_CONTROLS.map((c) => [c.in, c.role]));
    expect(levelsFor({}, bound, false).browser).toBe(0);
    expect(levelsFor({ menus: true }, bound, false).browser).toBe(0x10);
    expect(levelsFor({ menus: true }, bound, false).plugin).toBe(0x10);
    expect(levelsFor({ menus: true, menu: "instruments" }, bound, false).browser).toBe(0x7e);
    expect(levelsFor({ menus: true, menu: "sound" }, bound, false).plugin).toBe(0x7e);
  });

  it("sends only the half of the screen that changed: a name scrolling is the top half alone", async () => {
    const { link, d } = setup(true);
    await d.start();
    d.show({ title: "Piano", line: "Keys", icon: "piano" });
    await new Promise((r) => setTimeout(r, 0));
    const before = link.sent.length;
    await new Promise((r) => setTimeout(r, 80));
    d.show({ title: "Organ", line: "Keys", icon: "piano" });
    await new Promise((r) => setTimeout(r, 80));
    const sent = link.sent.slice(before).filter((s) => s.id === 0xe0);
    expect(sent.length).toBe(1);
    expect(sent[0].data[2]).toBe(0);
    await d.stop();
  });

  it("scrolls a name too long for the screen after a rest, to its end, then starts again", async () => {
    const { link, d } = setup(true);
    const [rest, step] = [M32Driver.REST, M32Driver.STEP];
    M32Driver.REST = 30; M32Driver.STEP = 10;
    try {
      await d.start();
      d.show({ title: "Glockenspiel, glissando down", line: "Keys", icon: "bell" });
      await new Promise((r) => setTimeout(r, 5));
      const first = link.sent.filter((s) => s.id === 0xe0).length;
      await new Promise((r) => setTimeout(r, 600));
      const tops = link.sent.filter((s) => s.id === 0xe0 && s.data[2] === 0);
      expect(tops.length).toBeGreaterThan(first + 5);
      // the bottom line did not change, so it was written once only
      expect(link.sent.filter((s) => s.id === 0xe0 && s.data[2] === 2).length).toBe(1);
    } finally { M32Driver.REST = rest; M32Driver.STEP = step; await d.stop(); }
  });

  it("takes the screen in MIDI mode first, so the knobs keep sending, and gives it back on stop", async () => {
    const { link, d } = setup(true);
    await d.start();
    expect(link.sent.slice(0, 2).map((s) => [s.id, ...s.data])).toEqual([[0xa0, 0x07, 0x00], [0xa0, 0x03, 0x04]]);
    d.show({ title: "Piano", line: "Vol", icon: "piano" });
    await new Promise((r) => setTimeout(r, 0));
    expect(link.sent.filter((s) => s.id === 0xe0).length).toBe(2);
    await d.stop();
    expect(link.sent.slice(-2).map((s) => s.id)).toEqual([0x80, 0xa0]);
    expect(Array.from(link.sent.at(-1)!.data)).toEqual([0x07, 0x00]);
  });
});
