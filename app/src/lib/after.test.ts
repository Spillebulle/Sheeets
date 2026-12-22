// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { afterFrame } from "./after.svelte";

describe("what follows a press a frame later", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it("runs once the next frame is drawn, not in it", () => {
    const work = vi.fn();
    let frame = false;
    requestAnimationFrame(() => { frame = true; expect(work).not.toHaveBeenCalled(); });
    afterFrame(work);
    expect(work).not.toHaveBeenCalled();
    vi.advanceTimersByTime(40);
    expect(frame).toBe(true);
    expect(work).toHaveBeenCalledTimes(1);
  });

  it("called off, never runs", () => {
    const work = vi.fn();
    afterFrame(work)();
    vi.advanceTimersByTime(100);
    expect(work).not.toHaveBeenCalled();
  });
});
