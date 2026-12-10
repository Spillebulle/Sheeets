// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { holds, HOLD_MS } from "./hold";

const pointer = (type: string, at: { x: number; y: number; kind?: string; id?: number; primary?: boolean }) =>
  Object.assign(new Event(type, { bubbles: true, cancelable: true }), {
    clientX: at.x, clientY: at.y, pointerType: at.kind ?? "touch", pointerId: at.id ?? 1, isPrimary: at.primary ?? true,
  }) as unknown as PointerEvent;

describe("press and hold", () => {
  let el: HTMLDivElement, held: [number, number][], off: () => void;
  beforeEach(() => {
    vi.useFakeTimers();
    el = document.createElement("div"); document.body.append(el);
    held = []; off = holds(el, (x, y) => held.push([x, y]));
  });
  afterEach(() => { off(); el.remove(); vi.useRealTimers(); });

  it("fires where a finger is held still, and keeps the click after it from the page", () => {
    el.dispatchEvent(pointer("pointerdown", { x: 10, y: 20 }));
    vi.advanceTimersByTime(HOLD_MS);
    expect(held).toEqual([[10, 20]]);
    window.dispatchEvent(pointer("pointerup", { x: 10, y: 20 }));
    const click = new MouseEvent("click", { bubbles: true, cancelable: true });
    let reached = false;
    el.addEventListener("click", () => (reached = true));
    el.dispatchEvent(click);
    expect([reached, click.defaultPrevented]).toEqual([false, true]);
  });

  it("does not fire for a tap, a finger that moves, a mouse or a second finger", () => {
    el.dispatchEvent(pointer("pointerdown", { x: 0, y: 0 }));
    window.dispatchEvent(pointer("pointerup", { x: 0, y: 0 }));
    el.dispatchEvent(pointer("pointerdown", { x: 0, y: 0 }));
    window.dispatchEvent(pointer("pointermove", { x: 30, y: 0 }));
    el.dispatchEvent(pointer("pointerdown", { x: 0, y: 0, kind: "mouse", id: 2 }));
    vi.advanceTimersByTime(HOLD_MS * 2);
    el.dispatchEvent(pointer("pointerdown", { x: 0, y: 0, id: 3 }));
    el.dispatchEvent(pointer("pointerdown", { x: 5, y: 5, id: 4, primary: false }));
    vi.advanceTimersByTime(HOLD_MS * 2);
    expect(held).toEqual([]);
  });
});
