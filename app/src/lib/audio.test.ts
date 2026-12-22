import { afterEach, describe, expect, it, vi } from "vitest";
import { forgetContext, LIMIT, overall, rounded, sharedContext } from "./audio";

// The context's one way out (`NOTES.md`, "The way out, shared", 2026-12-22):
// live keys, score playback and the metronome through one volume, one limiter
// and one rounded edge, so that playing along with playback cannot sum two
// limited outputs past full scale (+3.0 dBFS measured with two).

function fake() {
  const made: { kind: string; to: unknown[]; set: Record<string, unknown> }[] = [];
  const node = (kind: string) => {
    const one = { kind, to: [] as unknown[], set: {} as Record<string, unknown> };
    made.push(one);
    const param = (name: string) => ({ set value(v: unknown) { one.set[name] = v; }, setTargetAtTime() {} });
    return Object.assign(one, { gain: param("gain"), threshold: param("threshold"), knee: param("knee"), ratio: param("ratio"), attack: param("attack"),
      release: param("release"), connect(to: unknown) { one.to.push(to); return to; } });
  };
  return { made, c: { destination: { kind: "out" }, currentTime: 0, createGain: () => node("gain"), createDynamicsCompressor: () => node("limit"), createWaveShaper: () => node("edge") } };
}

describe("the way out", () => {
  afterEach(() => { forgetContext(); vi.unstubAllGlobals(); });
  it("is one for a context, whoever asks: volume, then the limiter, then the rounded edge", () => {
    const { c, made } = fake();
    vi.stubGlobal("AudioContext", function () { return c; });
    const shared = sharedContext() as unknown as BaseAudioContext;
    const first = overall(shared);
    expect(overall(shared)).toBe(first);
    expect(made.map((m) => m.kind)).toEqual(["gain", "limit", "edge"]);
    const [volume, limit, edge] = made;
    expect(volume.to).toEqual([limit]);
    expect(limit.to).toEqual([edge]);
    expect(edge.to).toEqual([c.destination]);
    expect(limit.set).toEqual({ threshold: LIMIT.threshold, knee: LIMIT.knee, ratio: LIMIT.ratio, attack: LIMIT.attack, release: LIMIT.release });
    expect((edge as unknown as { oversample: string }).oversample).toBe("2x");
    expect((edge as unknown as { curve: Float32Array }).curve.length).toBe(4097);
  });
  it("is a rendering's own, at full volume", () => {
    const { c, made } = fake();
    overall(c as unknown as BaseAudioContext);
    expect(made[0].set.gain).toBe(1);
  });
  it("rounds off what gets past the limiter under full scale, and leaves the rest straight", () => {
    const curve = rounded(4097);
    const at = (x: number) => curve[Math.round(((x + 1) / 2) * 4096)];
    expect(at(0.5)).toBeCloseTo(0.5, 3);
    expect(at(LIMIT.edge)).toBeCloseTo(LIMIT.edge, 3);
    expect(at(1)).toBeLessThan(1);
    expect(at(-1)).toBeGreaterThan(-1);
    for (let k = 1; k < curve.length; k++) expect(curve[k]).toBeGreaterThanOrEqual(curve[k - 1]);
  });
});
