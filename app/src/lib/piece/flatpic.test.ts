import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CRASHED, DRAWING, flatPicture, resetPictures, SILENCE_MS } from "./flatpic";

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

// The browser's storage, and the page's own events, as far as the worker's marks use them.
let stored: Map<string, string>;
let heard: Record<string, (() => void)[]>;
function browser(userAgent: string) {
  vi.stubGlobal("navigator", { userAgent });
}

beforeEach(() => {
  stored = new Map();
  heard = {};
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => stored.get(k) ?? null,
    setItem: (k: string, v: string) => { stored.set(k, String(v)); },
    removeItem: (k: string) => { stored.delete(k); },
  });
  vi.stubGlobal("addEventListener", (kind: string, f: () => void) => { (heard[kind] ??= []).push(f); });
  browser("Edg/160");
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

describe("a tab that died while the worker drew", () => {
  // Edge 160 killed the whole tab for a font in the worker (NOTES.md, "A tab killed by a font
  // in the worker"): no answer, error or timer saw it, and every opening of the piece died again.
  it("leaves a mark while pages are out with the worker, taken away when the last comes back", () => {
    const one = flatPicture("<svg/>", 10, 10)!, two = flatPicture("<svg/>", 10, 10)!;
    void one; void two;
    const w = FakeWorker.last;
    expect(stored.has(DRAWING)).toBe(true);
    w.answer({ id: w.asked[0].id, bitmap: {}, ms: 1 });
    expect(stored.has(DRAWING)).toBe(true);
    w.answer({ id: w.asked[1].id, refused: "no" });
    expect(stored.has(DRAWING)).toBe(false);
  });

  it("makes every page the old way once a tab is found to have died drawing, in that browser", () => {
    stored.set(DRAWING, "1");                                    // left by the tab that died
    expect(flatPicture("<svg/>", 10, 10)).toBeNull();
    expect(stored.get(CRASHED)).toBe("Edg/160");
    expect(stored.has(DRAWING)).toBe(false);
    resetPictures();
    expect(flatPicture("<svg/>", 10, 10)).toBeNull();            // and on the next opening too
  });

  it("tries the worker again once the browser is another version", () => {
    stored.set(CRASHED, "Edg/160");
    browser("Edg/161");
    expect(flatPicture("<svg/>", 10, 10)).not.toBeNull();
    expect(stored.has(CRASHED)).toBe(false);
  });

  it("does not take leaving the page with pictures still out for a death", () => {
    flatPicture("<svg/>", 10, 10);
    expect(stored.has(DRAWING)).toBe(true);
    for (const f of heard.pagehide ?? []) f();
    expect(stored.has(DRAWING)).toBe(false);
    resetPictures();
    expect(flatPicture("<svg/>", 10, 10)).not.toBeNull();
  });

  it("takes the mark away when the worker is given up on, whose pages go the old way", async () => {
    vi.useFakeTimers();
    const one = flatPicture("<svg/>", 10, 10)!;
    vi.advanceTimersByTime(SILENCE_MS + 1);
    await expect(one).resolves.toBeNull();
    expect(stored.has(DRAWING)).toBe(false);
  });
});
