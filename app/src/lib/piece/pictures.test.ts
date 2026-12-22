import { afterEach, describe, expect, it, vi } from "vitest";
import { dropPicture, emptyCanvas, forgetPictures, forgetSmall, KEPT_BYTES, keepBitmap, keepOnly, keepPicture, keepSmall, keptPicture, putPicture, smallOf, smallPicture, SMALLS } from "./pictures";

const KEPT = KEPT_BYTES / (1200 * 1920 * 4);
const made: { closed: boolean }[] = [];
vi.stubGlobal("createImageBitmap", async () => { const b = { width: 1200, height: 1920, closed: false, close() { b.closed = true; } }; made.push(b); return b; });
afterEach(() => { made.length = 0; });
const settle = () => new Promise((done) => setTimeout(done, 0));

describe("pictures kept after their page leaves the stand", () => {
  it("a page painted once is put back at the same size, and not at another", async () => {
    keepPicture("<svg>a</svg>", 1200, 1920, {} as CanvasImageSource);
    await settle();
    expect(keptPicture("<svg>a</svg>", 1200, 1920)).toBe(made[0]);
    expect(keptPicture("<svg>a</svg>", 1800, 2880)).toBeNull();
    expect(keptPicture("<svg>b</svg>", 1200, 1920)).toBeNull();
  });

  it(`at most ${KEPT} whole pages are kept: the one used longest ago is let go and closed`, async () => {
    for (let k = 0; k < KEPT; k++) keepPicture(`<svg>${k}</svg>`, 10, 10, {} as CanvasImageSource);
    await settle();
    keptPicture("<svg>0</svg>", 10, 10);                // used again: no longer the oldest
    keepPicture("<svg>new</svg>", 10, 10, {} as CanvasImageSource);
    await settle();
    expect(keptPicture("<svg>0</svg>", 10, 10)).not.toBeNull();
    expect(keptPicture("<svg>1</svg>", 10, 10)).toBeNull();
    expect(made[1].closed).toBe(true);
  });

  it("leaving the piece lets every picture go and closes it", async () => {
    keepPicture("<svg>gone</svg>", 10, 10, {} as CanvasImageSource);
    await settle();
    forgetPictures();
    expect(keptPicture("<svg>gone</svg>", 10, 10)).toBeNull();
    expect(made.every((b) => b.closed)).toBe(true);
  });
});

describe("pages kept small", () => {
  const bitmap = () => { const b = { closed: false, close() { b.closed = true; } }; return b as unknown as ImageBitmap & { closed: boolean }; };
  it("are found by the page's name on the device alone: another version, edit, print or page has none", () => {
    const one = bitmap();
    keepSmall("v1|a|1", ["10x14"], one);
    expect(smallPicture("v1|a|1")).toBe(one);
    for (const other of ["v2|a|1", "v1+hash|a|1", "v1|b|1", "v1|a|11", "v1|a|2"]) expect(smallPicture(other)).toBeNull();
    expect([smallOf("v1|a|1", 10, 14), smallOf("v1|a|1", 20, 28)]).toEqual([true, false]);
    forgetSmall("v1|a|1");
    expect([smallPicture("v1|a|1"), one.closed]).toEqual([null, true]);
  });
  it(`are ${SMALLS} at most, and go with the piece`, () => {
    const all = Array.from({ length: SMALLS + 1 }, bitmap);
    all.forEach((b, k) => keepSmall(`v|a|${k}`, [], b));
    expect([all[0].closed, all[1].closed]).toEqual([true, false]);
    forgetPictures();
    expect(all.every((b) => b.closed)).toBe(true);
  });
  it("a picture two asked for is closed only where neither keeps it", async () => {
    const wanted = bitmap(), not = bitmap();
    dropPicture(wanted); dropPicture(not); keepBitmap("<svg>w</svg>", 1, 1, wanted);
    await settle();
    expect([wanted.closed, not.closed]).toEqual([false, true]);
  });
});

describe("a picture on its page's canvas", () => {
  const page = () => {
    const shown: unknown[] = [];
    const canvas = { width: 300, height: 150, getContext: (kind: string) => (kind === "bitmaprenderer" ? { transferFromImageBitmap: (b: unknown) => { shown.push(b); } } : null) };
    return { shown, canvas: canvas as unknown as HTMLCanvasElement };
  };
  it("is handed over as a second handle on the one kept, which stays; emptied, the canvas gives its own back", async () => {
    const bitmap = { width: 1200, height: 1920, close: vi.fn() } as unknown as ImageBitmap, { shown, canvas } = page();
    await putPicture(canvas, bitmap);
    expect(shown).toEqual([made[0]]);
    expect([canvas.width, canvas.height]).toEqual([1200, 1920]);
    expect(bitmap.close).not.toHaveBeenCalled();
    emptyCanvas(canvas);
    expect([shown.at(-1), canvas.width]).toEqual([null, 0]);
  });
  it("one no longer wanted when it comes is closed, not shown", async () => {
    const { shown, canvas } = page();
    await putPicture(canvas, { width: 1, height: 1, close() {} } as unknown as ImageBitmap, () => false);
    expect([shown, made[0].closed]).toEqual([[], true]);
  });
  it("at rest only the pictures of the pages named are held", () => {
    const one = (k: number) => ({ width: 1200, height: 1920, close: vi.fn(), k }) as unknown as ImageBitmap, all = [0, 1, 2].map(one);
    all.forEach((b, k) => keepBitmap(`r${k}`, 1200, 1920, b));
    keepOnly(new Set(["r1"]));
    expect(all.map((b) => vi.mocked(b.close).mock.calls.length)).toEqual([1, 0, 1]);
    expect([keptPicture("r1", 1200, 1920), keptPicture("r0", 1200, 1920)]).toEqual([all[1], null]);
    forgetPictures();
  });
});
