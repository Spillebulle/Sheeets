// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { emptyCanvas, watchChip } from "./pictures";

describe("a page's canvas done with", () => {
  it("taken out, it is drawn once more with nothing on it, in the document, and is gone after: nothing else gave its 9 MB back", async () => {
    vi.useFakeTimers();
    const tiny = { width: 1, height: 1 }, frames: (() => void)[] = [];
    vi.stubGlobal("OffscreenCanvas", class { getContext() { return {}; } transferToImageBitmap() { return tiny; } });
    vi.stubGlobal("requestAnimationFrame", (f: () => void) => frames.push(f));
    try {
      const canvas = document.createElement("canvas"), shown: unknown[] = [];
      canvas.getContext = ((kind: string) => (kind === "bitmaprenderer" ? { transferFromImageBitmap: (b: unknown) => { shown.push([b, canvas.width]); } } : null)) as unknown as typeof canvas.getContext;
      canvas.width = 1200; canvas.height = 1920;
      emptyCanvas(canvas);
      expect(shown).toEqual([]);                       // (never told to hold none: it would lay out an empty one of its size)
      vi.advanceTimersByTime(500);
      expect([shown, canvas.isConnected]).toEqual([[[tiny, 1]], true]);
      while (frames.length) frames.shift()!();
      expect(canvas.isConnected).toBe(false);
    } finally { vi.useRealTimers(); vi.unstubAllGlobals(); }
  });
});

describe("the graphics chip's memory lost", () => {
  it("is said when the screen is seen again and what was put there is gone, and not while it is there", () => {
    let there = 255;
    vi.stubGlobal("OffscreenCanvas", class {
      getContext() { return { fillRect() {}, drawImage() {}, getImageData: () => ({ data: [0, 0, 0, there] }) }; }
      transferToImageBitmap() { return { close() {} }; }
    });
    const lost = vi.fn(), stop = watchChip(lost), seen = () => document.dispatchEvent(new Event("visibilitychange"));
    seen();
    expect(lost).not.toHaveBeenCalled();
    there = 0;
    seen();
    expect(lost).toHaveBeenCalledTimes(1);
    stop();
    seen();
    expect(lost).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });
});
