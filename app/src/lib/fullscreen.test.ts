// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { steady } from "./fullscreen";

describe("the screen settling after going full screen", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("is settled as soon as the stand has the whole screen", async () => {
    // On the owner's tablet the stand had all 800 x 1280 45 ms after going
    // full screen, and three more steady looks were 130 ms of every open.
    let size = { width: 800, height: 1181 };
    setTimeout(() => { size = { width: 800, height: 1280 }; }, 45);
    let done = false;
    void steady(() => size, { width: 800, height: 1280 }).then(() => { done = true; });
    await vi.advanceTimersByTimeAsync(60);
    expect(done).toBe(true);
  });

  it("otherwise waits until the size has stayed the same for 120 ms", async () => {
    const size = { width: 800, height: 1181 };
    let done = false;
    void steady(() => size).then(() => { done = true; });
    await vi.advanceTimersByTimeAsync(100);
    expect(done).toBe(false);
    await vi.advanceTimersByTimeAsync(40);
    expect(done).toBe(true);
  });
});
