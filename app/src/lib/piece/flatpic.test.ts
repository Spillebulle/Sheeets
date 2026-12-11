import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flatPicture, resetPictures, SILENCE_MS } from "./flatpic";

// A worker that answers only when the test says so.
class FakeWorker {
  static last: FakeWorker;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onerror: ((e: Event) => void) | null = null;
  asked: { id: number }[] = [];
  terminated = false;
  constructor() { FakeWorker.last = this; }
  postMessage(m: { id: number }) { this.asked.push(m); }
  terminate() { this.terminated = true; }
  answer(data: object) { this.onmessage?.({ data } as MessageEvent); }
}

beforeEach(() => {
  vi.stubGlobal("Worker", FakeWorker);
  vi.stubGlobal("OffscreenCanvas", class {});
  vi.stubGlobal("ImageBitmap", class {});
  resetPictures();
});
afterEach(() => { resetPictures(); vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("a page's picture asked of the worker", () => {
  it("is answered with nothing when the worker refuses the page, so the old way draws it", async () => {
    // 0.7.4: measuring the refusal threw (a User Timing measure with `detail` alone is a
    // TypeError) before the page was answered, and a refused page stayed blank in Play.
    const asked = flatPicture("<svg/>", 10, 10)!;
    const w = FakeWorker.last;
    w.answer({ id: w.asked[0].id, refused: "<tspan xml:space>" });
    await expect(asked).resolves.toBeNull();
  });

  it("is answered even where measuring throws", async () => {
    vi.spyOn(performance, "measure").mockImplementation(() => { throw new TypeError("no"); });
    const asked = flatPicture("<svg/>", 10, 10)!;
    const w = FakeWorker.last;
    const bitmap = {};
    w.answer({ id: w.asked[0].id, bitmap, ms: 12 });
    await expect(asked).resolves.toBe(bitmap);
  });

  it("gives up on a worker that stays silent, and draws every waiting page the old way after", async () => {
    vi.useFakeTimers();
    const one = flatPicture("<svg/>", 10, 10)!;
    const two = flatPicture("<svg/>", 10, 10)!;
    const w = FakeWorker.last;
    vi.advanceTimersByTime(SILENCE_MS + 1);
    await expect(one).resolves.toBeNull();
    await expect(two).resolves.toBeNull();
    expect(w.terminated).toBe(true);
    expect(flatPicture("<svg/>", 10, 10)).toBeNull();
  });

  it("starts the clock again with each answer, so a long queue is not cut off", async () => {
    vi.useFakeTimers();
    const one = flatPicture("<svg/>", 10, 10)!;
    const two = flatPicture("<svg/>", 10, 10)!;
    const w = FakeWorker.last;
    vi.advanceTimersByTime(SILENCE_MS - 100);
    w.answer({ id: w.asked[0].id, bitmap: {}, ms: 1 });
    vi.advanceTimersByTime(SILENCE_MS - 100);
    const bitmap = {};
    w.answer({ id: w.asked[1].id, bitmap, ms: 1 });
    await expect(one).resolves.not.toBeNull();
    await expect(two).resolves.toBe(bitmap);
    expect(w.terminated).toBe(false);
  });
});
