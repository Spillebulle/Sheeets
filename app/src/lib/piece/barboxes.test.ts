import { describe, expect, it } from "vitest";
import { BarBoxes } from "./barboxes.svelte";

const box = (page: number) => ({ P1: { "0": [page, 0, 0, 1, 1] as [number, number, number, number, number] } });

describe("where the bars are on the original", () => {
  it("are asked again for a new version, though Checking is already on it", async () => {
    const asked: string[] = [];
    const b = new BarBoxes(async (v) => { asked.push(v); return box(v === "v4" ? 1 : 2); });
    await b.want("v4");
    await b.want("v4");
    await b.want("v5");            // the version a choice that put a bar in made
    expect([asked, b.of, b.boxes.P1["0"][0]]).toEqual([["v4", "v5"], "v5", 2]);
  });

  it("drop an answer for a version no longer wanted", async () => {
    let free: () => void = () => {};
    const b = new BarBoxes((v) => v === "v4" ? new Promise((done) => { free = () => done(box(1)); }) : Promise.resolve(box(2)));
    const first = b.want("v4");
    await b.want("v5");
    free(); await first;
    expect([b.of, b.boxes.P1["0"][0]]).toEqual(["v5", 2]);
  });

  it("are asked again after a failure", async () => {
    let calls = 0;
    const b = new BarBoxes(async () => { if (++calls === 1) throw new Error("502"); return box(3); });
    await b.want("v6");
    await b.want("v6");
    expect([calls, b.of]).toEqual([2, "v6"]);
  });
});
