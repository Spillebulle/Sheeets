import { describe, expect, it, vi } from "vitest";

vi.mock("./samples", async (original) => ({ ...(await original<typeof import("./samples")>()), have: () => ({ numberOfChannels: 1, length: 48000, sampleRate: 48000 }) }));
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
