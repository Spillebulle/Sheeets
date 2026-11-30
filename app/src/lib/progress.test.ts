import { describe, expect, it } from "vitest";
import { describe as describeJob, type Job } from "./progress";

const base: Job = {
  id: "j", piece_id: "p", state: "running", stage: "", done: null, total: null,
  last_line: "", error: "", version_id: null, created: 0, finished: null,
};

describe("describe(job)", () => {
  it("an unknown total gives no fraction", () => {
    const shown = describeJob({ ...base, stage: "Reading with copisteria" });
    expect(shown.fraction).toBeNull();
    expect(shown.label).toBe("Reading with copisteria");
  });

  it("a known count gives a fraction and says it", () => {
    const shown = describeJob({ ...base, stage: "Checking with audiveris", done: 4, total: 6 });
    expect(shown.fraction).toBeCloseTo(4 / 6);
    expect(shown.label).toBe("Checking with audiveris · 4 of 6");
  });

  it("a failed job shows its reason", () => {
    const shown = describeJob({ ...base, state: "failed", error: "copisteria found no music on page001.png" });
    expect(shown.label).toBe("Failed: copisteria found no music on page001.png");
    expect(shown.fraction).toBeNull();
  });

  it("a queued job that was running before a restart reads as queued", () => {
    const shown = describeJob({ ...base, state: "queued", stage: "Reading with copisteria", done: 3, total: 6 });
    expect(shown.label).toBe("Queued");
    expect(shown.fraction).toBeNull();
  });

  it("a done job is done", () => {
    expect(describeJob({ ...base, state: "done", version_id: "v" })).toEqual({ label: "Done", fraction: 1 });
  });
});
