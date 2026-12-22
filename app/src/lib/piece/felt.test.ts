// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SHOWN } from "../pressed";
import { TAP_MS } from "../viewer";
import { feels, PALM, PEN_NEAR, type Felt } from "./felt";

let box: HTMLElement, over: HTMLElement, stop: () => void, side: Felt | null;
beforeEach(() => {
  vi.useFakeTimers();
  document.body.innerHTML = `<div id="over"></div><div id="box"></div>`;
  box = document.getElementById("box")!; over = document.getElementById("over")!;
  side = "right";
  stop = feels(box, over, () => side);
});
afterEach(() => { stop(); vi.useRealTimers(); });

function send(kind: string, more: Partial<{ id: number; type: string; x: number; y: number; width: number }> = {}) {
  const e = new MouseEvent(kind, { bubbles: true, button: 0, clientX: more.x ?? 700, clientY: more.y ?? 600 });
  Object.assign(e, { pointerId: more.id ?? 1, pointerType: more.type ?? "touch", width: more.width ?? 20, height: 20 });
  box.dispatchEvent(e);
}
const shown = () => [...over.querySelectorAll<HTMLElement>(".on")].map((e) => e.dataset.felt);

describe("a finger landing on the music", () => {
  it("shows at the side that will answer, before it is lifted", () => {
    send("pointerdown");
    expect(shown()).toEqual(["right"]);
  });
  it("is seen for a while however short the tap was, and then gone", () => {
    send("pointerdown"); send("pointerup");
    expect(shown()).toEqual(["right"]);
    vi.advanceTimersByTime(SHOWN);
    expect(shown()).toEqual([]);
  });
  it("shows a ring where it landed, where a tap picks what is under it", () => {
    side = "ring";
    send("pointerdown", { x: 120, y: 340 });
    expect(shown()).toEqual(["ring"]);
    expect(over.querySelector<HTMLElement>("[data-felt=ring]")!.style.transform).toBe("translate(120px, 340px)");
  });
  it("shows nothing where nothing will answer", () => {
    side = null;
    send("pointerdown");
    expect(shown()).toEqual([]);
  });
});

describe("a touch that is no tap", () => {
  it("lets go of it at a second finger, and shows none for that one", () => {
    send("pointerdown"); send("pointerdown", { id: 2, x: 200 });
    expect(shown()).toEqual([]);
  });
  it("lets go of it as soon as the finger has gone further than a tap may", () => {
    send("pointerdown"); send("pointermove", { x: 690 });
    expect(shown()).toEqual(["right"]);
    send("pointermove", { x: 685 });
    expect(shown()).toEqual([]);
  });
  it("lets go of it once it is held longer than a tap, and where the browser took it to scroll", () => {
    send("pointerdown");
    vi.advanceTimersByTime(TAP_MS);
    expect(shown()).toEqual([]);
    send("pointercancel"); send("pointerdown", { id: 3 }); send("pointercancel", { id: 3 });
    expect(shown()).toEqual([]);
  });
  it("shows none for a hand laid on the glass, nor for one beside a pen", () => {
    send("pointerdown", { width: PALM + 1 }); send("pointerup");
    expect(shown()).toEqual([]);
    send("pointermove", { type: "pen", id: 9 });
    send("pointerdown", { id: 2 }); send("pointerup", { id: 2 });
    expect(shown()).toEqual([]);
    vi.advanceTimersByTime(PEN_NEAR);
    send("pointerdown", { id: 4 });
    expect(shown()).toEqual(["right"]);
  });
});

it("leaves nothing behind", () => {
  send("pointerdown");
  stop();
  expect(over.children).toHaveLength(0);
  send("pointerdown");
  expect(shown()).toEqual([]);
});
