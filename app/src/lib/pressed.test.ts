// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SHOWN, showPresses } from "./pressed";

let stop = () => {};
beforeEach(() => { vi.useFakeTimers(); document.body.innerHTML = `<a href="#x"><b id="in">Row</b></a><button id="off" disabled>No</button><p id="text">Text</p>`; stop = showPresses(); });
afterEach(() => { stop(); vi.useRealTimers(); });
const send = (id: string, kind: string) => document.getElementById(id)!.dispatchEvent(new MouseEvent(kind, { bubbles: true, button: 0 }));
const row = () => document.querySelector("a")!.classList.contains("pressed");

describe("a press", () => {
  it("shows on the control as it goes down, before the click has done anything", () => {
    send("in", "pointerdown");
    expect(row()).toBe(true);
  });
  it("is seen for a while however short the tap was, and then gone", () => {
    send("in", "pointerdown"); send("in", "pointerup");
    expect(row()).toBe(true);
    vi.advanceTimersByTime(SHOWN);
    expect(row()).toBe(false);
  });
  it("is taken back at once where the finger was scrolling", () => {
    send("in", "pointerdown"); send("in", "pointercancel");
    expect(row()).toBe(false);
  });
  it("is not shown on what cannot be pressed", () => {
    send("off", "pointerdown"); send("text", "pointerdown");
    expect(document.querySelector(".pressed")).toBeNull();
  });
});
