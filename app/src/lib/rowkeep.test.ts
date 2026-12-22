// @vitest-environment jsdom
import { expect, it, vi } from "vitest";
import type { Shot } from "./rowkeep";

const disk: { as: string; shots: Shot<Blob>[] }[] = [];
vi.mock("./rowkeep", () => ({
  keepRows: async (as: string, shots: Shot<Blob>[]) => { disk.push({ as, shots }); },
  readRows: async () => ({ as: disk.at(-1)!.as, shots: disk.at(-1)!.shots.map((s) => ({ ...s, picture: { width: 1, height: 1, close() {} } })) }),
}));
vi.stubGlobal("indexedDB", {});

const button = { left: 0, width: 9, height: 9, ground: "", edge: "", round: 0, label: "", at: 0, style: { font: "", color: "" }, icon: null };

it("a button that no row made shows yet says nothing against a picture; one it lacks does", async () => {
  const { stillSo } = await import("./rowpics"), a = JSON.stringify(button);
  expect(stillSo({ all: "x", acts: { open: a, read: a } }, { all: "x", acts: { open: a } })).toBe(true);
  expect(stillSo({ all: "x", acts: { open: a } }, { all: "x", acts: { open: a, read: a } })).toBe(false);
  expect(stillSo({ all: "x", acts: {} }, { all: "y", acts: {} })).toBe(false);
});

it("the next start shows the pictures of this one, and none that says what its rows say no more", async () => {
  const written = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation((() => ({ font: "", measureText: () => ({ width: 1 }), fillText: written, fillRect() {}, setTransform() {}, beginPath() {}, roundRect() {}, fill() {}, stroke() {}, drawImage() {} })) as never);
  HTMLCanvasElement.prototype.toBlob = function (take) { setTimeout(() => take(new Blob(["x"])), 0); };
  Range.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, width: 0, height: 0 }) as DOMRect;
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) { return { left: 0, right: 600, top: 0, bottom: 76, width: this.matches("a, button") ? 30 : 600, height: 76 } as DOMRect; });
  let faces = Array.from({ length: 30 }, (_, k) => ({ id: `p${k}`, title: "March", sub: "", who: "", line: "today", tag: "", acts: ["open"] }));
  const start = async (change = (f: typeof faces) => f) => {
    vi.resetModules();
    const { RowPictures, early } = await import("./rowpics");
    faces = change(faces);
    document.body.innerHTML = `<main><div class="pictures"></div><div class="list">${faces.map((f) => `<div class="piece" data-piece="${f.id}"><div class="row"><button data-act="fold"></button><div class="grow"><div class="title">T</div><div class="who"></div><div class="meta">today</div></div><div class="acts"><a data-act="open">Open</a></div></div></div>`).join("")}</div></main>`;
    const host = document.querySelector<HTMLElement>(".pictures")!;
    written.mockClear();
    if (disk.length) early();
    const pictures = new RowPictures(document.querySelector<HTMLElement>(".list")!, host, () => faces);
    pictures.begin();
    await vi.waitFor(() => expect(host.dataset.whole).toBe(""), 3000);
    await new Promise((ok) => setTimeout(ok, 200));
    expect(host.querySelectorAll("canvas")).toHaveLength(3);
    return pictures;
  };
  const first = await start();
  expect(written).toHaveBeenCalled();
  await vi.waitFor(() => expect(disk).toHaveLength(1), 9000);
  first.stop();
  (await start()).stop();
  expect(written).not.toHaveBeenCalled();
  (await start((f) => f.map((x) => (x.id === "p29" ? { ...x, title: "Another" } : x)))).stop();
  expect(written.mock.calls.map((c) => c[0])).toContain("Another");
  expect(written.mock.calls.filter((c) => c[0] === "March").length).toBeLessThan(14);
}, 30000);
