import { expect, test } from "vitest";
import { Pace } from "./pace";

test("a flick is fast, reading down the list is not", () => {
  const flick = new Pace(), slow = new Pace();
  for (let k = 0; k < 5; k++) { flick.at(k * 290, k * 22); slow.at(k * 20, k * 22); }
  expect(flick.fast(90)).toBe(true);
  expect(slow.fast(90)).toBe(false);
});
test("a flick that has stopped is over, though no event says so", () => {
  const pace = new Pace();
  pace.at(0, 0); pace.at(290, 22);
  expect(pace.fast(30)).toBe(true);
  expect(pace.fast(110)).toBe(false);
});
test("one leap (the place put back, a row gone to) is no flick", () => {
  const pace = new Pace();
  pace.at(5000, 1000);
  expect(pace.fast(1001)).toBe(false);
});
