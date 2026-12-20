import { describe, expect, it } from "vitest";
import { audioTimeOf, calibrated, clickTimes, Kept, loadRecord, RECORD } from "./recorder";
import type { Message } from "./midi";

const on = (a: number, ms: number): Message => ({ kind: "on", a, b: 80, time: ms } as unknown as Message);
const off = (a: number, ms: number): Message => ({ kind: "off", a, b: 0, time: ms } as unknown as Message);

describe("the recorder's clock and click", () => {
  it("a key's stamp is put on the heard clock through the output timestamp", () => {
    const c = { currentTime: 10, getOutputTimestamp: () => ({ contextTime: 9.9, performanceTime: 5000 }) };
    expect(audioTimeOf(c as never, 5100)).toBeCloseTo(10.0);
  });
  it("without an output timestamp the device's delay is taken off", () => {
    const c = { currentTime: 10, outputLatency: 0.04, baseLatency: 0.01 };
    expect(audioTimeOf(c as never, 1000, 1000)).toBeCloseTo(9.95);
  });
  it("the delay is the middle miss of the taps, the first two clicks left out", () => {
    const clicks = [0, 0.6, 1.2, 1.8, 2.4, 3.0, 3.6];
    const taps = [0.1, 0.62, 1.23, 1.83, 2.42, 3.03, 3.63];
    expect(calibrated(clicks, taps)).toBe(30);
  });
  it("too few taps set no delay", () => {
    expect(calibrated([0, 0.6, 1.2, 1.8], [1.22, 1.83])).toBeNull();
  });
  it("the count-in clicks a bar before the take, its first beat marked", () => {
    const t = clickTimes([{ start: 0, seconds: 2, quarters: 4, beat: 1 } as never], 1);
    expect(t.map((c) => c.at)).toEqual([-2, -1.5, -1, -0.5, 0, 0.5, 1, 1.5]);
    expect(t.filter((c) => c.downbeat).length).toBe(2);
  });
  it("settings that cannot be read are the defaults", () => {
    expect(loadRecord({ getItem: () => "{nonsense" })).toEqual(RECORD);
  });
});

describe("keeping what was played", () => {
  it("the last stretch is what follows the last long gap, from 0 s", () => {
    const k = new Kept();
    [on(60, 0), off(60, 400), on(62, 10000), off(62, 10500), on(64, 11000), off(64, 11500)].forEach((m) => k.heard(m));
    const last = k.last(4);
    expect(last.map((p) => p.key)).toEqual([62, 64]);
    expect(last[0].on).toBe(0);
    expect(last[1].on).toBeCloseTo(1);
  });
  it("a key held down across the gap keeps the stretch together", () => {
    const k = new Kept();
    [on(60, 0), on(62, 1000), off(62, 1200), on(64, 7000), off(60, 7100), off(64, 7500)].forEach((m) => k.heard(m));
    expect(k.last(4).length).toBe(3);
  });
  it("five minutes of playing are kept, and finding the stretch stays quick", () => {
    const k = new Kept(5);
    for (let i = 0; i < 6000; i++) { k.heard(on(60 + (i % 12), i * 100)); k.heard(off(60 + (i % 12), i * 100 + 80)); }
    const t = performance.now();
    expect(k.last(4).length).toBeLessThanOrEqual(3001);
    expect(performance.now() - t).toBeLessThan(50);
  });
});
