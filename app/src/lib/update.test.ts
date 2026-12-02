import { describe, expect, it } from "vitest";
import { mayInterrupt, newer, offer, percent, putOff, readRelease, WEEK, type Means } from "./update";

const answer = {
  tag_name: "v0.2.0", draft: false, prerelease: false,
  html_url: "https://github.com/Spillebulle/Sheeets/releases/tag/v0.2.0",
  assets: [{ name: "sheeets-0.2.0.apk" }, { name: "sheeets-setup-0.2.0-x64.exe" }],
};

describe("a newer version", () => {
  it("is compared number by number, not letter by letter", () => {
    expect(newer("0.1.10", "0.1.9")).toBe(true);
    expect(newer("1.0.0", "0.9.9")).toBe(true);
    expect(newer("0.1.1", "0.1.1")).toBe(false);
    expect(newer("0.1.0", "0.1.1")).toBe(false);
  });

  it("is never something that is not a version", () => {
    for (const odd of ["", "latest", "1.2", "1.2.3-beta", "1.2.3/../x"]) expect(newer(odd, "0.0.1")).toBe(false);
  });
});

describe("GitHub's answer", () => {
  it("is a release with its version, its page and its files", () => {
    expect(readRelease(answer)).toEqual({ version: "0.2.0", page: answer.html_url, files: ["sheeets-0.2.0.apk", "sheeets-setup-0.2.0-x64.exe"] });
  });

  it("is nothing to offer where it is a draft, a trial or no release at all", () => {
    for (const odd of [null, {}, { message: "rate limit" }, { ...answer, draft: true }, { ...answer, prerelease: true }, { ...answer, tag_name: "nightly" }]) {
      expect(readRelease(odd)).toBeNull();
    }
  });

  it("links to GitHub and nowhere else", () => {
    expect(readRelease({ ...answer, html_url: "javascript:alert(1)" })?.page).toBe(answer.html_url);
  });
});

describe("what is offered", () => {
  const apk: Means = { how: "install", file: "sheeets-0.2.0.apk", url: "https://github.com/x" };
  it("is the file for this device where the release has it", () => {
    expect(offer(readRelease(answer)!, apk)).toEqual(apk);
  });
  it("is the release's page where it does not", () => {
    expect(offer({ ...readRelease(answer)!, files: [] }, apk)).toEqual({ how: "page", file: null, url: answer.html_url });
  });
});

describe("the notice", () => {
  it("stays away for a week after Not now, and comes back for the version after", () => {
    const kept = `0.2.0 ${1000 + WEEK}`;
    expect(putOff(kept, "0.2.0", 2000)).toBe(true);
    expect(putOff(kept, "0.2.0", 1001 + WEEK)).toBe(false);
    expect(putOff(kept, "0.2.1", 2000)).toBe(false);
    expect(putOff(null, "0.2.0", 0)).toBe(false);
    expect(putOff("nonsense", "nonsense", 0)).toBe(false);
  });

  it("never lets an installer take the screen from a piece being played or edited", () => {
    for (const busy of ["view", "play", "edit", "proof"]) expect(mayInterrupt(busy)).toBe(false);
    expect(mayInterrupt("library")).toBe(true);
    expect(mayInterrupt("settings")).toBe(true);
  });

  it("says how far a download is only where its size is known", () => {
    expect(percent(50, 200)).toBe(25);
    expect(percent(200, 200)).toBe(100);
    expect(percent(50, 0)).toBeNull();
  });
});
