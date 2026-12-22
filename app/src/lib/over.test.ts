// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { over } from "./over";

let done: (() => void) | null = null;
function open(close = vi.fn()) {
  document.body.innerHTML = `<button id="opener">Details</button><main><div id="scrim"><dialog open><input id="a"><button id="b">Save</button></dialog></div></main>`;
  document.getElementById("opener")!.focus();
  const scrim = document.getElementById("scrim")!;
  for (const el of scrim.querySelectorAll("*")) el.getClientRects = () => [{}] as unknown as DOMRectList;
  const made = over(scrim, close) as { destroy(): void };
  done = () => { made.destroy(); done = null; };
  return { scrim, close, key: (key: string, on: Element = document.activeElement!, shiftKey = false) => { const e = new KeyboardEvent("keydown", { key, shiftKey, bubbles: true, cancelable: true }); on.dispatchEvent(e); return e; } };
}
afterEach(() => { done?.(); document.body.innerHTML = ""; });

describe("a dialog over the screen", () => {
  it("lies last in the body and has the focus, which goes back to what opened it", () => {
    const { scrim } = open();
    expect(document.body.lastElementChild).toBe(scrim);
    expect(scrim.contains(document.activeElement)).toBe(true);
    done!();
    expect(document.activeElement?.id).toBe("opener");
    expect(scrim.isConnected).toBe(false);
  });

  it("closes by Escape and by a press beside it, not by one in it", () => {
    const { scrim, close, key } = open();
    document.getElementById("b")!.click();
    expect(close).not.toHaveBeenCalled();
    scrim.click();
    expect(close).toHaveBeenCalledTimes(1);
    key("Escape");
    expect(close).toHaveBeenCalledTimes(2);
  });

  it("keeps Tab and every key to itself: the screen behind hears none", () => {
    const { key } = open(), heard = vi.fn();
    addEventListener("keydown", heard);
    document.getElementById("b")!.focus();
    expect(key("Tab").defaultPrevented).toBe(true);
    expect(document.activeElement?.id).toBe("a");
    key("Tab", document.activeElement!, true);
    expect(document.activeElement?.id).toBe("b");
    key("n");
    expect(heard).not.toHaveBeenCalled();
    removeEventListener("keydown", heard);
  });
});
