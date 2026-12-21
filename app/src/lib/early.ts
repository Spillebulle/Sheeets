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
