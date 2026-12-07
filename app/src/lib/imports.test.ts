import { expect, test } from "vitest";
import { APPS, importProgress, sending, summaryLines, type Import } from "./imports";

const base: Import = {
  id: "i1", app: "mobilesheets", app_name: "MobileSheets", filename: "x.msb", read: "", state: "running",
  stage: "Bringing in the pieces", done: 3, total: 12, error: "", created: 0, finished: null, summary: {},
};

test("MobileSheets is the app read now, and the others say what to do instead", () => {
  expect(APPS.filter((a) => a.ready).map((a) => a.id)).toEqual(["mobilesheets"]);
  expect(APPS[0].how).toContain("Backup Library");
  for (const app of APPS.filter((a) => !a.ready)) expect(app.how).toMatch(/^Not yet\./);
});

test("an import's bar fills only with a known count", () => {
  expect(importProgress(base)).toEqual({ label: "Bringing in the pieces · 3 of 12", fraction: 0.25 });
  expect(importProgress({ ...base, total: null, done: null, stage: "Reading the backup" }).fraction).toBeNull();
  expect(importProgress({ ...base, state: "failed", error: "This is not a MobileSheets backup (.msb)." }).label)
    .toBe("Failed: This is not a MobileSheets backup (.msb).");
  expect(importProgress({ ...base, state: "done" }).fraction).toBe(1);
});

test("what has gone up is said in megabytes", () => {
  expect(sending(2 ** 20 * 1.5, 2 ** 20 * 3)).toBe("Sending the backup · 1.5 of 3.0 MB");
  expect(sending(2 ** 20 * 150, 2 ** 20 * 176)).toBe("Sending the backup · 150 of 176 MB");
});

test("the summary says what came in and everything that did not, with why", () => {
  const { brought, left } = summaryLines({
    songs: 6, pieces: 5, already: 0, setlists: 2, entries: 3, entries_left_out: 1, jobs: 5,
    annotations: 5, placed: 4, markings: 4, kinds: { pen: 1, stamp: 2, shape: 1 },
    skipped: [{ title: "Words Only", why: "it is a text or ChordPro file, which Sheeets cannot show" }],
    not_brought: [{ what: "recording", why: "Sheeets keeps no recordings", count: 1 },
      { what: "cropped page", why: "shown whole, as Sheeets does not crop an original", count: 3 }],
  });
  expect(brought).toEqual([
    "5 pieces made from 6 songs.",
    "2 set lists with 3 entries, in their order.",
    "4 of 5 annotations placed on the originals (1 pen drawing, 2 stamps, 1 shape), as 4 markings.",
    "5 pieces waiting to be read.",
  ]);
  expect(left).toEqual([
    "Words Only: not brought in, because it is a text or ChordPro file, which Sheeets cannot show.",
    "1 set list entry left out: its song was not brought in.",
    "1 recording: Sheeets keeps no recordings.",
    "3 cropped pages: shown whole, as Sheeets does not crop an original.",
  ]);
});

test("a library sent again says what was left as it was", () => {
  const { brought } = summaryLines({ songs: 2, pieces: 0, already: 2, setlists: 0, setlists_already: 1 });
  expect(brought[0]).toBe("0 pieces made from 2 songs; 2 songs brought in before were left as they were.");
  expect(brought[1]).toBe("0 set lists with 0 entries, in their order; 1 set list brought in before left as it was.");
});
