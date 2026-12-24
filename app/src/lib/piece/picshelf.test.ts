import { describe, expect, it } from "vitest";
import { pictureName, PicShelf, type Backing, type Glance, type Shot } from "./picshelf";

const shot = (bytes: number, mark = 0): Shot => ({ full: new Uint8Array(bytes).fill(mark).buffer });
function disk() {
  const pictures = new Map<string, Shot>(), metas = new Map<string, { bytes: number; used: number }>();
  const glances = new Map<string, Glance>();
  const backing: Backing = {
    async glances(ids) { return ids.map((id) => glances.get(id) ?? null); }, async glance(id, one) { glances.set(id, one); },
    async tidy(ids) { for (const id of [...glances.keys()]) if (!ids.has(id)) glances.delete(id); },
    async metas() { return [...metas]; },
    async read(name) { return pictures.get(name) ?? null; },
    async write(name, s, meta) { if (s) pictures.set(name, s); metas.set(name, { ...meta }); },
    async drop(names) { for (const n of names) { pictures.delete(n); metas.delete(n); } },
  };
  return { backing, pictures, metas };
}

describe("the name a finished picture is kept under", () => {
  const page = `<svg viewBox="0 0 10 14"><use x="12"/></svg>`;
  it("is another for a page with one note moved, at another size or density, or drawn by other code", async () => {
    const names = await Promise.all([
      pictureName("a", page, 1200, 1920), pictureName("a", page.replace("12", "13"), 1200, 1920),
      pictureName("a", page, 1201, 1920), pictureName("a", page, 1200, 1921), pictureName("b", page, 1200, 1920)]);
    expect(new Set(names).size).toBe(names.length);
  });
  it("is the same for the same drawing, whatever version or page it came as", async () => {
    expect(await pictureName("a", page, 1200, 1920)).toBe(await pictureName("a", `${page}`, 1200, 1920));
  });
});

describe("finished pictures kept", () => {
  it("are here after the piece is left, from the device", async () => {
    const { backing } = disk(), shelf = new PicShelf(backing, "a");
    await shelf.put("a|x|1x1", shot(100, 7));
    shelf.close();
    expect(shelf.sizes.memory).toBe(0);
    expect(new Uint8Array((await shelf.get("a|x|1x1"))!.full)[0]).toBe(7);
    expect(new Uint8Array((await new PicShelf(backing, "a").get("a|x|1x1"))!.full)[0]).toBe(7);
  });
  it("made for a piece not open are on the device alone", async () => {
    const { backing, pictures } = disk(), shelf = new PicShelf(backing, "a");
    await shelf.put("a|x|1x1", shot(100, 7), true);
    expect([shelf.sizes, pictures.size, await shelf.has("a|x|1x1")]).toEqual([{ memory: 0, device: 100 }, 1, true]);
  });
  it("of another build's drawing code are let go as the store opens", async () => {
    const { backing, pictures } = disk();
    await new PicShelf(backing, "old").put("old|x|1x1", shot(100));
    const now = new PicShelf(backing, "new");
    expect(await now.get("new|x|1x1")).toBeNull();
    expect(pictures.size).toBe(0);
  });
  it("are held under the byte limits, the one used longest ago let go", async () => {
    const { backing, pictures } = disk(), shelf = new PicShelf(backing, "a", 300, 200);
    for (const n of ["1", "2", "3"]) await shelf.put(`a|${n}|1x1`, shot(100));
    expect(shelf.sizes).toEqual({ memory: 200, device: 300 });
    await shelf.get("a|1|1x1");                       // read from the device: used now
    await shelf.put("a|4|1x1", shot(100));
    expect([...pictures.keys()].sort()).toEqual(["a|1|1x1", "a|3|1x1", "a|4|1x1"]);
    expect(shelf.sizes).toEqual({ memory: 200, device: 300 });
  });
  it("are kept for the visit where the device refuses, and all let go when asked", async () => {
    const { backing } = disk(), shelf = new PicShelf({ ...backing, async write() { throw new Error("full"); } }, "a");
    await shelf.put("a|x|1x1", shot(10));
    expect(await shelf.get("a|x|1x1")).not.toBeNull();
    expect(shelf.sizes.device).toBe(0);
    await shelf.clear();
    expect(await shelf.get("a|x|1x1")).toBeNull();
  });
});
