// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { whenQuiet } from "./quiet";

describe("work run when the person has stopped pressing", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it("runs once, as soon as it may, where nothing is pressed", () => {
    const work = vi.fn();
    whenQuiet(work, 1500, 1000);
    vi.advanceTimersByTime(1499);
    expect(work).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(work).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(10_000);
    expect(work).toHaveBeenCalledTimes(1);
  });

  it("waits while pages are turned every 450 ms, and runs a second after the last", () => {
    const work = vi.fn();
    whenQuiet(work, 1500, 1000);
    for (let k = 0; k < 10; k++) { vi.advanceTimersByTime(450); dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" })); }
    expect(work).not.toHaveBeenCalled();
    vi.advanceTimersByTime(990);
    expect(work).not.toHaveBeenCalled();
    vi.advanceTimersByTime(30);
    expect(work).toHaveBeenCalledTimes(1);
  });

  it("a touch or a wheel counts as a press", () => {
    const work = vi.fn();
    whenQuiet(work, 600, 1000);
    vi.advanceTimersByTime(500); dispatchEvent(new Event("pointerdown"));
    vi.advanceTimersByTime(900); dispatchEvent(new Event("wheel"));
    vi.advanceTimersByTime(900);
    expect(work).not.toHaveBeenCalled();
    vi.advanceTimersByTime(120);
    expect(work).toHaveBeenCalledTimes(1);
  });

  it("cancelled, it never runs and stops listening", () => {
    const work = vi.fn(), gone = vi.spyOn(window, "removeEventListener");
    const cancel = whenQuiet(work, 100, 100);
    cancel();
    vi.advanceTimersByTime(5000);
    expect(work).not.toHaveBeenCalled();
    expect(gone).toHaveBeenCalledTimes(3);
    gone.mockRestore();
  });
});
