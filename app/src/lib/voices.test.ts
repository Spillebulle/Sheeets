import { describe, expect, it, vi } from "vitest";

// every clip decoded (`samples.placeOf`), unless a test says not yet; then decoded when asked (`whenPlaced`)
const decoded = { now: true, asked: 0 };
vi.mock("./samples", async (original) => ({ ...(await original<typeof import("./samples")>()),
  placeOf: () => (decoded.now ? { buffer: { numberOfChannels: 1, length: 48000 * 6, sampleRate: 48000 }, at: 0, length: 5.1 } : null),
  whenPlaced: async () => { decoded.asked++; await Promise.resolve(); decoded.now = true; return true; } }));
const { Voices } = await import("./voices");
import type { Recordings } from "./samples";

/** A context whose nodes record what is done to their gain. */
function context() {
  const calls: string[] = [];
  let n = 0;
  const param = (id: string) => new Proxy({ value: 1 } as Record<string, unknown>, { get: (t, p) => p in t ? t[p as string] : (...a: unknown[]) => { calls.push(`${id}.${String(p)}(${a.join(",")})`); } });
  const node = (kind: string) => {
    const id = `${kind}${n++}`;
    return { id, gain: param(id), playbackRate: param(id), detune: param(id), pan: param(id), connect: (to: unknown) => to, disconnect() {}, start() {}, stop() {}, buffer: null, onended: null };
  };
  return { calls, c: { currentTime: 0, sampleRate: 48000, createGain: () => node("g"), createBufferSource: () => node("src"), createStereoPanner: () => node("pan") } };
}

const all: Recordings = { like: {}, sounds: { crotales: { sum: "x", release: 0.8, ring: 4, clips: [[0, 5, 64, 0, 84, 1], [5.1, 5, 64, 0, 86, 1]] } } };

describe("a struck note struck again", () => {
  it("stops its ringing voice, and only that note's", () => {
    const { c, calls } = context();
    const voices = new Voices(c as unknown as BaseAudioContext, {} as AudioBuffer, () => ({}) as AudioNode, () => all);
    voices.press("crotales", 0, 84, 100, 0);
    voices.press("crotales", 0.1, 86, 100, 0);
    const first = voices.list[0], other = voices.list[1];
    expect(calls.filter((x) => x.startsWith(`${(first.level as unknown as { id: string }).id}.setTargetAtTime`))).toEqual([]);
    voices.press("crotales", 0.5, 84, 100, 0);
    // the first 84 goes, in 60 ms; the 86 rings on
    expect(calls).toContain(`${(first.level as unknown as { id: string }).id}.setTargetAtTime(0,0.5,0.02)`);
    expect(calls.some((x) => x.startsWith(`${(other.level as unknown as { id: string }).id}.setTargetAtTime`))).toBe(false);
  });
  it("in score playback too: two written 84s do not ring over each other", () => {
    const { c, calls } = context();
    const voices = new Voices(c as unknown as BaseAudioContext, {} as AudioBuffer, () => ({}) as AudioNode, () => all);
    voices.tone("crotales", 0, 1, 84, 80, 0);
    const first = voices.list[0];
    voices.tone("crotales", 0.5, 1, 84, 80, 0);
    expect(calls).toContain(`${(first.level as unknown as { id: string }).id}.setTargetAtTime(0,0.5,0.02)`);
  });
});

describe("takes of one stroke", () => {
  // the owner, 2026-12-22: "Fully random" -- any take each stroke, the same twice running too
  const takes: Recordings = { like: {}, sounds: { snare: { sum: "x", release: 0.1, clips: [[0, 1, 64, 0, null, 1], [1.1, 1, 64, 0, null, 1], [2.2, 1, 64, 0, null, 1]] } } };
  it("are chosen by the random source, not in turn", () => {
    const { c } = context();
    const voices = new Voices(c as unknown as BaseAudioContext, {} as AudioBuffer, () => ({}) as AudioNode, () => takes);
    voices.random = () => 0.5;
    const of = takes.sounds.snare.clips;
    expect(voices.take(of)).toBe(of[1]);
    voices.random = () => 0;
    expect([voices.take(of), voices.take(of), voices.take(of)]).toEqual([of[0], of[0], of[0]]);
    voices.random = () => 0.9999999;
    expect(voices.take(of)).toBe(of[2]);
    expect(voices.take([of[0]])).toBe(of[0]);
  });
  it("come up about as often as each other, with repeats, from Math.random by default", () => {
    let seed = 99;
    const spy = vi.spyOn(Math, "random").mockImplementation(() => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648));
    const { c } = context();
    const voices = new Voices(c as unknown as BaseAudioContext, {} as AudioBuffer, () => ({}) as AudioNode, () => takes);
    const of = takes.sounds.snare.clips, got = Array.from({ length: 600 }, () => of.indexOf(voices.take(of)));
    spy.mockRestore();
    for (const k of [0, 1, 2]) expect(got.filter((g) => g === k).length).toBeGreaterThan(160);
    expect(got.some((g, k) => k > 0 && g === got[k - 1])).toBe(true);
    // not a strict turn: some take follows itself and some step goes backwards
    expect(got.some((g, k) => k > 0 && g === (got[k - 1] + 2) % 3)).toBe(true);
  });
});

describe("a recording not decoded yet", () => {
  // the owner, 2026-12-23: "I never want to hear the wrong sound"
  it("plays nothing in its place in a piece, neither another recording nor a stand-in", () => {
    const { c } = context();
    const voices = new Voices(c as unknown as BaseAudioContext, {} as AudioBuffer, () => ({}) as AudioNode, () => all);
    decoded.now = false;
    expect(voices.tone("crotales", 0, 1, 84, 80, 0)).toBeNull();
    expect(voices.list).toEqual([]);           // and no oscillator: the context here has none to make
    decoded.now = true;
  });
  it("live, sounds its own recording as soon as its part is decoded, and a key let go before then still sounds", async () => {
    const { c } = context();
    const voices = new Voices(c as unknown as BaseAudioContext, {} as AudioBuffer, () => ({}) as AudioNode, () => all);
    decoded.now = false;
    const pressed = voices.press("crotales", 0, 84, 100, 0);
    expect(voices.list).toEqual([]);
    pressed.release(0.01);
    await new Promise((r) => setTimeout(r, 0));
    expect(decoded.asked).toBe(1);
    expect(voices.list.length).toBe(1);
    expect(voices.list[0].note).toBe(84);
  });
});
