// What the device already has, shown first; the server asked behind it.
//
// The owner: "When I load a piece, shouldn't it load from local storage? And
// just check, if it has connection that no changes has been done that it can
// download from the server?" (2026-12-21).  Every kept answer used to wait for
// the server first, up to four seconds of it on a slow network, though the
// copy was there (`offline/local.ts`, `read`).
//
// It is asked for by name, for the screens that open on something: the
// library, the set lists, a piece.  `Api.get` is unchanged and asks the
// server, so a read that follows something said (a version made, a choice
// taken, an event) sees what came of it.  And the copy itself gives nothing
// here that something said since may have changed (`Local.atHand`).
//
// A browser has no copy: there this is a plain question, and `later` is
// nothing.
import type { Api } from "./api";
import { way } from "./way";

export type First<T> = {
  value: T;
  /** Shown before the server was asked. */
  kept: boolean;
  /** What the server says, where it is something else; null where it is the
   *  same or could not be asked.  Refused where the server refused it: the
   *  thing is gone (404), or its own error.  (A token it no longer takes has
   *  signed the person out by then: `Api.request`.) */
  later: Promise<T | null>;
};

/** `ask`: how it is asked where the device has nothing. */
export async function deviceFirst<T>(api: Pick<Api, "get" | "request">, path: string, ask: () => Promise<T> = () => api.get<T>(path)): Promise<First<T>> {
  const kept = await way.kept(path).catch(() => null);
  if (!kept) return { value: await ask(), kept: false, later: Promise.resolve(null) };
  const was = await kept.text();
  const later = api.request("GET", path, undefined, "now").then(async (r) => {
    const now = await r.text();
    return now === was ? null : (JSON.parse(now) as T);
  }).catch((error) => {
    if ((error as { status?: number }).status === 0 || (error as { status?: number }).status === 401) return null;
    throw error;
  });
  later.catch(() => {});             // (whoever shows it says so; nobody else need)
  return { value: JSON.parse(was) as T, kept: true, later };
}
