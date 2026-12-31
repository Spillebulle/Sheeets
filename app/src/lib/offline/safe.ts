// A second place for what the app keeps on the device: files of the app's
// own, outside the WebView's store (`src-tauri/src/safe.rs`).
//
// On 2026-12-24 the owner's tablet came up with every database of the WebView
// empty, the whole copy of the library with them, and nothing said why (67%
// of the tablet was free, so it was not room).  Anything said with no network
// would have gone too.  So what is on the device is there twice, and each
// place can be filled again from the other.
//
//   said     what the server does not know yet, written as it is said (`guard.ts`)
//   dear     who is signed in and the edits not sent, written as they are made (`localkeep.ts`)
//   local    the rest of localStorage: this device's settings
//   copy     the library's answers and the markings seen
//   drawn    the pages drawn
//   sounds   the app's own sounds
//   sets     sample libraries brought in
//
// The last four are copied in quiet moments (`Twin`), a record at a time.
// Only in the app: a browser has no such files, and nothing here runs in one.

export type Head = Record<string, unknown>;
export type Rec = { head: Head; body: Uint8Array };
export type Space = "said" | "dear" | "local" | "copy" | "drawn" | "sounds" | "sets";

export interface Safe {
  put(space: Space, name: string, head: Head, body?: ArrayBuffer | Uint8Array | null, sure?: boolean): Promise<void>;
  get(space: Space, name: string): Promise<Rec | null>;
  names(space: Space): Promise<string[]>;
  heads(space: Space): Promise<[string, Head][]>;
  drop(space: Space, names: string[]): Promise<void>;
  clear(space: Space): Promise<void>;
  /** Bytes free on the device; null where it does not say. */
  room(): Promise<number | null>;
}

type Invoke = <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>;

/** How much of a body goes over at a time: text on the page's own thread. */
export const PIECE = 96 * 1024;

export function base64(bytes: Uint8Array): string {
  const own = (bytes as Uint8Array & { toBase64?: () => string }).toBase64;
  if (own) return own.call(bytes);
  let text = "";
  for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(text);
}

/** A record as it lies in its file: the head's length, the head, the body. */
export function opened(whole: Uint8Array): Rec | null {
  if (whole.length < 4) return null;
  const long = new DataView(whole.buffer, whole.byteOffset).getUint32(0, true);
  if (4 + long > whole.length) return null;
  try { return { head: JSON.parse(new TextDecoder().decode(whole.subarray(4, 4 + long))) as Head, body: whole.slice(4 + long) }; } catch { return null; }
}

const headsOf = (rows: [string, string][]): [string, Head][] => rows.flatMap(([name, text]): [string, Head][] => {
  try { return [[name, JSON.parse(text) as Head]]; } catch { return []; }
});

export function nativeSafe(invoke: Invoke, early: Partial<Record<Space, Promise<[string, string][]>>> = {}): Safe {
  return {
    async put(space, name, head, body, sure = false) {
      const bytes = !body ? new Uint8Array() : body instanceof Uint8Array ? body : new Uint8Array(body);
      const text = JSON.stringify(head);
      for (let at = 0; ; at += PIECE) {
        const last = at + PIECE >= bytes.length;
        await invoke("safe_put", { space, name, head: text, data: base64(bytes.subarray(at, at + PIECE)), at, last, sure });
        if (last) return;
      }
    },
    async get(space, name) {
      // (a short answer comes as a list of numbers on Android)
      const got = await invoke<ArrayBuffer | number[]>("safe_get", { space, name }).catch(() => null);
      return got ? opened(new Uint8Array(got)) : null;
    },
    names: (space) => invoke("safe_names", { space }),
    async heads(space) {
      const begun = early[space];
      delete early[space];
      return headsOf(await (begun?.catch(() => null) ?? null) ?? await invoke("safe_heads", { space }));
    },
    drop: (space, names) => (names.length ? invoke("safe_drop", { space, names }) : Promise.resolve()),
    clear: (space) => invoke("safe_clear", { space }),
    room: () => invoke<number>("safe_room").catch(() => null),
  };
}

/** One in memory, for the tests. */
export function memorySafe(): Safe & { held: Map<string, Map<string, Rec>> } {
  const held = new Map<string, Map<string, Rec>>();
  const of = (space: Space) => held.get(space) ?? held.set(space, new Map()).get(space)!;
  return {
    held,
    async put(space, name, head, body) {
      of(space).set(name, { head: JSON.parse(JSON.stringify(head)) as Head, body: body ? new Uint8Array(body instanceof Uint8Array ? body : new Uint8Array(body)).slice() : new Uint8Array() });
    },
    get: async (space, name) => of(space).get(name) ?? null,
    names: async (space) => [...of(space).keys()].sort(),
    heads: async (space) => [...of(space)].sort(([a], [b]) => (a < b ? -1 : 1)).map(([n, r]) => [n, r.head]),
    drop: async (space, names) => { for (const n of names) of(space).delete(n); },
    clear: async (space) => { of(space).clear(); },
    room: async () => null,
  };
}

let mine: Safe | null | undefined;
/** The app's; null in a browser. */
export function theSafe(): Safe | null {
  if (mine !== undefined) return mine;
  const at = globalThis as { __TAURI_INTERNALS__?: { invoke: Invoke }; __safe?: Partial<Record<Space, Promise<[string, string][]>>> };
  const invoke = at.__TAURI_INTERNALS__?.invoke;
  return (mine = invoke ? nativeSafe((cmd, args) => invoke(cmd, args), at.__safe) : null);
}
/** For the tests. */
export function setSafe(safe: Safe | null | undefined): void { mine = safe; twins.clear(); }

/** A file's name for a key: 106 bits of it (two hashes of 53, cyrb53). */
export function nameOf(key: string): string {
  const hash = (seed: number) => {
    let a = 0xdeadbeef ^ seed, b = 0x41c6ce57 ^ seed;
    for (let i = 0; i < key.length; i++) {
      const c = key.charCodeAt(i);
      a = Math.imul(a ^ c, 2654435761);
      b = Math.imul(b ^ c, 1597334677);
    }
    a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
    b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
    return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
  };
  return `${hash(0)}_${hash(1)}`;
}

/** The device is left this much: the recordings are not copied into the last of it. */
export const LEAVE = 5e9;

/** What a twin is of: records under keys, each with a stamp that changes when it does. */
export interface Source {
  /** Every key there now, with its stamp. */
  all(): Promise<Map<string, string>>;
  /** One as it is now; null where it is gone.  `body` is asked only where it
   *  is to be written; undefined from it: not to be had now, leave the one there is. */
  read(key: string): Promise<{ stamp: string; head: Head; body(): Promise<ArrayBuffer | Uint8Array | null | undefined> } | null>;
}

const splitName = (name: string): [string, string] => { const dot = name.indexOf("-"); return dot < 0 ? [name, ""] : [name.slice(0, dot), name.slice(dot + 1)]; };
const stamped = (stamp: string) => stamp.replace(/[^A-Za-z0-9_.]/g, "_").slice(0, 40);

/** One space of the safe kept as a source is, a record at a time.
 *
 *  A file is called by its key and its record's stamp, so that what differs
 *  is known from the names alone.  Nothing is let go of because the source
 *  lacks it unless the source says so of that key: a source that comes up
 *  empty is one that was lost, and this is what it is filled from. */
export class Twin {
  private there: Map<string, string> | null = null;      // key's name -> stamp
  private due = new Set<string>();
  private work: Promise<unknown> = Promise.resolve();
  private round = 0;
  private leaving: string[] = [];
  /** The device has no room to spare for these twice. */
  private full = false;
  /** Why the last one was not written, or "". */
  trouble = "";

  constructor(private safe: Safe, readonly space: Space, private source: () => Promise<Source | null>) {}

  private async known(): Promise<Map<string, string>> {
    if (this.there) return this.there;
    const names = await this.safe.names(this.space), there = new Map<string, string>(), twice: string[] = [];
    for (const name of names) {
      const [key, stamp] = splitName(name);
      // (closed between writing the new one and letting go of the old: written again by the next look)
      if (there.has(key)) twice.push(name); else there.set(key, stamp);
    }
    if (twice.length) await this.safe.drop(this.space, twice).catch(() => {});
    return (this.there = there);
  }
  private file = (name: string, stamp: string) => (stamp ? `${name}-${stamp}` : name);

  async any(): Promise<boolean> { return (await this.known()).size > 0; }
  async has(key: string): Promise<boolean> { return (await this.known()).has(nameOf(key)); }
  async read(key: string): Promise<Rec | null> {
    const name = nameOf(key), stamp = (await this.known()).get(name);
    return stamp === undefined ? null : this.safe.get(this.space, this.file(name, stamp));
  }
  heads(): Promise<[string, Head][]> { return this.safe.heads(this.space); }

  /** This one is new, or is another: copied in a quiet moment. */
  note(key: string): void { this.due.add(key); }
  /** This one was let go of: said at once, so that it does not come back. */
  gone(key: string): void {
    this.due.delete(key);
    this.leaving.push(key);
    if (this.leaving.length > 1) return;
    void this.one(async () => {
      const there = await this.known(), files: string[] = [];
      for (const k of this.leaving.splice(0)) {
        const name = nameOf(k), was = there.get(name);
        if (was === undefined || this.due.has(k)) continue;
        files.push(this.file(name, was));
        there.delete(name);
      }
      if (files.length) await this.safe.drop(this.space, files);
    }).catch(() => {});
  }
  get waiting(): number { return this.due.size; }

  /** Everything that differs is due. */
  async look(): Promise<void> {
    if (this.space === "sounds" || this.space === "sets") this.full = ((await this.safe.room()) ?? Infinity) < LEAVE;
    const source = await this.source();
    if (!source) return;
    const [there, all] = [await this.known(), await source.all()];
    for (const [key, stamp] of all) if (there.get(nameOf(key)) !== stamped(stamp)) this.due.add(key);
    // Files of things gone, where the app was closed before it said so: a few, and never recordings, which come back
    // from here one by one as they are played.
    if (this.space !== "copy" && this.space !== "drawn") return;
    const names = new Set([...all.keys()].map(nameOf));
    const over = [...there].filter(([name]) => !names.has(name));
    if (!over.length || over.length * 10 > there.size) return;
    await this.one(async () => {
      await this.safe.drop(this.space, over.map(([n, s]) => this.file(n, s)));
      for (const [n] of over) there.delete(n);
    });
  }

  private one<T>(what: () => Promise<T>): Promise<T> {
    const done = this.work.then(what);
    this.work = done.catch(() => {});
    return done;
  }

  /** Copy one that is due.  False where none is left, or the device would not take it. */
  async step(): Promise<boolean> {
    const next = this.due.values().next();
    if (next.done) return false;
    const key = next.value;
    this.due.delete(key);
    try {
      await this.one(async () => {
        const round = this.round, source = await this.source(), there = await this.known();
        if (!source) return;
        const name = nameOf(key), was = there.get(name), now = await source.read(key);
        if (round !== this.round) return;
        if (!now) {
          if (was !== undefined) { await this.safe.drop(this.space, [this.file(name, was)]); there.delete(name); }
          return;
        }
        const stamp = stamped(now.stamp);
        if (was === stamp || this.full) return;
        const body = await now.body();
        if (body === undefined || round !== this.round) return;
        await this.safe.put(this.space, this.file(name, stamp), now.head, body);
        there.set(name, stamp);
        if (was !== undefined) await this.safe.drop(this.space, [this.file(name, was)]);
      });
      this.trouble = "";
      return true;
    } catch (error) {
      this.trouble = String((error as Error)?.message ?? error);
      this.due.add(key);
      return false;
    }
  }

  /** All of it let go of, as when signing out. */
  clear(): Promise<void> {
    this.round++;
    this.due.clear();
    return this.one(async () => { await this.safe.clear(this.space); this.there = new Map(); });
  }
}

const twins = new Map<Space, Twin>();
/** Every twin there is, the library first. */
export const allTwins = (): Twin[] => (["copy", "drawn", "sets", "sounds"] as const).flatMap((s) => twins.get(s) ?? []);
/** One made elsewhere (`guard.ts`), to be copied with the others. */
export function alsoTwin(twin: Twin): void { twins.set(twin.space, twin); }
/** The app's twin of a space, made the first time; null in a browser. */
export function twinOf(space: Space, source: () => Promise<Source | null>): Twin | null {
  const safe = theSafe();
  if (!safe) return null;
  const was = twins.get(space);
  if (was) return was;
  const made = new Twin(safe, space, source);
  twins.set(space, made);
  return made;
}

// ------------------------------------------------------------ what was lost

export type Loss = { at: number; what: string; why: string };
const LOST = "sheeets.lost";
/** Written down where the loss itself did not reach: Settings says it, and the next one can be looked into. */
export function lost(what: string, why = ""): void {
  try { localStorage.setItem(LOST, JSON.stringify([...losses(), { at: Date.now(), what, why }].slice(-12))); } catch { /* not said */ }
}
export function losses(): Loss[] {
  try { const all = JSON.parse(localStorage.getItem(LOST) ?? "[]") as Loss[]; return Array.isArray(all) ? all : []; } catch { return []; }
}
