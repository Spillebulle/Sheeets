// @vitest-environment jsdom
// What the device has for the first screen, read before the app is put together.
import { beforeEach, describe, expect, it, vi } from "vitest";

const boot = async (kept: (path: string) => Promise<Response | null>) => {
  vi.resetModules();
  Object.assign(window, { __TAURI_INTERNALS__: {} });
  const client = await import("./client.svelte"), early = await import("./early");
  client.server.base = "http://here"; client.session.token = "t"; client.route.parts = ["library"];
  client.way.kept = kept;
  return { client, early };
};
beforeEach(() => vi.useRealTimers());

describe("the first screen's answers from the copy", () => {
  it("are there when the app is put together, each given once", async () => {
    const { early } = await boot(async (path) => new Response(JSON.stringify(path === "/api/pieces" ? [{ id: "p" }] : { needed: false })));
    await early.readCopy();
    expect(early.takeCopy("/api/setup")).toEqual({ needed: false });
    expect(early.takeCopy("/api/pieces")).toEqual([{ id: "p" }]);
    expect(early.takeCopy("/api/pieces")).toBeNull();
  });
  it("are nobody else's, and nothing where the copy has none", async () => {
    const { client, early } = await boot(async (path) => (path === "/api/pieces" ? new Response("[]") : null));
    await early.readCopy();
    expect(early.takeCopy("/api/setup")).toBeNull();
    client.session.token = "u";
    expect(early.takeCopy("/api/pieces")).toBeNull();
  });
  it("are not waited for where the store does not answer", async () => {
    const { early } = await boot(() => new Promise(() => {}));
    const began = performance.now();
    await early.readCopy();
    expect(performance.now() - began).toBeLessThan(1000);
    expect(early.takeCopy("/api/pieces")).toBeNull();
  });
});
