// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { RowPictures, drawRow, fitting, learn, type Face, type Look } from "./rowpics";

/** A pen whose letters are all 10 wide, and which remembers what it wrote. */
function pen() {
  const said: { text: string; x: number; y: number }[] = [];
  const g = { said, font: "", measureText: (t: string) => ({ width: t.length * 10 }), fillText: (text: string, x: number, y: number) => said.push({ text, x, y }), fillRect() {}, scale() {}, beginPath() {}, roundRect() {}, fill() {}, stroke() {}, drawImage() {} };
  return g as unknown as CanvasRenderingContext2D & { said: typeof said };
}
const face = (over: Partial<Face> = {}): Face => ({ id: "a", title: "March", sub: "", who: "", offer: "", line: "today", tag: "", acts: ["open", "delete"], ...over });
const act = (width: number, label = "") => ({ left: 0, width, height: 30, ground: "", edge: "", round: 0, label, at: 5, style: { font: "", color: "" }, icon: null });
const line = { font: "", color: "", height: 20 };
const look: Look = { ground: "#111", rule: "#222", width: 600, text: 50, end: 10, gap: 8, between: 4, lines: { title: line, who: line, offer: line, line }, sub: "", acts: new Map([["open", act(100, "Open")], ["delete", act(40, "x")]]) };

const row = (id: string, made = true) => `<div class="piece" data-piece="${id}">${made ? `<div class="row"><button data-act="fold"></button><div class="grow"><div class="title">T</div><div class="meta">today</div></div><div class="acts"><a data-act="open">Open</a></div></div>` : ""}</div>`;
function library(html: string) {
  document.body.innerHTML = `<main><div class="pictures"></div><div class="list">${html}</div></main>`;
  return { list: document.querySelector<HTMLElement>(".list")!, host: document.querySelector<HTMLElement>(".pictures")! };
}

afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); document.body.innerHTML = ""; });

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
    drawRow(g, face(), look, 0, 75);
    expect(g.said.find((s) => s.text === "x")!.x).toBe(600 - 10 - 40 + 5);
    expect(g.said.find((s) => s.text === "Open")!.x).toBe(600 - 10 - 40 - 4 - 100 + 5);
  });
  it("a button no row has shown yet is left out, not guessed", () => {
    const g = pen();
    drawRow(g, face({ acts: ["read", "delete"] }), look, 0, 75);
    expect(g.said.map((s) => s.text)).toEqual(["x", "March", "today"]);
  });
  it("the lines stand one under the other about the row's middle", () => {
    const g = pen();
    drawRow(g, face({ who: "Someone" }), look, 100, 81);
    expect(g.said.filter((s) => s.x === 50).map((s) => [s.text, s.y])).toEqual([["March", 120], ["Someone", 140], ["today", 160]]);
  });
  it("nothing is learned where no row is made", async () => {
    expect(await learn(library(row("a", false)).list, ["open"])).toBeNull();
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
    pictures.refresh(0);
    await vi.waitFor(() => expect(host.contains(first[2])).toBe(false), 3000);
    await vi.waitFor(() => expect(host.querySelectorAll("canvas")).toHaveLength(3), 3000);
    expect([...host.querySelectorAll("canvas")].filter((c) => first.includes(c))).toHaveLength(2);
    pictures.stop();
    expect(host.children).toHaveLength(0);
  });
});
