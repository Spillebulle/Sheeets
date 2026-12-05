import { describe, expect, it, vi } from "vitest";
import type { Api } from "./api";
import { off, offer, probe, run, summary } from "./measure.svelte";
import { forgetPages, picture, pictureNow } from "./pages";

/** An api that only counts what it is asked: a run that takes nothing asks nothing. */
function fakeApi(): Api {
  const record = (method: string) => async (path: string) => { fakeApi.calls.push(`${method} ${path}`); return {}; };
  return { get: record("GET"), post: record("POST"), put: record("PUT"), del: record("DELETE"), request: record("REQUEST") } as unknown as Api;
}
fakeApi.calls = [] as string[];

describe("the measuring run", () => {
  it("the results give a median and a 95th percentile for each action and switch", () => {
    // Nearest rank: the 95th percentile of five samples is the largest.
    const text = summary({ version: "0.6.2" }, [{ switch: "asis", action: "turn", ms: [10, 12, 11, 40, 13] }]);
    expect(text).toMatch(/turn\s+As it is\s+median 12 ms\s+p95 40 ms\s+n 5/);
  });

  it("the results name no piece and no file", () => expect(summary({ version: "0.6.2" }, [])).not.toMatch(/Measuring run|\.pdf|\.musicxml/));

  it("the results begin with the facts of the device", () => {
    const text = summary({ version: "0.6.2", cores: "8" }, []);
    expect(text.split("\n").slice(0, 2)).toEqual(["version: 0.6.2", "cores: 8"]);
  });

  it("nothing is switched off outside a run", () => expect(Object.values(off).every((v) => v === false)).toBe(true));

  it("a screen's probe is withdrawn when it goes", async () => {
    const gone = offer({ noop: async () => {} }); gone();
    expect(await run(fakeApi(), () => {}, () => false)).toBe("No screen offers a probe: open a piece first.");
    expect(fakeApi.calls).toHaveLength(0);
  });

  it("two screens offering at once are merged by method, and withdrawing one restores the other's", () => {
    const stand = { turn: async () => {}, noop: async () => {} }, edit = { write: async () => {}, noop: async () => {} };
    const goneStand = offer(stand); const goneEdit = offer(edit);
    expect([probe()!.turn, probe()!.write, probe()!.noop]).toEqual([stand.turn, edit.write, edit.noop]);
    goneEdit(); expect([probe()!.write, probe()!.noop]).toEqual([undefined, stand.noop]);
    goneStand(); expect(probe()).toBeNull();
  });

  it("a cold open gives back the pictures it forgets, and one still on its way is not kept", async () => {
    let made = 0;
    const revoked: string[] = [];
    const urls = URL as unknown as { createObjectURL: (b: Blob) => string; revokeObjectURL: (u: string) => void };
    const was = { create: urls.createObjectURL, revoke: urls.revokeObjectURL };
    urls.createObjectURL = () => `blob:page-${++made}`;
    urls.revokeObjectURL = (u) => { revoked.push(u); };
    vi.stubGlobal("Image", class { src = ""; decoding = ""; naturalWidth = 10; naturalHeight = 14; decode() { return Promise.resolve(); } });
    let letGo = () => {};
    const api = { request: async (_m: string, path: string) => {
      if (path === "/late") await new Promise<void>((done) => { letGo = done; });
      return { blob: async () => new Blob(["<svg/>"]) };
    } } as unknown as Api;
    try {
      await picture(api, "/one");
      const late = picture(api, "/late");
      forgetPages();
      expect(revoked).toEqual(["blob:page-1"]);
      expect(pictureNow("/one")).toBeNull();
      letGo(); await late; await Promise.resolve();
      expect(pictureNow("/late")).toBeNull();
      expect(revoked).toEqual(["blob:page-1", "blob:page-2"]);
    } finally {
      urls.createObjectURL = was.create; urls.revokeObjectURL = was.revoke;
      vi.unstubAllGlobals();
    }
  });
});
