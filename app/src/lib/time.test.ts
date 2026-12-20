import { describe, expect, it } from "vitest";
import { full, relative } from "./time";

// What the functions said before their formatters were kept (2026-12-11).
const before = {
  relative(seconds: number | null | undefined, now = Date.now() / 1000): string {
    if (!seconds) return "never";
    const ago = Math.max(0, now - seconds);
    if (ago < 60) return "just now";
    if (ago < 3600) return `${Math.floor(ago / 60)} min ago`;
    if (ago < 86400) return `${Math.floor(ago / 3600)} h ago`;
    return new Date(seconds * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  },
  full(seconds: number | null | undefined): string {
    return seconds ? new Date(seconds * 1000).toLocaleString("en-GB") : "";
  },
};

describe("dates and times read as they did", () => {
  const now = 1_797_000_000;
  // every few hours over twelve years, odd seconds and fractions included, and the edges
  const times = [0, null, undefined, 1, now, now - 59, now - 60, now - 3599, now - 3600, now - 86399, now - 86400];
  for (let t = now - 12 * 365 * 86400; t < now + 86400 * 30; t += 3 * 3600 + 1234.567) times.push(t);
  // 35,000 dates through toLocaleDateString: 1-2 s alone, past the 5 s default with 105 files at once
  it("relative", () => { for (const t of times) expect(relative(t, now)).toBe(before.relative(t, now)); }, 30_000);
  it("full", () => { for (const t of times) expect(full(t)).toBe(before.full(t)); });
  it("now, by the clock", () => {
    const t = Date.now() / 1000 - 5 * 86400;
    expect(relative(t)).toBe(before.relative(t));
    expect(full(t)).toBe(before.full(t));
  });
});
