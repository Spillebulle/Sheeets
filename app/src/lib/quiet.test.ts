// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { inSlices, pictureMaking, picturesMaking, whenQuiet } from "./quiet";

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
    vi.advanceTimersByTime(500); dispatchEvent(new Event("pointerdown")); dispatchEvent(new Event("pointerup"));
    vi.advanceTimersByTime(900); dispatchEvent(new Event("wheel"));
    vi.advanceTimersByTime(900);
    expect(work).not.toHaveBeenCalled();
    vi.advanceTimersByTime(120);
    expect(work).toHaveBeenCalledTimes(1);
  });

  it("waits while a picture of a page is being made, and runs once it is done", () => {
    const work = vi.fn(), done = pictureMaking();
    whenQuiet(work, 300, 400);
    vi.advanceTimersByTime(2000);
    expect(work).not.toHaveBeenCalled();
    done(); done();   // (twice counts once)
    expect(picturesMaking()).toBe(0);
    vi.advanceTimersByTime(60);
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

describe("work behind Play in slices that give way", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  /** Steps counted as they run. */
  function counted(n: number) {
    const ran: number[] = [];
    const steps = (function* () { for (let k = 0; k < n; k++) { ran.push(k); yield; } })();
    return { ran, steps };
  }

  it("does one step a task where a step takes the whole budget, and one such task a frame", () => {
    const { ran, steps } = counted(5);
    inSlices(steps, { quiet: 0, budget: 0 });
    expect(ran).toEqual([]);                      // (nothing in the task that asked for it)
    vi.advanceTimersToNextTimer();
    expect(ran).toEqual([0]);
    vi.advanceTimersToNextTimer();                // (the next frame: nothing yet)
    expect(ran).toEqual([0]);
    vi.advanceTimersToNextTimer();                // (the task after it)
    expect(ran).toEqual([0, 1]);
    vi.runAllTimers();
    expect(ran).toEqual([0, 1, 2, 3, 4]);
  });

  it("a press holds the next slice back until nothing has been pressed for the quiet time", () => {
    const { ran, steps } = counted(3);
    inSlices(steps, { quiet: 400, budget: 0 });
    vi.advanceTimersToNextTimer();
    expect(ran).toEqual([0]);
    dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
    vi.advanceTimersByTime(350);
    expect(ran).toEqual([0]);
    vi.advanceTimersByTime(100);
    expect(ran.length).toBeGreaterThan(1);
  });

  it("waits while a picture of a page is being made: the turn's own work goes first", () => {
    const { ran, steps } = counted(2);
    const done = pictureMaking();
    inSlices(steps, { quiet: 0, budget: 0 });
    vi.advanceTimersByTime(1000);
    expect(ran).toEqual([]);
    done();
    vi.advanceTimersByTime(60);
    expect(ran.length).toBeGreaterThan(0);
  });

  it("work that comes into sight waits for neither the press that brought it nor another page's picture", () => {
    const { ran, steps } = counted(3);
    let seen = false;
    const made = pictureMaking();
    inSlices(steps, { quiet: () => (seen ? -1 : 400), budget: 0 });
    vi.advanceTimersByTime(1000);
    expect(ran).toEqual([]);
    dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
    seen = true;
    vi.advanceTimersByTime(200);
    expect(ran).toEqual([0, 1, 2]);
    made();
  });

  it("nothing is begun while a finger is down, whatever the work is for; one never lifted is forgotten", () => {
    const { ran, steps } = counted(2);
    const work = vi.fn();
    dispatchEvent(Object.assign(new Event("pointerdown"), { pointerId: 7 }));
    inSlices(steps, { quiet: -1, budget: 0 });
    whenQuiet(work, 0, 100);
    vi.advanceTimersByTime(1000);
    expect(ran).toEqual([]);
    expect(work).not.toHaveBeenCalled();
    dispatchEvent(Object.assign(new Event("pointerup"), { pointerId: 7 }));
    vi.advanceTimersByTime(200);
    expect(ran).toEqual([0, 1]);
    expect(work).toHaveBeenCalledTimes(1);
    const more = counted(1);
    dispatchEvent(Object.assign(new Event("pointerdown"), { pointerId: 8 }));
    inSlices(more.steps, { quiet: -1, budget: 0 });
    vi.advanceTimersByTime(4000);
    expect(more.ran).toEqual([0]);
    dispatchEvent(Object.assign(new Event("pointerup"), { pointerId: 8 }));
  });

  it("finished, every step left runs at once; it is then done", async () => {
    const { ran, steps } = counted(4);
    const run = inSlices(steps, { quiet: 0, budget: 0 });
    vi.advanceTimersToNextTimer();
    run.finish();
    expect(ran).toEqual([0, 1, 2, 3]);
    await expect(run.done).resolves.toBe(true);
  });

  it("stopped, no step runs after it, and it says it did not run to the end", async () => {
    const { ran, steps } = counted(4);
    const run = inSlices(steps, { quiet: 0, budget: 0 });
    vi.advanceTimersToNextTimer();
    run.stop();
    vi.runAllTimers();
    expect(ran).toEqual([0]);
    await expect(run.done).resolves.toBe(false);
  });
});
