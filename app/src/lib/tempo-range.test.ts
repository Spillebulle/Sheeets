// The tempo played back can be set anywhere a metronome goes, not only to
// twice the tempo written: a piece opening at 54 stopped at 108 (the owner,
// 2026-12-07).
import { describe, expect, it } from "vitest";
import { rateWithin, TEMPO_RANGE } from "./player";

describe("how fast a piece may be played back", () => {
  it("a piece written at 54 can be played at 200, more than twice as fast", () => {
    expect(rateWithin(200 / 54, 54) * 54).toBeCloseTo(200);
  });
  it("is at most 400 and at least 10 beats a minute, whatever is written", () => {
    expect(rateWithin(100, 54) * 54).toBeCloseTo(TEMPO_RANGE[1]);
    expect(rateWithin(0.01, 54) * 54).toBeCloseTo(TEMPO_RANGE[0]);
    expect(rateWithin(100, 160) * 160).toBeCloseTo(400);
  });
  it("the same count is allowed where the music is written slow or fast", () => {
    expect(rateWithin(300 / 54, 54) * 54).toBeCloseTo(300);
    expect(rateWithin(300 / 160, 160) * 160).toBeCloseTo(300);
  });
  it("with no tempo written, a quarter to four times", () => {
    expect(rateWithin(10, null)).toBe(4);
    expect(rateWithin(0.1, null)).toBe(0.25);
  });
});
