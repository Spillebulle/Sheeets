// @vitest-environment jsdom
// Play's keys mounted in the test's document: the sound follows the part at
// the bar, free play offers the sounds of the pages in view, and the toggle
// asks for playback or for none.  The sound itself is a stand-in.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushSync, mount, tick, unmount } from "svelte";
import type { Sound } from "../../lib/player";

vi.mock("../../lib/instrument", async (original) => ({
  ...(await original<typeof import("../../lib/instrument")>()),
  live: { awake: true, handling: [], wake() {}, load: async () => 0, setChange() {}, setWheel() {}, press() {}, release() {}, panic() {}, sustain() {} },
}));
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
const { default: PlayKeys } = await import("./PlayKeys.svelte");

// glockenspiel in bars 0 and 1, "To Xylo." in bar 2, xylophone in bar 3
const sound: Sound = {
  seconds: 8, parts: [{ name: "Mallets", sound: "glockenspiel" }], tempos: [], strokes: [], rolls: [],
  bars: [[0, 0, 2, 4], [1, 2, 4, 4], [2, 4, 6, 4], [3, 6, 8, 4]],
  notes: [[0, 1, 72, 80, 0, "glockenspiel"], [2, 1, 74, 80, 0, "glockenspiel"], [6, 1, 72, 80, 0, "xylophone"]],
};

let shown: ReturnType<typeof mount> | null = null;
beforeEach(() => localStorage.clear());
afterEach(() => { if (shown) unmount(shown); shown = null; document.body.innerHTML = ""; });

async function show(props: { bar: number | null; range: [number, number] | null; playback: boolean; onplayback?: (on: boolean) => void }) {
  const target = document.createElement("div");
  document.body.append(target);
  const p = $state({ ...props, onplayback: props.onplayback ?? (() => {}) });
  shown = mount(PlayKeys, { target, props: { load: async () => sound, active: false, onclose: () => {}, get bar() { return p.bar; }, get range() { return p.range; }, get playback() { return p.playback; }, get onplayback() { return p.onplayback; } } });
  await vi.waitFor(() => { flushSync(); expect(target.querySelector("[data-sound]")?.getAttribute("data-sound")).toBe("glockenspiel"); });
  return { target, p };
}
const soundOf = (t: HTMLElement) => t.querySelector("[data-sound]")!.getAttribute("data-sound");

describe("Play's keys", () => {
  it("play the part's sound at the bar, and change where the part changes instrument", async () => {
    const { target, p } = await show({ bar: 1, range: null, playback: true });
    p.bar = 3;
    await vi.waitFor(() => { flushSync(); expect(soundOf(target)).toBe("xylophone"); });
    p.bar = 2;                                       // the bars of rests after "To Xylo."
    await vi.waitFor(() => { flushSync(); expect(soundOf(target)).toBe("xylophone"); });
  });
  it("in free play offer the other sounds on the pages in view, and keep to them until the pages change", async () => {
    const { target, p } = await show({ bar: 0, range: [0, 4], playback: false });
    const offered = [...target.querySelectorAll<HTMLButtonElement>("[aria-label='Sounds on these pages'] button")];
    expect(offered.map((b) => b.textContent)).toEqual(["Glockenspiel", "Xylophone"]);
    offered[1].click();
    await vi.waitFor(() => { flushSync(); expect(soundOf(target)).toBe("xylophone"); });
    p.range = [4, 8];
    p.bar = 4;
    await vi.waitFor(() => { flushSync(); expect(soundOf(target)).toBe("xylophone"); });      // the next page's own: past the last change, the last sound
    p.range = [0, 2]; p.bar = 0;
    await vi.waitFor(() => { flushSync(); expect(soundOf(target)).toBe("glockenspiel"); });
  });
  it("ask for playback, or for none, with the toggle", async () => {
    const asked: boolean[] = [];
    const { target } = await show({ bar: 0, range: [0, 2], playback: false, onplayback: (on) => asked.push(on) });
    expect(target.querySelector("[data-free]")!.getAttribute("aria-pressed")).toBe("true");
    target.querySelector<HTMLButtonElement>("[data-with]")!.click();
    target.querySelector<HTMLButtonElement>("[data-free]")!.click();
    expect(asked).toEqual([true, false]);
    await tick();
  });
  it("keep a sound picked from the list until the part is followed again", async () => {
    const { target, p } = await show({ bar: 0, range: null, playback: true });
    target.querySelector<HTMLButtonElement>("[data-another]")!.click();
    flushSync();
    target.querySelector<HTMLButtonElement>("[data-choice='marimba']")!.click();
    flushSync();
    p.bar = 3;
    await vi.waitFor(() => { flushSync(); expect(soundOf(target)).toBe("marimba"); });
    target.querySelector<HTMLButtonElement>("[data-follow]")!.click();
    await vi.waitFor(() => { flushSync(); expect(soundOf(target)).toBe("xylophone"); });
  });
});
