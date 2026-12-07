// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import type { Api } from "./api";
import { ACTIONS, breakdowns, describe as said, off, offer, parseOptions, PER_ROUND, PINCH_SCALES, pinchSteps, probe, queryOf, ROUNDS, run, schedule, SMALL_RUN, summary, SWITCHES, WHOLE_RUN, type Action, type Sample, type SwitchId } from "./measure.svelte";
import { drawnBars, markingsFor, writtenNote, type PieceKind } from "./measurepiece";
import { breakdown, line, mean, type Frame, type Script, type Window } from "./trace";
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
  describe("a run of part of the measuring", () => {
    it("an address asks for actions, switches, rounds and the piece, and the rest stays as the whole run", () => {
      const { options, start, problems } = parseOptions("?actions=mode,turn&switches=asis&rounds=1&piece=small&warm=0&start=1&tag=t9");
      expect(problems).toEqual([]);
      expect(start).toBe(true);
      expect(options).toEqual({ ...WHOLE_RUN, actions: ["turn", "mode"], switches: ["asis"], rounds: 1, pieces: ["small"], warm: false, tag: "t9" });
    });
    it("nothing asked is the whole run on both stress pieces, the part first, not started", () => {
      expect(parseOptions("")).toEqual({ options: WHOLE_RUN, start: false, problems: [] });
      expect(WHOLE_RUN.pieces).toEqual(["part", "score"]);
      expect(WHOLE_RUN.actions).toEqual(ACTIONS);
      expect(parseOptions("warm=0&tag=x").options.pieces).toEqual(["part", "score"]);
    });
    it("a partial run measures the part unless it names a piece, and may name several", () => {
      expect(parseOptions("actions=mode").options.pieces).toEqual(["part"]);
      expect(parseOptions("rounds=1").options.pieces).toEqual(["part"]);
      expect(parseOptions("actions=mode&piece=score").options.pieces).toEqual(["score"]);
      expect(parseOptions("actions=mode&piece=both").options.pieces).toEqual(["part", "score"]);
      expect(parseOptions("piece=score,small").options.pieces).toEqual(["score", "small"]);
    });
    it("open stands for both opens, and all for every action", () => {
      expect(parseOptions("actions=open").options.actions).toEqual(["open-cold", "open-warm"]);
      expect(parseOptions("actions=all").options.actions).toEqual(ACTIONS);
    });
    it("what is not understood is said, not guessed at", () => {
      const { problems, options } = parseOptions("actions=mode,fly&rounds=0&piece=huge");
      expect(problems).toHaveLength(3);
      expect(problems[0]).toMatch(/"fly" is not one of/);
      expect(options.actions).toEqual(["mode"]);
      expect([options.rounds, options.pieces]).toEqual([ROUNDS, ["part"]]);
    });
    it("the options go back to an address and come again the same", () => {
      const o = { ...WHOLE_RUN, actions: ["write", "undo"] as Action[], switches: ["asis", "no-markings"] as SwitchId[], rounds: 2, keep: true, trace: false, tag: "x" };
      const back = parseOptions(queryOf(o, true));
      expect(back.options).toEqual(o);
      expect(back.start).toBe(true);
      expect(queryOf(WHOLE_RUN)).toBe("");
      for (const pieces of [["score"], ["part", "score"], ["small"]] as PieceKind[][]) {
        const one = { ...o, pieces };
        expect(parseOptions(queryOf(one)).options).toEqual(one);
      }
      expect(queryOf({ ...WHOLE_RUN, pieces: ["score"] })).toBe("piece=score");
    });
    it("are said in a line with the results", () => {
      expect(said(WHOLE_RUN)).toBe("pieces part, score; actions all; switches all; 3 rounds after a warm-up round");
      expect(said({ ...SMALL_RUN, actions: ["mode"], rounds: 1, warm: false })).toBe("piece small; actions mode; switches all; 1 round, no warm-up");
    });
    it("without the warm-up the first round is measured", () => {
      const order = schedule(["asis", "no-markings"], 1, false);
      expect(order).toEqual([{ round: 1, warm: false, switch: "asis" }, { round: 1, warm: false, switch: "no-markings" }]);
    });
    it("a fourth round pinches at the first round's scales again", () => {
      expect(pinchSteps(4)).toEqual(pinchSteps(1));
    });
  });

  describe("where the time went", () => {
    const script = (fn: string, ms: number, forced = 0): Script => ({ invoker: "FrameRequestCallback", type: "user-callback", fn, url: "http://x/assets/index-abc.js", pos: 120, ms, forced, pause: 0 });
    // A frame of 100 ms from 1000: script to 1060, rendering steps from 1060 to 1070, style and layout to 1100.
    const frame: Frame = { start: 1000, ms: 100, render: 1060, layout: 1070, blocking: 50, scripts: [script("flush", 40, 6), script("", 15)] };
    const w: Window = { from: 1000, frames: [frame], marks: [{ name: "page measured", start: 1010, ms: 12 }, { name: "page measured", start: 1050, ms: 8 }],
      requests: [{ path: "/api/x", start: 1001, ms: 30, bytes: 2048 }], ticks: [990, 1000, 1100, 1111, 1122], counts: null };

    it("a long frame is split into script, rendering steps, style and layout, and what is left", () => {
      const b = breakdown(w, 132);
      expect([b.long, b.inLong, b.script, b.forced, b.rendering, b.layout, b.other, b.blocking]).toEqual([1, 100, 55, 6, 10, 30, 5, 50]);
    });
    it("script is put to the function the browser names, else to what called it", () => {
      expect(breakdown(w, 132).top).toEqual([["flush index-abc.js:120", 40], ["FrameRequestCallback index-abc.js:120", 15]]);
    });
    it("every frame is counted, with the longest gap from the press to the end, and the app's own marks are summed by name, with when each first came", () => {
      const b = breakdown(w, 132);
      expect([b.frames, b.longest]).toEqual([3, 100]);
      expect(b.marks).toEqual([["page measured", 2, 20, 10]]);
      expect([b.requests, b.kb]).toEqual([1, 2]);
    });
    it("reads as one line an action", () => {
      const text = line("mode", breakdown(w, 132), { elements: 23456, pages: 5, svgs: 9, canvases: 0, imgs: 2, heapMB: 80 });
      expect(text).toBe("mode       132 ms: 1 long frame 100 ms = script 55 (flush index-abc.js:120 40, FrameRequestCallback index-abc.js:120 15) [forced layout 6]"
        + " + rendering steps 10 + style, layout and paint 30 + other 5; blocking 50; 3 frames, longest 100 ms; app: page measured x2 20 ms @10; 1 requests 2 KB; 23,456 elements, 5 pages, heap 80 MB");
    });
    it("a probe with no long frame says so and still counts its frames", () => {
      expect(line("turn", breakdown({ ...w, frames: [], marks: [], requests: [] }, 30), null)).toBe("turn       30 ms: no long frame; 0 frames, longest 30 ms");
    });
    it("several samples are given as means, under As it is where it ran", () => {
      const b = breakdown(w, 132), none = breakdown({ ...w, frames: [] }, 20);
      expect(mean([b, none])!.inLong).toBe(50);
      const all: Sample[] = [
        { piece: "part", switch: "no-markings", action: "mode", round: 1, at: 0, ms: 132, breakdown: b },
        { piece: "part", switch: "asis", action: "mode", round: 1, at: 0, ms: 20, breakdown: none },
        { piece: "part", switch: "no-markings", action: "turn", round: 1, at: 0, ms: 132, breakdown: b },
        { piece: "score", switch: "asis", action: "turn", round: 1, at: 0, ms: 132, breakdown: b },
      ];
      const lines = breakdowns(all);
      expect(lines[0]).toMatch(/^turn .*[^)]$/);
      expect(lines[1]).toMatch(/^mode +20 ms: no long frame/);
      const part = breakdowns(all, "part");
      expect(part[0]).toMatch(/^part  turn .*\(No markings\)$/);
      expect(breakdowns(all, "score")).toHaveLength(1);
    });
  });

  describe("the stress piece's markings", () => {
    const marks = markingsFor("v1", [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], 13, 3);
    it("are pen strokes, stamps, spans and words on the reading's bars and the original's pages", () => {
      const kinds = new Set(marks.map((m) => `${m.anchor.surface} ${m.kind}`));
      expect([...kinds].sort()).toEqual(["scan ink", "scan span", "scan stamp", "scan text", "score ink", "score span", "score stamp", "score text"]);
      expect(marks.length).toBe(10 * 6 + 5 + 3 + 3 * 14);
    });
    it("every one is as the server keeps it: an id it takes, a layer, an anchor in range", () => {
      const ids = new Set(marks.map((m) => m.id));
      expect(ids.size).toBe(marks.length);
      for (const m of marks) {
        expect(m.id).toMatch(/^[A-Za-z0-9_-]{6,40}$/);
        expect(["mine", "conductor", "practice"]).toContain(m.layer);
        if (m.anchor.surface === "score") { expect(m.anchor.measure).toBeLessThan(10); expect(m.anchor.staff).toBeLessThan(13); expect(m.anchor.version).toBe("v1"); }
        else { expect(m.anchor.page).toBeGreaterThanOrEqual(1); expect(m.anchor.page).toBeLessThanOrEqual(3); }
      }
    });
    it("a written note is a head drawn round and a stem, in threes of x, y and pressure", () => {
      const pts = writtenNote(3);
      expect(pts.length).toBe((15 + 7) * 3);
    });
    it("on a part only drawn bars are marked: none inside a multi-bar rest after its first", () => {
      const doc = new DOMParser().parseFromString(`<score-partwise><part id="P1"><measure/><measure><attributes><measure-style><multiple-rest>3</multiple-rest>`
        + `</measure-style></attributes></measure><measure/><measure/><measure/><measure/></part></score-partwise>`, "application/xml");
      expect(drawnBars(doc)).toEqual([0, 1, 4, 5]);
      expect(drawnBars(doc, 2)).toEqual([0, 4]);
    });
    it("a row of a run of several pieces says its piece", () => {
      expect(summary({}, [{ switch: "asis", action: "turn", ms: [10] }], "score")).toMatch(/^\nscore turn +As it is +median 10 ms/);
    });
  });
});