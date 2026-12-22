// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { sheetOver } from "./sheet";

const row = (name: string) => () => { const el = document.createElement("div"); el.id = name; el.textContent = name; return el; };
const box = (bottom: number) => ({ bottom }) as DOMRect;
let list: HTMLElement;

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("requestAnimationFrame", (f: () => void) => setTimeout(f, 22));
  vi.stubGlobal("cancelAnimationFrame", (n: number) => clearTimeout(n));
  document.body.innerHTML = `<div><div class="card list"></div></div>`;
  list = document.querySelector(".list")!;
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });
const laid = () => document.querySelector<HTMLElement>(".ahead");

test("a sheet is unseen until it is shown, and holds its rows in their order without their ids", () => {
  const sheet = sheetOver(list, ["a", "b", "c"].map(row), { group: 2 });
  vi.runAllTimers();
  expect(laid()!.textContent).toBe("abc");
  expect(laid()!.style.opacity).toBe("0");
  expect(laid()!.querySelector("[id]")).toBeNull();
  expect(sheet.show()).toBe(true);
  expect(laid()!.style.opacity).toBe("1");
  sheet.drop();
  expect(laid()).toBeNull();
});

test("a finger lifted before the rows are all on is shown nothing", () => {
  const sheet = sheetOver(list, ["a", "b", "c"].map(row), { group: 1 });
  vi.advanceTimersByTime(50);
  expect(laid()).not.toBeNull();
  expect(sheet.show()).toBe(false);
  expect(laid()!.style.opacity).toBe("0");
});

test("a row that cannot be copied leaves no sheet, not one with a row missing", () => {
  const sheet = sheetOver(list, [row("a"), () => null, row("c")]);
  vi.runAllTimers();
  expect(laid()).toBeNull();
  expect(sheet.show()).toBe(false);
});

test("a sheet shorter than the list it covers is not shown: the old rows would be seen under it", () => {
  const sheet = sheetOver(list, [row("a")]);
  list.getBoundingClientRect = () => box(500);
  vi.advanceTimersByTime(30);
  laid()!.getBoundingClientRect = () => box(300);
  vi.runAllTimers();
  expect(sheet.show()).toBe(false);
});

test("a sheet dropped while it is being laid stays away", () => {
  const sheet = sheetOver(list, ["a", "b"].map(row), { group: 1 });
  vi.advanceTimersByTime(25);
  sheet.drop();
  vi.runAllTimers();
  expect(laid()).toBeNull();
  expect(sheet.show()).toBe(false);
});
