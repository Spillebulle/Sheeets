// The page stack mounted in the test's document.  jsdom lays nothing out, so
// what is tested is which pages exist, which are seen and which are the same
// elements after a change: that a change of arrangement mounts and draws
// nothing is the point of the stack (a mode change took 536 ms on the owner's
// tablet when it drew its page, 2026-12-05).
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { flushSync, mount, unmount } from "svelte";
import type { Preview } from "../../lib/editor";
import { off } from "../../lib/measure.svelte";
import type { Drawing } from "../../lib/piece/drawing.svelte";
import type { Arrangement } from "../../lib/piece/stack";
import { leaves, screens, WHOLE } from "../../lib/viewer";
import PageStack from "./PageStack.svelte";

beforeAll(() => {
  // what jsdom has not: the stage's size is watched, a flat picture is decoded
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
  URL.createObjectURL ??= () => "blob:page";
  URL.revokeObjectURL ??= () => {};
  HTMLImageElement.prototype.decode = () => new Promise(() => {});
});

const preview = (page: number): Preview => ({
  pages: 30, page, svg: `<svg viewBox="0 0 700 990"><g class="music" data-of="${page}"/></svg>`, bars: [], measures: 300, parts: ["P1"],
  numbers: [], origins: [], flags: [], said: [], through: page * 10, names: [], shorts: [], starts: [], select: [], scan_pages: [],
});

function fakeDrawing() {
  const asked: number[][] = [];
  const drawing = { now: (page: number) => preview(page), keepReady: (pages: number[]) => { asked.push(pages); } };
  return { drawing: drawing as unknown as Drawing, asked };
}

const all = leaves([30]);
const list = screens(all, false);
let made: ReturnType<typeof mount> | null = null;

function stack(start: { screen?: number; arrangement?: Arrangement } = {}) {
  const { drawing, asked } = fakeDrawing();
  const target = document.createElement("div");
  document.body.append(target);
  const props = $state({
    drawing, arrangement: start.arrangement ?? "stand" as Arrangement, leaves: all, list, screen: start.screen ?? 4, half: false,
    fold: null as number | null, zoom: WHOLE,
    perPage: () => ({ size: () => ({ width: 700, height: 990 }), paper: "white" as const }),
  });
  made = mount(PageStack, { target, props });
  flushSync();
  const pages = () => [...target.querySelectorAll<HTMLElement>(".page")];
  const seen = () => [...target.querySelectorAll<HTMLElement>(".spot.seen")].map((el) => Number(el.dataset.leaf));
  return { target, props, asked, pages, seen };
}

afterEach(() => {
  if (made) unmount(made);
  made = null;
  document.body.innerHTML = "";
  for (const id of Object.keys(off) as (keyof typeof off)[]) off[id] = false;
});

describe("the page stack", () => {
  it("keeps in the document only the page shown and the pages a turn reaches, and asks the drawing for those, the shown first", () => {
    const s = stack();
    expect(s.pages().map((el) => Number(el.dataset.page))).toEqual([5, 4, 6]);
    expect(s.asked.at(-1)).toEqual([5, 4, 6]);
    expect(s.seen()).toEqual([4]);
  });

  it("changing to the desk and back mounts nothing and draws nothing", () => {
    const s = stack();
    const before = s.pages(), drawn = before.map((el) => el.dataset.drawn), inks = before.map((el) => el.querySelector(".ink"));
    s.props.arrangement = "desk";
    flushSync();
    expect(s.pages()).toEqual(before);
    expect(s.pages().every((el, k) => el === before[k] && el.dataset.drawn === drawn[k] && el.querySelector(".ink") === inks[k])).toBe(true);
    expect(s.seen()).toEqual([4]);
    s.props.arrangement = "stand";
    flushSync();
    expect(s.pages().every((el, k) => el === before[k] && el.dataset.drawn === drawn[k])).toBe(true);
  });

  it("the desk's box scrolls and the stand's does not", () => {
    const s = stack();
    const box = s.target.querySelector<HTMLElement>("[data-scroll-box]")!;
    expect(box.classList.contains("desk")).toBe(false);
    s.props.arrangement = "desk";
    flushSync();
    expect(box.classList.contains("desk")).toBe(true);
    expect(s.target.querySelector("[data-scroll-box]")).toBe(box);
  });

  it("a turn mounts only the page it brings into reach and keeps the others as they were", () => {
    const s = stack();
    const [five, , six] = s.pages();
    s.props.screen = 5;
    flushSync();
    const now = s.pages();
    expect(now.map((el) => Number(el.dataset.page))).toEqual([6, 5, 7]);
    expect(now[0]).toBe(six);
    expect(now[1]).toBe(five);
    expect(s.asked.at(-1)).toEqual([6, 5, 7]);
  });

  it("with only the page shown switched on, nothing either side is in the document or asked for", () => {
    off["no-neighbours"] = true;
    const s = stack();
    expect(s.pages().map((el) => Number(el.dataset.page))).toEqual([5]);
    expect(s.asked.at(-1)).toEqual([5]);
  });

  it("with flat pictures switched on, a page is drawn into a canvas and not laid out as music", () => {
    off["pictures"] = true;
    const s = stack();
    const page = s.pages()[0];
    expect(page.querySelector("canvas.ink")).not.toBeNull();
    expect(page.querySelector("div.ink")).toBeNull();
  });

  it("a page laid out as music holds its drawing", () => {
    const s = stack();
    expect(s.pages()[0].querySelector(".ink svg g.music")?.getAttribute("data-of")).toBe("5");
  });
});
