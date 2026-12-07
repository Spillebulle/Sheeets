import { describe, expect, it } from "vitest";
import { Api } from "../api";
import { keepAll, printsOf } from "./keep";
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

/** A library of one piece (`p`, version `v`) in one set list (`L`) whose own
 *  setting is the rest signs, with these common settings. */
function library(common: Record<string, unknown> = {}) {
  const went: string[] = [];
  const answers: Record<string, unknown> = {
    "/api/pieces": [{ id: "p", title: "A", current_version_id: "v" }],
    "/api/setlists": [{ id: "L", name: "Set", items: [{ piece_id: "p" }] }],
    "/api/setlists/L": { id: "L", name: "Set", items: [{ piece_id: "p" }] },
    "/api/pieces/p": { id: "p", title: "A", current_version_id: "v", scan_pages: 0 },
    "/api/pieces/p/versions": [],
    "/api/viewer-settings": { common, setlists: { L: { restStyle: "signs" } }, pieces: {} },
  };
  const api = new Api("", () => "t", () => {}, async (path) => {
    went.push(path);
    if (path.endsWith(".zip")) return new Response(new Uint8Array([0x50, 0x4b, 3, 4]));
    if (path.includes("/annotations")) return new Response(JSON.stringify({ cursor: 0, added: [], removed: [] }));
    return new Response(JSON.stringify(answers[path] ?? {}));
  });
  const local = { has: () => false, paths: () => [], prune: async () => {} } as unknown as Local;
  return { api, local, went };
}
/** The two shapes guessed for a device that has seen no screen of its own (`link.shapes`). */
const GUESSED = [{ width: 800, height: 1280 }, { width: 1280, height: 800 }];

describe("keeping the library on this device", () => {
  it("keeps all a device that has opened nothing needs to draw a set list's pages with no network", async () => {
    // The set list played offline on a new device (NOTES, "After the merge",
    // 2026-12-07) is drawn by this device's own editor: its code, what a
    // version's editor is given, and the index of the print in force alone
    // and in the set list.  No drawn page is kept, and none is needed.
    const { api, local, went } = library();
    expect(await keepAll(api, local, GUESSED, () => {}, () => false)).toBe(true);
    expect(went).toEqual(expect.arrayContaining(["/desk/sheeets.zip", "/api/versions/v/edit/desk",
      "/api/versions/v/view/s2100x3350?instruments=lines", "/api/versions/v/view/s2100x3350?instruments=lines&reststyle=signs"]));
  });
  it("keeps the same prints whichever shapes it guessed, where the paper is a sheet and not the window", async () => {
    // the built-in paper is 10x16: the screen's shape does not change the print
    const shapes = (sets: { width: number; height: number }[]) => printsOf("p", { common: {}, setlists: { L: { restStyle: "signs" } }, pieces: {} },
      [{ id: "L", name: "Set", items: [{ piece_id: "p" }] }] as never, sets);
    expect(shapes(GUESSED)).toEqual(shapes([{ width: 600, height: 960 }]));
    expect(shapes(GUESSED)).toEqual(["s2100x3350?instruments=lines", "s2100x3350?instruments=lines&reststyle=signs"]);
  });
  it("keeps an index for each way the device is held where the paper is the window", async () => {
    const { api, local, went } = library({ profile: "window" });
    await keepAll(api, local, GUESSED, () => {}, () => false);
    const indexes = went.filter((path) => path.startsWith("/api/versions/v/view/"));
    expect(new Set(indexes.map((path) => path.split("?")[0])).size).toBe(2);
  });
  it("goes on where the server has no editor to run here", async () => {
    // the catch covered only reading the answer, so a 404 on the zip stopped the whole run (Task 9 review, fix round 1)
    const { api, local, went } = server(() => new Response("no such file", { status: 404 }));
    expect(await keepAll(api, local, [{ width: 800, height: 1280 }], () => {}, () => false)).toBe(true);
    expect(went).toContain("/api/viewer-settings");
  });
});
