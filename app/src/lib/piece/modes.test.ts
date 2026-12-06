import { describe, expect, it } from "vitest";
import { MODE_NAMES, modeKey, modeKeyName, modesFor, settledMode } from "./modes";

const key = (k: string, o: object = {}) => ({ key: k, altKey: false, ctrlKey: false, metaKey: false, shiftKey: false, ...o });

describe("modes", () => {
  it("Alt and a digit change mode and nothing else does", () => {
    expect(modeKey(key("2", { altKey: true }))).toBe("edit");
    expect(modeKey(key("1", { altKey: true }))).toBe("play");
    expect(modeKey(key("3", { altKey: true }))).toBe("check");
    expect(modeKey(key("2"))).toBeNull();
    expect(modeKey(key("2", { altKey: true, ctrlKey: true }))).toBeNull();
    expect(modeKey(key("4", { altKey: true }))).toBeNull();
  });
  it("in Edit Alt and a digit are tuplets, and Alt+Shift and a digit change mode", () => {
    expect(modeKey(key("3", { altKey: true }), true)).toBeNull();
    expect(modeKey(key("1", { altKey: true }), true)).toBeNull();
    // Shift makes the key "!" or "#" by layout: its place is read
    expect(modeKey(key("!", { altKey: true, shiftKey: true, code: "Digit1" }), true)).toBe("play");
    expect(modeKey(key("#", { altKey: true, shiftKey: true, code: "Digit3" }), true)).toBe("check");
    expect(modeKey(key("\"", { altKey: true, shiftKey: true, code: "Digit2" }))).toBe("edit");
    expect(modeKey(key("4", { altKey: true, shiftKey: true, code: "Digit4" }), true)).toBeNull();
  });
  it("the buttons name the key that works in the mode shown", () => {
    expect(modeKeyName("play", "edit")).toBe("Alt+Shift+1");
    expect(modeKeyName("check", "play")).toBe("Alt+3");
  });
  it("a piece with no original has no Check and is shown in Play when Check is asked for", () => {
    expect(modesFor({ scan_pages: 0, current_version_id: "v" })).toEqual(["play", "edit"]);
    expect(settledMode("check", { scan_pages: 0, current_version_id: "v" })).toBe("play");
  });
  it("a piece not read yet is only played", () => {
    expect(settledMode("edit", { scan_pages: 3, current_version_id: null })).toBe("play");
    expect(modesFor({ scan_pages: 3, current_version_id: null })).toEqual(["play"]);
  });
  it("a read piece with an original offers all three and keeps the mode asked for", () => {
    expect(modesFor({ scan_pages: 3, current_version_id: "v" })).toEqual(["play", "edit", "check"]);
    expect(settledMode("check", { scan_pages: 3, current_version_id: "v" })).toBe("check");
  });
  it("a card in a set list is only played", () => expect(modesFor({ card: true })).toEqual(["play"]));
  it("a card shows Play whatever mode is asked for", () => expect(settledMode("edit", { card: true })).toBe("play"));
  it("the modes are named", () => expect(MODE_NAMES).toEqual({ play: "Play", edit: "Edit", check: "Check" }));
});
