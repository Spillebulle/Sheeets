import { describe, expect, it } from "vitest";
import { Owner } from "./owner";

describe("one place plays the keyboard at a time", () => {
  it("gives it to the last to claim it, and back to the one before when that lets go", () => {
    const o = new Owner<string>(), heard: string[] = [];
    const tab = o.claim("tab", (on) => heard.push(`tab ${on}`));
    const play = o.claim("play", (on) => heard.push(`play ${on}`));
    expect([o.holds("tab"), o.holds("play")]).toEqual([false, true]);
    play();
    expect(o.current).toBe("tab");
    tab();
    expect(o.current).toBe(null);
    expect(heard).toEqual(["tab true", "tab false", "play true", "play false", "tab true", "tab false"]);
  });
  it("is never held twice by one, however often it claims", () => {
    const o = new Owner<string>();
    o.claim("play"); o.claim("tab"); o.claim("play");
    expect(o.count).toBe(2);
    expect(o.current).toBe("play");
  });
  it("lets one that does not have it go without telling the one that has", () => {
    const o = new Owner<string>(), heard: string[] = [];
    const tab = o.claim("tab", (on) => heard.push(`tab ${on}`));
    o.claim("play", (on) => heard.push(`play ${on}`));
    tab();
    tab();
    expect(o.current).toBe("play");
    expect(heard).toEqual(["tab true", "tab false", "play true"]);
  });
});
