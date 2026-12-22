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

/** On the device at most; the one used longest ago goes first. */
export const ON_DEVICE = 128 * 1024 * 1024;
/** In memory at most: a page is 60 to 160 KB, so two hundred and more.  Of a part
 *  longer than that the pages used longest ago are read from the device. */
export const IN_HAND = 32 * 1024 * 1024;

/** `small`: the page some 200 px across, for when it is wanted at once. */
export type Shot = { full: ArrayBuffer; small: ArrayBuffer };
type Meta = { bytes: number; used: number };
/** Where they lie on the device. */
export interface Backing {
  metas(): Promise<[string, Meta][]>;
  read(name: string): Promise<Shot | null>;
  write(name: string, shot: Shot | null, meta: Meta): Promise<void>;       // (no shot: only when it was used)
  drop(names: string[]): Promise<void>;
}

export async function pictureName(drawer: string, svg: string, width: number, height: number): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(svg)));
  return `${drawer}|${[...digest].map((b) => b.toString(16).padStart(2, "0")).join("")}|${width}x${height}`;
}

const bytesOf = (s: Shot) => s.full.byteLength + s.small.byteLength;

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

  async put(name: string, shot: Shot): Promise<void> {
    this.take(name, shot);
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

  /** The piece's screen has gone: those in memory let go. */
  close(): void { this.hand.clear(); this.held = 0; }

  /** Somebody signed out, or the copy is not wanted: all of them, everywhere. */
  async clear(): Promise<void> {
    this.close();
    await this.open();
    const all = [...this.lies!.keys()];
    this.lies!.clear(); this.sum = 0;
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
    const opening = indexedDB.open(name, 1);
    opening.onupgradeneeded = () => { opening.result.createObjectStore("pictures"); opening.result.createObjectStore("meta"); };
    return done(opening);
  })());
  return {
    async metas() {
      const s = (await open()).transaction("meta").objectStore("meta");
      const [keys, values] = await Promise.all([done(s.getAllKeys()), done(s.getAll())]);
      return keys.map((k, i): [string, Meta] => [String(k), values[i] as Meta]);
    },
    async read(at) { return (await done((await open()).transaction("pictures").objectStore("pictures").get(at))) ?? null; },
    async write(at, shot, meta) {
      const tx = (await open()).transaction(shot ? ["pictures", "meta"] : ["meta"], "readwrite");
      if (shot) tx.objectStore("pictures").put(shot, at);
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
