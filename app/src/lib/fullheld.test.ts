import { beforeEach, expect, test, vi } from "vitest";

const asked: boolean[] = [];
vi.mock("./client.svelte", () => ({ shell: true }));
vi.mock("@tauri-apps/api/core", () => ({
  invoke: async (_: string, { on }: { on: boolean }) => { await new Promise((r) => setTimeout(r, 5)); asked.push(on); },
}));

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
let full: typeof import("./fullscreen");
beforeEach(async () => { vi.resetModules(); asked.length = 0; full = await import("./fullscreen"); });

test("a piece that makes way for the next leaves it the whole screen", async () => {
  const first = full.holdFull();
  await full.setFull(true);
  first();                       // (the old goes first, in the same turn)
  const second = full.holdFull();
  await wait(20);
  expect(full.staysFull()).toBe(true);
  second();
  await wait(40);
  expect(asked).toEqual([true, false]);
});

test("a piece opened while the bars are on their way back takes the screen again", async () => {
  const first = full.holdFull();
  await full.setFull(true);
  first();
  await wait(2);
  full.holdFull();
  expect(full.staysFull()).toBe(false);
  expect(await full.setFull(true)).toBe(true);
  expect(full.staysFull()).toBe(true);
});
