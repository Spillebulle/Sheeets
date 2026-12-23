// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { shareOf, RowPictures, drawRow, fitting, learn, type Face, type Look } from "./rowpics";

/** A pen whose letters are all 10 wide, and which remembers what it wrote. */
function pen() {
  const said: { text: string; x: number; y: number }[] = [];
  const g = { said, font: "", measureText: (t: string) => ({ width: t.length * 10 }), fillText: (text: string, x: number, y: number) => said.push({ text, x, y }), fillRect() {}, setTransform() {}, beginPath() {}, roundRect() {}, fill() {}, stroke() {}, drawImage() {} };
  return g as unknown as CanvasRenderingContext2D & { said: typeof said };
}
const face = (over: Partial<Face> = {}): Face => ({ id: "a", title: "March", sub: "", who: "", line: "today", tag: "", acts: ["open", "delete"], ...over });
const act = (width: number, label = "") => ({ left: 0, width, height: 30, ground: "", edge: "", round: 0, label, at: 5, style: { font: "", color: "" }, icon: null });
const line = { font: "", color: "", height: 20 };
const look: Look = { ground: "#111", rule: "#222", width: 600, height: 75, share: 1, text: 50, end: 10, gap: 8, between: 4, lines: { title: line, who: line, line }, sub: "", acts: new Map([["open", act(100, "Open")], ["delete", act(40, "x")]]) };

const row = (id: string, made = true) => `<div class="piece" data-piece="${id}">${made ? `<div class="row"><button data-act="fold"></button><div class="grow"><div class="title">T</div><div class="who"></div><div class="meta">today</div></div><div class="acts"><a data-act="open">Open</a></div></div>` : ""}</div>`;
function library(html: string) {
  document.body.innerHTML = `<main><div class="pictures"></div><div class="list">${html}</div></main>`;
  return { list: document.querySelector<HTMLElement>(".list")!, host: document.querySelector<HTMLElement>(".pictures")! };
}

afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); document.body.innerHTML = ""; });

it("the rows under one folded open lie further down, and it ends its picture", async () => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation((() => pen()) as never);
  Range.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, width: 0, height: 0 }) as DOMRect;
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) { return { left: 0, right: 0, top: 0, width: 100, height: this.classList.contains("open") ? 276 : 76 } as DOMRect; });
  const ids = Array.from({ length: 10 }, (_, k) => `p${k}`), { list, host } = library(ids.map((id) => row(id)).join(""));
  list.children[3].classList.add("open");
  const pictures = new RowPictures(list, host, () => ids.map((id) => face({ id })));
  pictures.begin();
  await vi.waitFor(() => expect(host.dataset.whole).toBe(""), 3000);
  expect([...host.querySelectorAll("canvas")].map((c) => [c.style.top, c.style.height]).sort()).toEqual([["0px", "304px"], ["504px", "456px"]]);
  pictures.stop();
});

describe("the pictures of the library's rows", () => {
  it("a title too long for its room is cut and says so", () => {
    const g = pen();
    expect(fitting(g, "March", 50)).toBe("March");
    expect(fitting(g, "March of all", 60)).toBe("March…");
    expect(fitting(g, "March", 5)).toBe("");
    // (short enough whatever its letters are: not measured)
    const measured = vi.spyOn(g, "measureText");
    g.font = "500 15px \"A Font 2\", sans-serif";
    expect(fitting(g, "March", 75)).toBe("March");
    expect(measured).not.toHaveBeenCalled();
  });
  it("the buttons stand from the right edge in the order they have in the row", () => {
    const g = pen();
    drawRow(g, face(), look, 0);
    expect(g.said.find((s) => s.text === "x")!.x).toBe(600 - 10 - 40 + 5);
    expect(g.said.find((s) => s.text === "Open")!.x).toBe(600 - 10 - 40 - 4 - 100 + 5);
  });
  it("a button no row has shown yet is left out, not guessed", () => {
    const g = pen();
    drawRow(g, face({ acts: ["read", "delete"] }), look, 0);
    expect(g.said.map((s) => s.text)).toEqual(["x", "March", "", "today"]);
  });
  it("the lines stand one under the other about the row's middle", () => {
    const g = pen();
    drawRow(g, face({ who: "Someone" }), { ...look, height: 81 }, 100);
    expect(g.said.filter((s) => s.x === 50).map((s) => [s.text, s.y])).toEqual([["March", 120], ["Someone", 140], ["today", 160]]);
  });
  it("nothing is learned where no row is made", async () => {
    expect(await learn(library(row("a", false)).list, ["open"], 1)).toBeNull();
  });
  it("every row has its picture, those not made too, and one that says something new has a new one", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation((() => pen()) as never);
    // (jsdom has none)
    Range.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, width: 0, height: 0 }) as DOMRect;
    const ids = Array.from({ length: 30 }, (_, k) => `p${k}`), { list, host } = library(ids.map((id, k) => row(id, k < 3)).join(""));
    let faces = ids.map((id) => face({ id }));
    const pictures = new RowPictures(list, host, () => faces);
    pictures.begin();
    await vi.waitFor(() => expect(host.dataset.whole).toBe(""), 3000);
    const first = [...host.querySelectorAll("canvas")];
    expect(first).toHaveLength(3);
    faces = faces.map((f) => (f.id === "p29" ? { ...f, title: "Another" } : f));
    pictures.refresh();
    await vi.waitFor(() => expect(host.contains(first[2])).toBe(false), 3000);
    await vi.waitFor(() => expect(host.querySelectorAll("canvas")).toHaveLength(3), 3000);
    expect([...host.querySelectorAll("canvas")].filter((c) => first.includes(c))).toHaveLength(2);
    // Another order: every row is put where it now is, none is drawn again, and no old picture is left.
    const written = vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation((() => Object.assign(pen(), { fillText: written, setTransform() {} })) as never);
    const before = [...host.querySelectorAll("canvas")];
    faces = [...faces].reverse();
    pictures.refresh(true);
    await vi.waitFor(() => expect(before.some((c) => c.isConnected)).toBe(false), 3000);
    expect(host.querySelectorAll("canvas")).toHaveLength(3);
    expect(written).not.toHaveBeenCalled();
    pictures.stop();
    expect(host.children).toHaveLength(0);
  });
  it("the library back from a piece has its pictures at once, but none that says what a row says no more", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation((() => pen()) as never);
    Range.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, width: 0, height: 0 }) as DOMRect;
    const ids = Array.from({ length: 30 }, (_, k) => `b${k}`), html = ids.map((id) => row(id)).join("");
    let faces = ids.map((id) => face({ id }));
    const seen = async (whole: number) => {
      const { list, host } = library(html), pictures = new RowPictures(list, host, () => faces);
      pictures.begin();
      expect(host.querySelectorAll("canvas")).toHaveLength(whole);
      expect(pictures.ready).toBe(whole === 3);
      await vi.waitFor(() => { expect(host.dataset.whole).toBe(""); expect(host.querySelectorAll("canvas")).toHaveLength(3); }, 3000);
      // (left at once: what was put back is kept again though nothing has been drawn since)
      pictures.stop();
    };
    await seen(0);
    await seen(3);
    faces = faces.map((f) => (f.id === "b29" ? { ...f, title: "Another" } : f));
    await seen(2);
    await seen(3);
  });
  it("the pictures are as sharp as the screen, and less so only where they would fill the memory", () => {
    vi.stubGlobal("devicePixelRatio", 1.5);
    expect([20, 167, 400, 5000].map((rows) => shareOf(rows, 753, 76))).toEqual([1, 1, .75, .75]);
    vi.stubGlobal("devicePixelRatio", 2);
    expect(shareOf(400, 1200, 76)).toBe(.5);
    vi.unstubAllGlobals();
  });
});
