import { describe, expect, it, vi } from "vitest";
import type { Api } from "./api";
import { off, offer, PER_ROUND, PINCH_SCALES, pinchSteps, probe, ROUNDS, run, schedule, summary, SWITCHES, type SwitchId } from "./measure.svelte";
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

  describe("the switches take turns", () => {
    const ids = SWITCHES.map((s) => s.id);
    const order = schedule(ids);
    const rounds = (warm: boolean) => [...new Set(order.filter((b) => b.warm === warm).map((b) => b.round))]
      .map((r) => order.filter((b) => b.round === r).map((b) => b.switch));

    it("a warm-up round comes first and is the only one thrown away", () => {
      expect(order.slice(0, ids.length).every((b) => b.warm && b.round === 0)).toBe(true);
      expect(order.slice(ids.length).some((b) => b.warm)).toBe(false);
      expect(rounds(true)).toEqual([ids]);
    });

    it("every round tries every switch once", () => {
      const measured = rounds(false);
      expect(measured).toHaveLength(ROUNDS);
      for (const r of measured) expect([...r].sort()).toEqual([...ids].sort());
    });

    it("no switch keeps its place from round to round, and none is first in more than one", () => {
      // On the owner's tablet (0.6.3-beta.5) the switch run first was the
      // slowest row even where it could change nothing: write 580 ms against
      // 401 with only the turn animation off.
      const measured = rounds(false);
      for (const id of ids) expect(new Set(measured.map((r) => r.indexOf(id))).size).toBe(ROUNDS);
      const firsts = measured.map((r) => r[0]);
      expect(new Set(firsts).size).toBe(ROUNDS);
    });

    it("with the switches of a smaller build it still turns", () => {
      const few: SwitchId[] = ["asis", "no-markings", "no-animation"];
      const measured = schedule(few).filter((b) => !b.warm);
      expect(measured.map((b) => b.switch)).toEqual(["no-markings", "no-animation", "asis", "no-animation", "asis", "no-markings", "asis", "no-markings", "no-animation"]);
    });

    it("over the rounds each switch gets the samples one long turn each gave before", () => {
      const n = (k: number) => k * ROUNDS;
      expect([n(PER_ROUND.cold), n(PER_ROUND.warm), n(PER_ROUND.turns), n(PER_ROUND.modes) * 2, n(PER_ROUND.checks), n(PER_ROUND.checkTurns),
        n(PER_ROUND.writes), n(PER_ROUND.undos), n(PER_ROUND.pinches), n(PER_ROUND.noops)]).toEqual([3, 3, 12, 6, 3, 12, 6, 6, 12, 6]);
    });
  });

  describe("the pinch's scales", () => {
    // Task 21 gave every round the steps 1.3 to 2.2, where the 0.6.2 baseline's
    // one long turn went 1.1 to 2.2 by 0.1, so the pinch row could not be read
    // against the baseline (final review).
    const round = (r: number) => pinchSteps(r).measured.map((x) => Math.round(x * 10) / 10);
    it("over the rounds are the baseline's, 1.1 to 2.2 by 0.1, each once", () => {
      const all = Array.from({ length: ROUNDS }, (_, k) => round(k + 1)).flat();
      expect(all).toEqual([1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2.0, 2.1, 2.2]);
    });
    it("each round is led in, unmeasured, from the step before its first, so every measured step is 0.1 as in the baseline", () => {
      expect([pinchSteps(1).from, pinchSteps(2).from, pinchSteps(3).from].map((x) => Math.round(x * 10) / 10)).toEqual([1, 1.4, 1.8]);
      expect(round(0)).toEqual(round(1));            // the warm-up round, thrown away
    });
    it("are said in the results' header", () => {
      expect(summary({ "pinch scales": PINCH_SCALES }, [])).toContain("pinch scales: 1.1 to 2.2 by 0.1");
    });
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
