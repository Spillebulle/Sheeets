// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { external } from "./external";

function link(): HTMLAnchorElement {
  const a = document.createElement("a");
  a.href = "https://github.com/Spillebulle/Sheeets/releases/latest";
  return a;
}

describe("a link that leaves the interface", () => {
  it("is left to the browser in a browser", () => {
    const open = vi.fn(async () => {});
    const a = link();
    external(a, { shell: false, open });
    const click = new MouseEvent("click", { cancelable: true });
    a.dispatchEvent(click);
    expect(open).not.toHaveBeenCalled();
    expect(click.defaultPrevented).toBe(false);
  });

  it("is handed to the system's browser in the app", () => {
    const open = vi.fn(async () => {});
    const a = link();
    const action = external(a, { shell: true, open });
    const click = new MouseEvent("click", { cancelable: true });
    a.dispatchEvent(click);
    expect(open).toHaveBeenCalledWith("https://github.com/Spillebulle/Sheeets/releases/latest");
    expect(click.defaultPrevented).toBe(true);
    action.destroy();
    a.dispatchEvent(new MouseEvent("click", { cancelable: true }));
    expect(open).toHaveBeenCalledTimes(1);
  });
});
