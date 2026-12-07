// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// The address of a change of mode is written after the frame, not before it:
// `history.replaceState` was 4.4 ms of every mode press on the tablet (2026-12-08).
describe("replacing the address", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    history.replaceState(null, "", "#/piece/a/play");
  });
  afterEach(() => vi.useRealTimers());

  it("moves the screen at once and writes the address after the next frame", async () => {
    const { replaceRoute, route } = await import("./client.svelte");
    replaceRoute("piece/a/edit");
    expect(route.parts).toEqual(["piece", "a", "edit"]);
    expect(location.hash).toBe("#/piece/a/play");
    await vi.runAllTimersAsync();
    expect(location.hash).toBe("#/piece/a/edit");
  });

  it("writes only the newest of quick changes", async () => {
    const { replaceRoute, route } = await import("./client.svelte");
    replaceRoute("piece/a/edit");
    replaceRoute("piece/a/check");
    expect(route.parts).toEqual(["piece", "a", "check"]);
    await vi.runAllTimersAsync();
    expect(location.hash).toBe("#/piece/a/check");
  });

  it("leaves an address something else changed meanwhile", async () => {
    const { replaceRoute } = await import("./client.svelte");
    replaceRoute("piece/a/edit");
    history.pushState(null, "", "#/library");
    await vi.runAllTimersAsync();
    expect(location.hash).toBe("#/library");
  });
});
