// What was done to a set list and the server does not have yet, on the device
// at once.
//
// A change is sent a moment after it is made, several together.  Until then it
// was nowhere but on the screen: a piece put in and the app killed within
// 0.6 s was gone, 18 of 18 times (qa, 2027-01-01).  So it is written down as
// it is made, where the edits not sent are (`sheeets.unsent…`, which the app
// also has in its own files at once: `offline/localkeep.ts`), and let go of
// once it is sent.  What is found at a start goes on top of what the server
// has by then (`merged`).
import type { Api } from "./api";
import { bare, merged, type Setlist } from "./setlists";

/** (not "sheeets.unsent.", which are the pieces': `piece/sender.svelte.ts`) */
const UNSENT = "sheeets.unsentlist.";
/** `was`: as it was before the first change not sent.  `n`: which change `mine` is. */
type Left = { was: Setlist; mine: Setlist; n: string };

let count = 0;
const run = Date.now().toString(36);

function read(id: string): Left | null {
  try {
    const found = JSON.parse(localStorage.getItem(UNSENT + id) ?? "null") as Left | null;
    return Array.isArray(found?.mine?.items) && Array.isArray(found?.was?.items) ? found : null;
  } catch { return null; }
}
function write(id: string, left: Left | null): void {
  try { if (left) localStorage.setItem(UNSENT + id, JSON.stringify(left)); else localStorage.removeItem(UNSENT + id); } catch { /* this visit only */ }
}
function ids(): string[] {
  try { return Array.from({ length: localStorage.length }, (_, i) => localStorage.key(i)!).filter((k) => k.startsWith(UNSENT)).map((k) => k.slice(UNSENT.length)); } catch { return []; }
}

/** Changed here, from `was` to `mine`.  Answers which change it is, for `sentList`. */
export function keepList(was: Setlist, mine: Setlist): string {
  const n = `${run}.${++count}`;
  write(mine.id, { was: read(mine.id)?.was ?? was, mine, n });
  return n;
}
/** The server (or the queue) has it as it was at change `n`.  False where it was changed since. */
export function sentList(id: string, n: string, sent: Setlist): boolean {
  const left = read(id);
  if (!left) return true;
  if (left.n === n) { write(id, null); return true; }
  write(id, { ...left, was: sent });
  return false;
}
export const leftOf = (id: string): Left | null => read(id);
export const dropList = (id: string): void => write(id, null);
/** Somebody signed out: what they left goes with them. */
export const forgetLists = (): void => ids().forEach(dropList);

/** The lists with what was done here and not sent. */
export function withLeft(lists: Setlist[]): Setlist[] {
  return lists.map((l) => { const left = read(l.id); return left ? merged(left.was, left.mine, l) : l; });
}

/** A list is sent whole and the last one stands: one at a time, in their order. */
let turn: Promise<unknown> = Promise.resolve();
export function inTurn<T>(what: () => Promise<T>): Promise<T> {
  const done = turn.then(what);
  turn = done.catch(() => {});
  return done;
}
export const putList = (api: Pick<Api, "put">, list: Setlist): Promise<unknown> =>
  api.put(`/api/setlists/${list.id}`, { name: list.name.trim() || "Untitled", items: bare(list.items) });

/** The lists a screen has open, which sends them itself. */
const open = new Map<string, number>();
export function holdList(id: string): () => void {
  open.set(id, (open.get(id) ?? 0) + 1);
  return () => { const n = (open.get(id) ?? 1) - 1; if (n) open.set(id, n); else open.delete(id); };
}

/** What an app that was killed, or a server away, left unsent. */
export async function sendLists(api: Pick<Api, "get" | "put">): Promise<void> {
  for (const id of ids()) await inTurn(async () => {
    const left = open.has(id) ? null : read(id);
    if (!left) return;
    const away = (e: unknown) => [0, 401].includes((e as { status?: number }).status ?? 0);
    try {
      // (away: as it was left, as everything else said with no network)
      const now = await api.get<Setlist>(`/api/setlists/${id}`, "now").catch((e) => { if (away(e)) return null; throw e; });
      const mine = now ? merged(left.was, left.mine, now) : left.mine;
      await putList(api, mine);
      sentList(id, left.n, mine);
    } catch (e) { if (!away(e) && ((e as { status: number }).status === 404)) dropList(id); }
  });
}
