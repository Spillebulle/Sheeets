// The finished pictures of pages, compressed, kept in memory while their
// piece is open and on the device for next time.  Used inside the picture
// worker (`flat.worker.ts`) only: nothing of it is on the main thread.
//
// A picture is named by what is in it and nothing else: the SHA-256 of the
// whole drawing's text, its size in device pixels (the page's size on the
// stand times the screen's density) and the code that drew it.  A page edited,
// printed another way or of another version is another text, so an old picture
// cannot be found for it: there is no version, page number or date to forget
// to change.  The other way round a page that did not change keeps its picture
// over any number of saves.
import { pack, unpack } from "../offline/shelf";
import type { Boxes as Staves } from "./stack";

/** On the device at most, counted as they are in memory (packed for the device
 *  they are about 40 % of it); the one used longest ago goes first.  Some 1,200
 *  pages: the owner's library is 416 in one way up. */
export const ON_DEVICE = 256 * 1024 * 1024;
/** In memory at most: a page is about 210 KB as runs (`runs.ts`), so 150.  Of a part
 *  longer than that the pages used longest ago are read from the device. */
export const IN_HAND = 32 * 1024 * 1024;

/** `staves`: where the bars are on the page (`svgBoxes`), known with its picture, so that what is
 *  written on it stands on it from its first frame. */
export type Shot = { full: ArrayBuffer; staves?: Staves | null };
type Meta = { bytes: number; used: number };
/** A page's shape and bars, and what its finished pictures are called by their size: kept
 *  under what the store of drawings calls the page's own drawing
 *  (`KeptStore.idOf`), so that a page is shown without its drawing, 0.4 MB of
 *  text, being read, unpacked and hashed first.  That name is another each
 *  time a page is drawn, so an old picture cannot be found by it. */
export type Glance = { drawer: string; aspect: number; span: string; names: Record<string, string>; staves?: Staves | null };
/** Where they lie on the device. */
export interface Backing {
  glances(ids: string[]): Promise<(Glance | null)[]>;
  glance(id: string, one: Glance): Promise<void>;
  /** Those of drawings no longer kept let go. */
  tidy(ids: Set<string>): Promise<void>;
  metas(): Promise<[string, Meta][]>;
  read(name: string): Promise<Shot | null>;
  write(name: string, shot: Shot | null, meta: Meta): Promise<void>;       // (no shot: only when it was used)
  drop(names: string[]): Promise<void>;
}

export async function pictureName(drawer: string, svg: string, width: number, height: number): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(svg)));
  return `${drawer}|${[...digest].map((b) => b.toString(16).padStart(2, "0")).join("")}|${width}x${height}`;
}

const bytesOf = (s: Shot) => s.full.byteLength;

export class PicShelf {
  private hand = new Map<string, Shot>();       // the one used longest ago first
  private held = 0;
  private lies: Map<string, Meta> | null = null;
  private sum = 0;
  private tick = 0;
  private opening: Promise<void> | null = null;

  /** `drawer`: pictures any other code drew are let go as it opens. */
  constructor(private backing: Backing | null, private drawer: string, private device = ON_DEVICE, private memory = IN_HAND) {}

  private open(): Promise<void> {
    return (this.opening ??= (async () => {
      this.lies = new Map();
      if (!this.backing) return;
      const others: string[] = [];
      for (const [name, meta] of await this.backing.metas()) {
        if (!name.startsWith(`${this.drawer}|`)) { others.push(name); continue; }
        this.lies.set(name, meta);
        this.sum += meta.bytes;
        this.tick = Math.max(this.tick, meta.used);
      }
      if (others.length) await this.backing.drop(others);
    })().catch(() => { this.backing = null; }));
  }

  private take(name: string, shot: Shot): void {
    const had = this.hand.get(name);
    if (had) { this.held -= bytesOf(had); this.hand.delete(name); }
    this.hand.set(name, shot);
    this.held += bytesOf(shot);
    for (const [old, one] of this.hand) {
      if (this.held <= this.memory || old === name) break;
      this.hand.delete(old);
      this.held -= bytesOf(one);
    }
  }

  async get(name: string): Promise<Shot | null> {
    const here = this.hand.get(name);
    if (here) { this.hand.delete(name); this.hand.set(name, here); return here; }
    await this.open();
    const meta = this.lies!.get(name);
    if (!meta || !this.backing) return null;
    const shot = await this.backing.read(name).catch(() => null);
    if (!shot) { this.sum -= meta.bytes; this.lies!.delete(name); return null; }
    this.take(name, shot);
    // (once a visit is enough to say it is in use)
    meta.used = ++this.tick;
    this.backing.write(name, null, meta).catch(() => {});
    return shot;
  }

  async has(name: string): Promise<boolean> {
    if (this.hand.has(name)) return true;
    await this.open();
    return this.lies!.has(name);
  }

  /** `aside`: made for a piece not open: on the device alone. */
  async put(name: string, shot: Shot, aside = false): Promise<void> {
    if (!aside) this.take(name, shot);
    await this.open();
    if (!this.backing) return;
    const meta = { bytes: bytesOf(shot), used: ++this.tick };
    this.sum += meta.bytes - (this.lies!.get(name)?.bytes ?? 0);
    this.lies!.set(name, meta);
    if (this.sum > this.device) {
      const gone: string[] = [];
      for (const [old, m] of [...this.lies!].sort((a, b) => a[1].used - b[1].used)) {
        if (this.sum <= this.device) break;
        if (old === name) continue;
        gone.push(old); this.sum -= m.bytes; this.lies!.delete(old);
      }
      if (gone.length) await this.backing.drop(gone).catch(() => {});
    }
    // (a device out of room: kept for this visit)
    try { await this.backing.write(name, shot, meta); } catch { if (this.lies!.get(name) === meta) { this.lies!.delete(name); this.sum -= meta.bytes; } }
  }

  /** The glances there are, in the order asked: read together. */
  async glances(ids: string[]): Promise<(Glance | null)[]> {
    const got = await this.backing?.glances(ids).catch(() => null);
    return ids.map((_, k) => (got?.[k]?.drawer === this.drawer ? got[k] : null));
  }
  async glance(id: string, one: Omit<Glance, "drawer">): Promise<void> { await this.backing?.glance(id, { drawer: this.drawer, ...one }).catch(() => {}); }
  async tidy(ids: Set<string>): Promise<void> { await this.backing?.tidy(ids).catch(() => {}); }

  /** The piece's screen has gone: those in memory let go. */
  close(): void { this.hand.clear(); this.held = 0; }

  /** Somebody signed out, or the copy is not wanted: all of them, everywhere. */
  async clear(): Promise<void> {
    this.close();
    await this.open();
    const all = [...this.lies!.keys()];
    this.lies!.clear(); this.sum = 0;
    await this.tidy(new Set());
    if (all.length) await this.backing?.drop(all).catch(() => {});
  }

  /** For the tests: what is held where. */
  get sizes() { return { memory: this.held, device: this.sum }; }
}

const done = <T>(request: IDBRequest<T>) => new Promise<T>((resolve, reject) => { request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error); });
const finished = (tx: IDBTransaction) => new Promise<void>((resolve, reject) => { tx.oncomplete = () => resolve(); tx.onerror = tx.onabort = () => reject(tx.error); });

/** The device's own database for them; null where it has none. */
export function onDevice(name = "sheeets-pictures"): Backing | null {
  if (typeof indexedDB === "undefined") return null;
  let db: Promise<IDBDatabase> | null = null;
  const open = () => (db ??= (() => {
    const opening = indexedDB.open(name, 2);
    opening.onupgradeneeded = () => { for (const s of ["pictures", "meta", "glances"]) if (!opening.result.objectStoreNames.contains(s)) opening.result.createObjectStore(s); };
    return done(opening).then((got) => { got.onversionchange = () => { got.close(); db = null; }; return got; });
  })());
  return {
    async metas() {
      const s = (await open()).transaction("meta").objectStore("meta");
      const [keys, values] = await Promise.all([done(s.getAllKeys()), done(s.getAll())]);
      return keys.map((k, i): [string, Meta] => [String(k), values[i] as Meta]);
    },
    async read(at) {
      const got = (await done((await open()).transaction("pictures").objectStore("pictures").get(at))) as Shot | undefined;
      return got ? { ...got, full: await unpack(got.full) } : null;
    },
    async glances(ids) {
      const s = (await open()).transaction("glances").objectStore("glances");
      return Promise.all(ids.map((id) => done(s.get(id) as IDBRequest<Glance | undefined>).then((g) => g ?? null)));
    },
    async glance(id, one) {
      const tx = (await open()).transaction("glances", "readwrite");
      tx.objectStore("glances").put(one, id);
      await finished(tx);
    },
    async tidy(ids) {
      const tx = (await open()).transaction("glances", "readwrite"), s = tx.objectStore("glances");
      for (const id of await done(s.getAllKeys())) if (!ids.has(String(id))) s.delete(id);
      await finished(tx);
    },
    async write(at, shot, meta) {
      const packed = shot && { ...shot, full: await pack(shot.full) };
      const tx = (await open()).transaction(shot ? ["pictures", "meta"] : ["meta"], "readwrite");
      if (packed) tx.objectStore("pictures").put(packed, at);
      tx.objectStore("meta").put({ ...meta }, at);
      await finished(tx);
    },
    async drop(names) {
      const tx = (await open()).transaction(["pictures", "meta"], "readwrite");
      for (const at of names) { tx.objectStore("pictures").delete(at); tx.objectStore("meta").delete(at); }
      await finished(tx);
    },
  };
}
