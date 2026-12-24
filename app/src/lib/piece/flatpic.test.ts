import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CRASHED, DEATHS, DRAWING, clearPictures, flatPicture, pictureMade, pictureReady, resetPictures, SILENCE_MS, wholePicture } from "./flatpic";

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
    const two = flatPicture("<svg/>", 20, 20)!;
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
    const one = flatPicture("<svg/>", 10, 10)!, two = flatPicture("<svg/>", 20, 20)!;
    void one; void two;
    const w = FakeWorker.last;
    expect(stored.has(DRAWING)).toBe(true);
    w.answer({ id: w.asked[0].id, bitmap: {}, ms: 1 });
    expect(stored.has(DRAWING)).toBe(true);
    w.answer({ id: w.asked[1].id, refused: "no" });
    expect(stored.has(DRAWING)).toBe(false);
  });

  // One death used to turn the worker off for good, whatever had ended the app.  On the owner's
  // tablet it was found off (2026-12-21): the app had been stopped while a page was being drawn,
  // and from then on every page was 290-890 ms of the main thread.
  it("goes on using the worker after one death: an app stopped or updated while it drew is no fault of it", () => {
    stored.set(DRAWING, "1");
    expect(flatPicture("<svg/>", 10, 10)).not.toBeNull();
  });

  it("forgets the one death an app up to 0.8.1 turned the worker off for", () => {
    stored.set(CRASHED, "Edg/160");
    expect(flatPicture("<svg/>", 10, 10)).not.toBeNull();
    expect(stored.has(CRASHED)).toBe(false);
  });

  /** The tab dies with these pages out; the app is started again. */
  function dieWith(...pages: string[]) {
    for (const p of pages) void flatPicture(p, 10, 10);
    resetPictures({ died: true });
  }

  it("draws a page the old way once the tab has died twice with it out, and the others in the worker", () => {
    dieWith("<svg>bad</svg>");
    dieWith("<svg>bad</svg>");
    expect(flatPicture("<svg>bad</svg>", 10, 10)).toBeNull();
    expect(flatPicture("<svg>good</svg>", 10, 10)).not.toBeNull();
  });

  it("holds nothing against a page the worker has drawn since", async () => {
    dieWith("<svg>one</svg>");
    const again = flatPicture("<svg>one</svg>", 10, 10)!;
    FakeWorker.last.answer({ id: FakeWorker.last.asked[0].id, bitmap: {}, ms: 1 });
    await again;
    dieWith("<svg>one</svg>");
    expect(flatPicture("<svg>one</svg>", 10, 10)).not.toBeNull();
  });

  it("stops using the worker after three deaths with nothing drawn between them, until the browser is another version", () => {
    dieWith("<svg>1</svg>"); dieWith("<svg>2</svg>"); dieWith("<svg>3</svg>");
    expect(flatPicture("<svg>4</svg>", 10, 10)).toBeNull();
    resetPictures();
    expect(flatPicture("<svg>4</svg>", 10, 10)).toBeNull();
    resetPictures();
    browser("Edg/161");
    expect(flatPicture("<svg>4</svg>", 10, 10)).not.toBeNull();
    expect(stored.has(DEATHS)).toBe(false);
  });

  it("does not take an app put away with pictures still out for a death: the system may end it there", () => {
    flatPicture("<svg/>", 10, 10);
    vi.stubGlobal("document", { visibilityState: "hidden" });
    for (const f of heard.visibilitychange ?? []) f();
    expect(stored.has(DRAWING)).toBe(false);
    vi.stubGlobal("document", { visibilityState: "visible" });
    for (const f of heard.visibilitychange ?? []) f();
    expect(stored.has(DRAWING)).toBe(true);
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

describe("pages got ready ahead", () => {
  it("a page turned to while its picture is being made is not drawn twice", async () => {
    const one = flatPicture("<svg/>", 10, 10)!, two = flatPicture("<svg/>", 10, 10)!, other = flatPicture("<svg/>", 20, 20)!;
    const w = FakeWorker.last, bitmap = {};
    expect(w.asked).toHaveLength(2);
    w.answer({ id: w.asked[0].id, bitmap });
    expect([await one, await two]).toEqual([bitmap, bitmap]);
    w.answer({ id: w.asked[1].id, bitmap: { big: 1 } });
    expect(await other).toEqual({ big: 1 });
    void flatPicture("<svg/>", 10, 10);
    expect(w.asked).toHaveLength(3);
  });
  it("are named, not sent, and come back with their own shape where it is another", async () => {
    const got = pictureReady("v|a|3", "i3", 10, 14, 1.4)!, w = FakeWorker.last;
    expect(w.asked[0]).toMatchObject({ keep: { key: "v|a|3", page: "i3", width: 10, height: 14, aspect: 1.4 } });
    w.answer({ id: w.asked[0].id, kept: false, aspect: 1.6 });
    expect(await got).toEqual({ kept: false, bitmap: null, aspect: 1.6, refused: false });
  });
  it("one of a piece not open is made at the size it is shown, asked for again at its own shape", async () => {
    const made = pictureMade("v|a|1", "i1", (aspect) => Math.round(1600 / aspect), 1), w = FakeWorker.last;
    const first = w.asked[0] as unknown as { id: number; keep: { aspect: number; how: string } };
    expect(first.keep.how).toBe("aside");
    w.answer({ id: first.id, kept: false, aspect: 1.6 });
    await new Promise((done) => setTimeout(done, 0));
    expect(w.asked[1]).toMatchObject({ keep: { width: 1000, height: 1600, aspect: 1.6, how: "aside" } });
    w.answer({ id: w.asked[1].id, kept: true });
    expect(await made).toBe(true);
  });
  it("whole ones are found by the drawing's name alone, one asked for twice made once", async () => {
    const a = wholePicture("i7", 10, 14), b = wholePicture("i7", 10, 14), w = FakeWorker.last;
    expect(w.asked).toHaveLength(1);
    expect(w.asked[0]).toMatchObject({ whole: { page: "i7", width: 10, height: 14 } });
    w.answer({ id: w.asked[0].id, bitmap: { big: 1 }, span: "0-4" });
    expect(await a).toEqual({ bitmap: { big: 1 }, span: "0-4" });
    expect(await b).toBe(await a);
    const none = wholePicture("i8", 10, 14);
    w.answer({ id: w.asked[1].id });
    expect(await none).toBeNull();
  });
  it("signing out waits for the worker to have let every picture go", async () => {
    const all = clearPictures(), w = FakeWorker.last;
    expect(w.asked[0]).toMatchObject({ let: "all" });
    w.answer({ id: w.asked[0].id });
    await all;
  });
});
