// The copy's shelf with a second one behind it (`safe.ts`).
//
// What the server does not know yet (the queue, the markings not sent, what
// was refused) is written to both places as it is said, and let go of in the
// safe first: so whatever is in the safe and not in the database was lost
// there, and is put back at the next start.  At worst something is sent
// twice, which each of them can be (`changes.ts`, `markstore.ts`).
//
// The answers and the markings seen follow in quiet moments.  Where the
// database comes up empty and the safe does not, the list of answers is
// filled from the safe at once, marked doubtful (they may be a little old),
// and each answer is read from there until it is back in the database.
import type { Change, Part } from "./changes";
import type { Listed } from "./local";
import { lost, nameOf, Twin, type Rec, type Safe } from "./safe";
import type { Shelf, Store } from "./shelf";

type Kept = { type: string; pages: string | null; packed: boolean; body: ArrayBuffer };
type Ops = { pending: unknown[]; refused: unknown[]; loose?: unknown[]; links?: unknown[] };
const SAID: readonly Store[] = ["queue", "pending"];
const REFUSED = "refused";
/** In `facts`: the database has been whole since this. */
const WHOLE = "whole";
/** A start does not wait longer than this for the safe. */
const WAIT = 2000;
/** After the frame a press is answered in. */
const AFTER = 40;

const plain = (bytes: Uint8Array): ArrayBuffer => bytes.slice().buffer as ArrayBuffer;

/** A change's files taken out of it: they are the record's body. */
function packedChange(change: Change): { value: unknown; body: Uint8Array | null } {
  if (!change.form?.some(([, v]) => typeof v !== "string")) return { value: change, body: null };
  const files: Uint8Array[] = [];
  const form = change.form.map(([name, v]) => {
    if (typeof v === "string") return [name, v];
    files.push(new Uint8Array(v.data));
    return [name, { name: v.name, type: v.type, long: v.data.byteLength }];
  });
  const body = new Uint8Array(files.reduce((n, f) => n + f.length, 0));
  let at = 0;
  for (const f of files) { body.set(f, at); at += f.length; }
  return { value: { ...change, form }, body };
}
function wholeChange(value: unknown, body: Uint8Array): Change {
  const change = value as Change;
  if (!change.form) return change;
  let at = 0;
  const form = change.form.map(([name, v]): Part => {
    if (typeof v === "string") return [name, v];
    const { long, ...said } = v as unknown as { name: string; type: string; long: number };
    const data = plain(body.subarray(at, at + long));
    at += long;
    return [name, { ...said, data }];
  });
  return { ...change, form };
}

const within = <T>(work: Promise<T>, ms: number, otherwise: T): Promise<T> =>
  Promise.race([work.catch(() => otherwise), new Promise<T>((r) => setTimeout(() => r(otherwise), ms))]);

export type Guarded = { shelf: Shelf; copy: Twin; /** What came from the safe. */ said: number; answers: number; /** Put what is missing back in the database, one at a time; false when all of it is. */ refill(): Promise<boolean> };

/** `mending`: called where the database was lost: this start takes a little longer.  `lasting`: false where `inner` is
 *  only of this run (`begin.ts`), which is empty at every start and no loss. */
export async function guarded(inner: Shelf, safe: Safe, mending: () => void = () => {}, wait = WAIT, lasting = true): Promise<Guarded> {
  const files = new Map<string, string>();                // `store|key` -> its file in the safe
  let writing: Promise<unknown> = Promise.resolve(), count = 0;
  const one = <T>(what: () => Promise<T>): Promise<T> => { const done = writing.then(what); writing = done.catch(() => {}); return done; };
  const at = (store: Store, key: string | number) => `${store}|${key}`;

  /** The newest said of each: one said again before it was written is written once. */
  const newest = new Map<string, number>();
  const say = (store: Store, key: string | number, value: unknown) => {
    const id = at(store, key), turn = ++count;
    newest.set(id, turn);
    return one(async () => {
      // (one said over since waits for nothing: a hundred quick strokes held the last back 4 s)
      if (newest.get(id) !== turn) return;
      // (all of a piece's markings not sent, at every stroke: not in the frame that draws the stroke)
      if (store === "pending") await new Promise((r) => setTimeout(r, AFTER));
      if (newest.get(id) !== turn) return;
      const { value: v, body } = store === "queue" ? packedChange(value as Change) : { value, body: null };
      // (a name of its own each time: a key can come again after a start that did not see the safe)
      const was = files.get(id), name = `${nameOf(id)}-${Date.now().toString(36)}.${turn.toString(36)}`;
      await safe.put("said", name, { s: store, k: key, v }, body, true);
      files.set(id, name);
      if (was) await safe.drop("said", [was]);
    });
  };
  const unsay = (store: Store, key: string | number) => {
    const id = at(store, key);
    newest.set(id, ++count);
    return one(async () => {
      const was = files.get(id);
      if (!was) return;
      await safe.drop("said", [was]);
      files.delete(id);
    });
  };
  const isSaid = (store: Store, key: string | number) => SAID.includes(store) || (store === "facts" && key === REFUSED);

  // ------------------------------------------------ the answers, behind it

  const copy = new Twin(safe, "copy", async () => ({
    async all() {
      const [listed, seen] = await Promise.all([inner.all<Listed>("listed"), inner.all<{ cursor: number; past: number }>("marks")]);
      return new Map<string, string>([...listed.map(([k, row]): [string, string] => [at("answers", k), stampOf(row)]),
        ...seen.map(([k, v]): [string, string] => [at("marks", k), seenStamp(v)])]);
    },
    async read(id) {
      const cut = id.indexOf("|"), store = id.slice(0, cut), key = id.slice(cut + 1);
      if (store === "marks") {
        const seen = await inner.get<{ cursor: number; past: number }>("marks", key);
        return seen ? { stamp: seenStamp(seen), head: { s: "marks", k: key }, body: async () => new TextEncoder().encode(JSON.stringify(seen)) } : null;
      }
      const row = await inner.get<Listed>("listed", key);
      if (!row) return null;
      const kept = await inner.get<Kept>("answers", key);
      // (no body: not back from the safe yet, and what the safe has is all there is)
      return { stamp: stampOf(row), head: { s: "answers", k: key, type: kept?.type, pages: kept?.pages, packed: kept?.packed, size: row.size, at: row.at }, body: async () => kept?.body };
    },
  }));
  const answerOf = (rec: Rec | null): Kept | undefined => (rec
    ? { type: String(rec.head.type), pages: (rec.head.pages as string | null) ?? null, packed: !!rec.head.packed, body: plain(rec.body) } : undefined);

  // ----------------------------------------------------------- the start

  /** Listed, and its body only in the safe. */
  const owed = new Set<string>();
  let said = 0, answers = 0;

  const saidThere = await within(safe.heads("said"), wait, []);
  if (saidThere.length) {
    const inOrder = [...saidThere].sort(([a, x], [b, y]) => Number(x.k) - Number(y.k) || (a < b ? -1 : 1));
    const over: string[] = [];                             // files another says the same as
    const bare = (change: unknown) => { const { tries: _, ...rest } = change as Change; return JSON.stringify(rest); };
    const queue = new Map((await inner.all<Change>("queue")).map(([k, v]) => [Number(k), bare(packedChange(v).value)]));
    for (const [name, head] of inOrder.filter(([, h]) => h.s === "queue")) {
      const key = Number(head.k), says = bare(head.v);
      if (queue.get(key) === says) {
        if (files.has(at("queue", key))) over.push(name); else files.set(at("queue", key), name);
        continue;
      }
      const rec = await safe.get("said", name).catch(() => null);
      if (!rec) continue;
      // (another change has the number: a start that did not see the safe gave it again)
      const to = queue.has(key) ? Math.max(...queue.keys()) + 1 : key;
      await inner.put("queue", to, wholeChange(rec.head.v, rec.body));
      queue.set(to, says);
      files.set(at("queue", to), name);
      said++;
    }
    const pending = new Map<string, [string, Ops][]>();
    for (const [name, head] of inOrder) {
      if (head.s === "pending") pending.set(String(head.k), [...(pending.get(String(head.k)) ?? []), [name, head.v as Ops]]);
      else if (head.s === "facts") {
        const id = at("facts", head.k as string), was = files.get(id);
        if (was) over.push(was);
        files.set(id, name);
        if ((await inner.get("facts", head.k as string)) === undefined) await inner.put("facts", head.k as string, head.v);
      }
    }
    for (const [key, all] of pending) {
      const mine = await inner.get<Ops>("pending", key);
      files.set(at("pending", key), all[all.length - 1][0]);
      over.push(...all.slice(0, -1).map(([name]) => name));
      if (all.length === 1 && mine && JSON.stringify(mine) === JSON.stringify(all[0][1])) continue;
      const both = (of: keyof Ops) => [...new Map([...all.map(([, v]) => v), ...(mine ? [mine] : [])].flatMap((v) => v[of] ?? []).map((op) => [JSON.stringify(op), op])).values()];
      // (what lies on a page whose bar is not known yet is kept like the rest; of the saves made here, those last said)
      const loose = both("loose"), links = mine?.links ?? all[all.length - 1][1].links;
      const now: Ops = { pending: both("pending"), refused: both("refused"), ...(loose.length ? { loose } : {}), ...(links?.length ? { links } : {}) };
      await inner.put("pending", key, now);
      if (all.length > 1 || mine) say("pending", key, now).catch(() => {});
      said++;
    }
    if (over.length) one(() => safe.drop("said", over)).catch(() => {});
  }

  const whole = await inner.get<string>("facts", WHOLE);
  if (whole !== "yes") {
    const empty = !(await inner.keys("listed")).length;
    // Empty with something in the safe: lost.  Half filled again: the rest of it.
    if (whole === "filling" || empty) {
      if (await within(copy.any(), wait, false)) mending();
      const heads = await within(copy.heads(), wait * 5, []);
      const here = new Set((await inner.keys("answers")).map(String)), listed = new Set((await inner.keys("listed")).map(String));
      const rows: [string, Listed][] = [];
      for (const [, h] of heads) {
        const key = String(h.k);
        if (h.s === "marks") { if ((await inner.get("marks", key)) === undefined) owed.add(at("marks", key)); continue; }
        if (here.has(key)) continue;
        owed.add(at("answers", key));
        if (!listed.has(key)) rows.push([key, { size: Number(h.size) || 0, at: Number(h.at) || 0, doubt: true }]);
      }
      answers = owed.size;
      if (rows.length) await inner.putAll("listed", rows);
      if (answers && empty && lasting) lost("copy", (globalThis as { __lost?: string }).__lost ?? "");
    }
    await inner.put("facts", WHOLE, owed.size ? "filling" : "yes").catch(() => {});
  }

  const back = async (store: "answers" | "marks", key: string): Promise<unknown> => {
    const rec = await copy.read(at(store, key)).catch(() => null);
    if (!rec) return undefined;
    return store === "answers" ? answerOf(rec) : JSON.parse(new TextDecoder().decode(rec.body)) as unknown;
  };

  const shelf: Shelf = {
    ...inner,
    async get<T>(store: Store, key: string | number) {
      const mine = await inner.get<T>(store, key);
      if (mine !== undefined || (store !== "answers" && store !== "marks") || !owed.has(at(store, key))) return mine;
      return await back(store, String(key)) as T | undefined;
    },
    async put(store, key, value) {
      if (isSaid(store, key)) {
        // Said once it is in either: both are written, neither waits for the other.
        const mine = inner.put(store, key, value), theirs = say(store, key, value);
        mine.catch(() => {}); theirs.catch(() => {});
        await Promise.any([mine, theirs]).catch(() => mine);
        return;
      }
      await inner.put(store, key, value);
      if (store === "answers" || store === "marks") owed.delete(at(store, key));
      if (store === "listed") copy.note(at("answers", key));
      if (store === "marks") copy.note(at("marks", key));
    },
    async del(store, key) {
      if (isSaid(store, key)) await unsay(store, key).catch(() => {});
      await inner.del(store, key);
      if (store === "answers" || store === "marks") owed.delete(at(store, key));
      if (store === "listed") copy.gone(at("answers", key));
      if (store === "marks") copy.gone(at("marks", key));
    },
    async clear(store) {
      // The safe first: cut short, nothing of it comes back at the next start.
      // (these go only together, when somebody signs out: all that was said, seen at this start or not)
      if (SAID.includes(store) || store === "facts") {
        for (const id of newest.keys()) newest.set(id, ++count);
        await one(async () => { await safe.clear("said"); files.clear(); }).catch(() => {});
      }
      // (and the markings seen with the answers: `Local.clear`)
      if (store === "answers") { owed.clear(); await copy.clear().catch(() => {}); }
      await inner.clear(store);
      if (store === "facts") await inner.put("facts", WHOLE, "yes").catch(() => {});
    },
  };

  return {
    shelf, copy, said, answers,
    async refill() {
      for (const id of owed) {
        const cut = id.indexOf("|"), store = id.slice(0, cut) as "answers" | "marks", key = id.slice(cut + 1);
        const value = await back(store, key);
        // (written anew or let go of while it was read)
        if (!owed.has(id)) return true;
        if (value !== undefined) await inner.put(store, key, value);
        else if (store === "answers") await inner.del("listed", key);
        owed.delete(id);
        if (owed.size) return true;
        await inner.put("facts", WHOLE, "yes");
      }
      return false;
    },
  };
}

const stampOf = (row: Listed) => row.at.toString(36);
const seenStamp = (seen: { cursor?: number; past?: number }) => `${seen.cursor ?? 0}.${seen.past ?? 0}`;
