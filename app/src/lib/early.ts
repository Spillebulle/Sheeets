// The library's three questions, asked as the app starts when it will open
// on the library with a token in hand, rather than after the server has said
// it needs no setup and the library has mounted.  On the tablet those waited
// for each other: setup 574-653 ms, pieces 725-850, formats 873-900, set
// lists 1226-1266 (resource timing, 2026-12-11).
//
// In the app they are the check behind the copy, which the library shows
// first (`first.ts`): the server's own answers ("no-store", as `Api.get`'s
// "now"), never the copy's in their place.
//
// Asked the way every request is (`way.fetch`: in the app, through its copy,
// which `startCopy` has set up before this is called), but not through `api`:
// a refused token here must not sign anybody out before the server has been
// asked whether it has an account at all.  Anything but an answer is null,
// and the library asks again in the usual way, which says what went wrong.
import { route, server, session, shell, way } from "./client.svelte";

const PATHS = ["/api/pieces", "/api/formats", "/api/setlists"];
/** Older than this, an early answer is not used: the library asks afresh. */
const FRESH = 20_000;

let early: { token: string; base: string; at: number; answers: Map<string, Promise<unknown>> } | null = null;

export function askEarly(): void {
  const token = session.token;
  if (!token || (route.parts[0] ?? "library") !== "library" || (shell && !server.base)) return;
  const base = server.base;
  const headers = { Authorization: `Bearer ${token}` };
  const answers = new Map(PATHS.map((path) => [path, way.fetch(base + path, { headers, ...(shell ? { cache: "no-store" as const } : {}) })
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null)] as const));
  early = { token, base, at: Date.now(), answers };
}

/** The early answer to `path`, once, if it was asked for this server and token; else null. */
export function takeEarly<T>(path: string): Promise<T | null> | null {
  if (!early) return null;
  if (early.token !== session.token || early.base !== server.base || Date.now() - early.at > FRESH) { early = null; return null; }
  const answer = early.answers.get(path) as Promise<T | null> | undefined;
  early.answers.delete(path);
  if (!early.answers.size) early = null;
  return answer ?? null;
}

// What the first screen opens on is read from the device's copy before the
// app is put together, both answers at once, so that the first thing drawn is
// the library with its rows.  Each screen reading its own when it was up was
// an empty page, then the frame of the app, then the rows, with a frame and a
// wait for the store between (at x6 on the PC 300 ms after the first of them).
let copy: { token: string | null; base: string; answers: Map<string, unknown> } | null = null;
/** Never in the start's way for long: a store that does not answer is not waited for. */
const COPY_WAIT = 250;

/** What is read of it (`startCopy` begins with these). */
export const firstOf = (): string[] => (shell && server.base
  ? ["/api/setup", ...(session.token && (route.parts[0] ?? "library") === "library" ? ["/api/pieces"] : [])] : []);

export async function readCopy(): Promise<void> {
  const wanted = firstOf();
  if (!wanted.length) return;
  const mine = copy = { token: session.token, base: server.base, answers: new Map<string, unknown>() };
  const read = Promise.all(wanted.map(async (path) => {
    const r = await way.kept(path).catch(() => null);
    if (r) mine.answers.set(path, await r.json().catch(() => undefined));
  }));
  await Promise.race([read, new Promise((r) => setTimeout(r, COPY_WAIT))]);
}

/** What the copy had for `path` as the app started, once, for this server and token; else null. */
export function takeCopy<T>(path: string): T | null {
  if (!copy || copy.token !== session.token || copy.base !== server.base) return null;
  const answer = copy.answers.get(path) as T | undefined;
  copy.answers.delete(path);
  return answer ?? null;
}
