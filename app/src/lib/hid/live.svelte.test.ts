// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { m32Auto } from "./live.svelte";

describe("whether the M32's buttons connect without being asked", () => {
  it("connects in the desktop app with nothing set: the owner tried 0.8.0 without pressing Connect and saw no light and no screen", () => {
    expect(m32Auto("desktop", null)).toBe(true);
    expect(m32Auto("desktop", "1")).toBe(true);
  });
  it("stays off where Disconnect was pressed", () => {
    expect(m32Auto("desktop", "0")).toBe(false);
    expect(m32Auto("browser", "0")).toBe(false);
  });
  it("looks for an allowed keyboard in a browser (no chooser is shown without a press)", () => {
    expect(m32Auto("browser", null)).toBe(true);
    expect(m32Auto("browser", "1")).toBe(true);
  });
  it("never where there is no way to the keyboard", () => {
    expect(m32Auto("none", "1")).toBe(false);
  });
});
