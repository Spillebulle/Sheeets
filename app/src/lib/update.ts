// Whether there is a newer app, and what to say about it.  Pure functions;
// `updater.svelte.ts` is what asks GitHub and the app's own side.
//
// Only the desktop and Android apps have anything to update: in a browser the
// interface is the server's and is always its newest.

export const LATEST = "https://api.github.com/repos/Spillebulle/Sheeets/releases/latest";

/** A release as it is offered: its version and the files it carries. */
export type Release = { version: string; page: string; files: string[] };

/** What the app's own side says can be done here (`src-tauri/src/update.rs`). */
export type Means = { how: "install" | "file" | "page"; file: string | null; url: string };

const triple = (version: string): number[] | null => {
  const found = /^(\d+)\.(\d+)\.(\d+)$/.exec(version);
  return found ? found.slice(1).map(Number) : null;
};

/** True when `a` is a later version than `b`.  Anything that is not three
 *  numbers is never later: it is not a release of this app. */
export function newer(a: string, b: string): boolean {
  const x = triple(a), y = triple(b);
  if (!x || !y) return false;
  const at = x.findIndex((n, i) => n !== y[i]);
  return at >= 0 && x[at] > y[at];
}

/** GitHub's answer as a release, or null where it is not one to offer. */
export function readRelease(answer: unknown): Release | null {
  const a = answer as { tag_name?: unknown; html_url?: unknown; draft?: unknown; prerelease?: unknown; assets?: unknown } | null;
  if (!a || typeof a.tag_name !== "string" || a.draft || a.prerelease) return null;
  const version = a.tag_name.replace(/^v/, "");
  if (!triple(version)) return null;
  const files = (Array.isArray(a.assets) ? a.assets : []).map((f) => String((f as { name?: unknown }).name ?? ""));
  return {
    version, files,
    page: typeof a.html_url === "string" && a.html_url.startsWith("https://github.com/") ? a.html_url
      : `https://github.com/Spillebulle/Sheeets/releases/tag/v${version}`,
  };
}

/** What can really be offered: a file the release does not carry (a build
 *  that failed) is not, and the release's page is shown instead. */
export function offer(release: Release, means: Means): Means {
  return means.file && !release.files.includes(means.file) ? { how: "page", file: null, url: release.page } : means;
}

export const WEEK = 7 * 24 * 3600 * 1000;
/** How old an answer may be before an app that was left open asks again. */
export const STALE = 12 * 3600 * 1000;

/** "Not now" is for one version and for a week. */
export function putOff(kept: string | null, version: string, now: number): boolean {
  const [which, until] = (kept ?? "").split(" ");
  return which === version && now < Number(until);
}

/** Whether an installer may take the screen here.  Never over a piece on the
 *  stand, and never over work in the editor: the app is closed by an update. */
export function mayInterrupt(route: string | undefined): boolean {
  return !["view", "play", "edit", "proof", "piece"].includes(route ?? "");
}

export function percent(done: number, total: number): number | null {
  return total > 0 ? Math.min(100, Math.floor((done / total) * 100)) : null;
}
