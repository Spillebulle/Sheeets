import { describe, expect, it } from "vitest";
import type { Api } from "./api";
import { off, offer, probe, run, summary } from "./measure.svelte";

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
});
