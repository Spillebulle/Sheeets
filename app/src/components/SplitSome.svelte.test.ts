// @vitest-environment jsdom
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, it, vi } from "vitest";
import type { Row } from "../lib/some";
import SplitSome from "./SplitSome.svelte";

vi.mock("../lib/markstore", () => ({ markingsKept: async () => {} }));
let shown: Record<string, unknown> | null = null;
afterEach(() => { if (shown) unmount(shown); shown = null; document.body.innerHTML = ""; });

const row = (key: string, name: string, sure: boolean, bar: number): Row => ({ key, name, sure, known: true, where: sure ? "" : `place ${key}`, under: "", staff: 1, kit: false, bars: [[bar, bar + 3]], from: String(bar + 1), to: String(bar + 4), notes: 9, missed: [] }) as unknown as Row;
const rows = [row("t", "Triangle", true, 0), ...Array.from({ length: 6 }, (_, k) => row(`s${k}`, "Snare drum", false, 10 + k * 5)), ...Array.from({ length: 4 }, (_, k) => row(`b${k}`, "Bass drum", false, 11 + k * 5))];
const wait = (ms: number) => new Promise((go) => setTimeout(go, ms));
async function open() {
  const target = document.body.appendChild(document.createElement("div"));
  shown = mount(SplitSome as never, { target, props: { api: { get: async () => ({ version: "v", part: "P1", name: "Kit", title: "A kit", bars: 60, rows }), post: async () => ({}) }, pieceId: "p", onbusy() {}, onclose() {} } as never }) as Record<string, unknown>;
  await wait(0); flushSync();
  const under = () => [...target.querySelectorAll<HTMLElement>(".row.under")];
  return { target, under, seen: () => under().filter((r) => !r.hidden), press: (el: Element | null) => { (el as HTMLElement).click(); flushSync(); },
    fold: (name: string) => target.querySelector(`[data-row="${name}"] [aria-expanded]`), tick: (name: string) => target.querySelector(`[data-row="${name}"] input`), outs: () => [...target.querySelectorAll<HTMLElement>(".row:not([hidden]) > .out:not([hidden])")] };
}

it("makes the places of every name while nothing is pressed, and a press only shows them", async () => {
  const d = await open();
  await vi.waitFor(() => expect(d.under()).toHaveLength(10));
  expect(d.seen()).toHaveLength(0);
  const made = d.under(), add = vi.spyOn(Node.prototype, "insertBefore"), create = vi.spyOn(Document.prototype, "importNode");
  d.press(d.fold("Snare drum"));
  expect(d.seen()).toEqual(made.slice(0, 6));
  d.press(d.tick("Triangle"));
  expect(d.outs()).toHaveLength(8);                   // (six places in sight and two names, each asking to be left out)
  expect([create.mock.calls.length, add.mock.calls.length]).toEqual([0, 0]);
  create.mockRestore(); add.mockRestore();
  d.press(d.fold("Snare drum"));
  expect(d.seen()).toHaveLength(0);
});

it("shows every place also where they were not all made yet", async () => {
  const d = await open();
  expect(d.under().length).toBeLessThan(10);
  d.press(d.fold("Bass drum"));
  expect(d.seen()).toHaveLength(4);
  await vi.waitFor(() => expect(d.under()).toHaveLength(10));
  expect(d.seen()).toHaveLength(4);
});

it("tells a hidden place what was chosen before it is shown", async () => {
  const d = await open();
  await vi.waitFor(() => expect(d.under()).toHaveLength(10));
  d.press(d.tick("Triangle"));
  d.press(d.target.querySelector("[data-others]"));
  d.press(d.fold("Bass drum"));
  expect(d.seen().map((r) => [r.classList.contains("off"), r.querySelector(".out")!.textContent, r.querySelector<HTMLElement>(".tag")!.hidden])).toEqual(Array(4).fill([true, "Left out", true]));
  d.press(d.seen()[0].querySelector("input"));
  expect(d.target.querySelector<HTMLInputElement>('[data-row="Bass drum"] input')!.indeterminate).toBe(true);
});
