import { afterEach, describe, expect, it, vi } from "vitest";
import { forgetPictures, KEPT, keepPicture, keptPicture } from "./pictures";

const made: { closed: boolean }[] = [];
vi.stubGlobal("createImageBitmap", async () => { const b = { closed: false, close() { b.closed = true; } }; made.push(b); return b; });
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

  it(`at most ${KEPT} are kept: the one used longest ago is let go and closed`, async () => {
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
