import { describe, expect, it } from "vitest";
import { Api } from "../api";
import { keepAll } from "./keep";
import type { Local } from "./local";

/** A server with nothing in its library, and this answer for the editor. */
function server(zip: () => Response) {
  const went: string[] = [];
  const api = new Api("", () => "t", () => {}, async (path) => {
    went.push(path);
    if (path.endsWith(".zip")) return zip();
    if (path === "/api/viewer-settings") return new Response(JSON.stringify({}));
    return new Response(JSON.stringify(path === "/api/pieces" || path === "/api/setlists" ? [] : {}));
  });
  const local = { has: () => false, paths: () => [], prune: async () => {} } as unknown as Local;
  return { api, local, went };
}

describe("keeping the library on this device", () => {
  it("goes on where the server has no editor to run here", async () => {
    // the catch covered only reading the answer, so a 404 on the zip stopped the whole run (Task 9 review, fix round 1)
    const { api, local, went } = server(() => new Response("no such file", { status: 404 }));
    expect(await keepAll(api, local, [{ width: 800, height: 1280 }], () => {}, () => false)).toBe(true);
    expect(went).toContain("/api/viewer-settings");
  });
});
