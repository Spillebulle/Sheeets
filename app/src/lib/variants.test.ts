import { describe, expect, it } from "vitest";
import { AS_RECORDED, anyForScore, changeOf, forScore, fresh, layerName, layersLeft, levelOf, loadKept, pitchOffset, saveKept, shapingOf, tidy } from "./variants";

const memory = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) }; };

describe("variants", () => {
  it("a variant as recorded changes nothing a part plays", () => {
    const v = fresh("marimba", "Marimba", []);
    expect(pitchOffset(v)).toBe(0);
    expect(levelOf(v, 64)).toBe(64);
    expect(shapingOf(v)).toBeNull();
    const c = changeOf(v, "marimba");
    expect([c.gain, c.pan, c.pitchBy, c.room, c.shaping]).toEqual([1, 0, 0, AS_RECORDED.room, null]);
  });

  it("an A of 442 raises every pitch by about eight cents, and a transpose and a tuning add to it", () => {
    expect(pitchOffset({ transpose: 0, tune: 0, a4: 442 })).toBeCloseTo(0.0785, 3);
    expect(pitchOffset({ transpose: -12, tune: 50, a4: 440 })).toBeCloseTo(-11.5, 6);
  });

  it("figures read back are kept in their limits, and a name never empty", () => {
    const v = tidy({ id: "a", base: "x", name: "  ", volume: 99, pan: -5, a4: 300, transpose: 3.6, curve: "weird" as never, release: 99, muted: [5, 5, 300, 1] });
    expect(v).toMatchObject({ name: "Variant", volume: 12, pan: -1, a4: 415, transpose: 4, curve: "normal", release: 8, muted: [1, 5] });
  });

  it("muting every layer leaves them all, so an instrument is never silenced by it", () => {
    expect([...layersLeft([30, 90], [30, 90])]).toEqual([30, 90]);
    expect([...layersLeft([30, 90], [30])]).toEqual([90]);
  });

  it("layers are named by where they stand among the others", () => {
    expect(layerName(30, [30, 90])).toBe("Soft (30)");
    expect(layerName(90, [30, 60, 90])).toBe("Loud (90)");
    expect(layerName(50, [10, 30, 50, 70])).toBe("Layer 3 of 4 (50)");
  });

  it("a new variant takes a name not already taken", () => {
    const one = fresh("piano", "Piano", [], "1"), two = fresh("piano", "Piano", [one], "2");
    expect([one.name, two.name]).toEqual(["Piano, my own", "Piano, my own 2"]);
  });

  it("what is kept survives a round trip, and a choice pointing at a variant that is gone is dropped", () => {
    const store = memory(), v = fresh("marimba", "Marimba", [], "v1");
    saveKept({ list: [v], live: { marimba: "v1", piano: "gone" }, score: { marimba: "v:v1", vibraphone: "v:gone", kit: "i:imp:s/0" } }, store);
    const back = loadKept(store);
    expect(back.list[0]).toEqual(v);
    expect(back.live).toEqual({ marimba: "v1" });
    expect(back.score).toEqual({ marimba: "v:v1", kit: "i:imp:s/0" });
    expect(forScore(back, "marimba")?.variant?.id).toBe("v1");
    expect(forScore(back, "kit")).toEqual({ variant: null, base: "imp:s/0" });
    expect(anyForScore(store)).toBe(true);
    saveKept({ list: [], live: {}, score: {} }, store);
    expect(anyForScore(store)).toBe(false);
  });

  it("a shaping is made only where a variant changes a start, an end or the layers", () => {
    const v = { ...fresh("violins", "Violins", []), attack: 0.4 };
    expect(shapingOf(v)).toEqual({ attack: 0.4, decay: 0.3, sustain: 1, release: null, muted: [] });
  });
});
