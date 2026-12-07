// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { clearToken, loadToken, saveToken } from "./session";

afterEach(() => vi.restoreAllMocks());

describe("session", () => {
  it("keeps the token between loads", () => {
    saveToken("abc");
    expect(loadToken()).toBe("abc");
    clearToken();
    expect(loadToken()).toBeNull();
  });

  it("a blocked storage counts as signed out", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
    expect(() => saveToken("abc")).not.toThrow();
    expect(loadToken()).toBeNull();
  });
});
