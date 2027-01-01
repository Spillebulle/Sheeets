// @vitest-environment jsdom
import { flushSync, mount, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Placed } from "../../lib/marks";
import MarkCanvas from "./MarkCanvas.svelte";

// How many markings have been painted, and what was wiped.
let painted = 0, wiped = 0;
const ctx = new Proxy({}, {
  get: (_, name) => name === "getTransform" ? () => ({ a: 1 }) : name === "stroke" ? () => { painted++; } : name === "clearRect" ? () => { wiped++; } : name === "measure" ? undefined : () => {},
  set: () => true,
});
const pen = (id: string): Placed => ({ m: { id, kind: "ink", tool: "pen", layer: "mine", colour: "blue", width: 0.1, points: [0, 0, 0.5, 1, 1, 0.5, 2, 1, 0.5],
  anchor: { surface: "scan", page: 1, x: 0, y: 0 } } as unknown as Placed["m"], page: 1, x: 0.1, y: 0.1, unit: 0.02, x2: 0.1, y2: 0.1 });
const items = Array.from({ length: 300 }, (_, k) => pen(`p${k}`));

describe("a page's markings as a picture", () => {
  let on: ReturnType<typeof mount> | null = null;
  const put = (props: object) => {
    on = mount(MarkCanvas, { target: document.body, props: { items, aspect: 1.4, width: 800, height: 1120, ...props } });
    flushSync();
  };
  beforeEach(() => {
    vi.useFakeTimers();
    painted = wiped = 0;
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    vi.stubGlobal("Path2D", class { constructor(public d: string) {} });
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(ctx as never);
    let now = 0;                                    // each look at the clock is a millisecond later
    vi.spyOn(performance, "now").mockImplementation(() => (now += 1));
  });
  afterEach(() => { if (on) unmount(on); on = null; vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it("is painted at once where there are few", () => {
    put({ items: items.slice(0, 10) });
    expect(painted).toBe(10);
  });

  it("while it is drawn on, paints the new marking alone, and round one taken off only what is near it", () => {
    const props = $state({ items: items.slice(0, 5), aspect: 1.4, width: 800, height: 1120, hide: null as Set<string> | null });
    on = mount(MarkCanvas, { target: document.body, props });
    flushSync();
    const far = { ...pen("far"), y: 0.9, y2: 0.9 };
    painted = wiped = 0;
    props.items = [...props.items, far]; flushSync();
    expect([painted, wiped]).toEqual([1, 0]);
    painted = 0;
    props.items = [...props.items, pen("near")]; flushSync();
    props.hide = new Set(["far"]); flushSync();       // being moved: off the picture
    expect([painted, wiped]).toEqual([1, 1]);          // (nothing else was there)
    props.hide = null; flushSync();
    expect([painted, wiped]).toEqual([2, 2]);
  });

  // (a few at a time they came after their page: the owner, 2027-01-01)
  it("is painted whole with a page in sight, however many there are", () => {
    put({});
    expect(painted).toBe(300);
    expect(wiped).toBe(1);
    expect(document.querySelector<HTMLElement>(".drawn")!.dataset.whole).toBe("1");
  });

  it("is finished at once on a page turned to before it was done", () => {
    const props = $state({ items, aspect: 1.4, width: 800, height: 1120, waiting: true });
    on = mount(MarkCanvas, { target: document.body, props });
    flushSync();
    expect(document.querySelector<HTMLElement>(".drawn")!.dataset.whole).toBe("0");
    vi.advanceTimersToNextTimer();
    expect(painted).toBeLessThan(300);
    props.waiting = false; flushSync();
    expect(painted).toBe(300);
    expect(wiped).toBe(1);
    expect(document.querySelector<HTMLElement>(".drawn")!.dataset.whole).toBe("1");
  });

  it("is painted a few at a time on a page waiting for its turn", () => {
    put({ waiting: true });
    expect(painted).toBe(0);
    vi.advanceTimersByTime(20_000);
    expect(painted).toBe(300);
  });

  it("is not painted once its page has gone", () => {
    put({ waiting: true });
    vi.advanceTimersToNextTimer();
    const so = painted;
    unmount(on!); on = null;
    vi.advanceTimersByTime(20_000);
    expect(painted).toBe(so);
  });
});
