// Sample libraries and variants kept on the server for every device of the
// account (`src/sheeets/server/sounds.py`).  A set brought in here is sent
// once: each recording by its sha256, in pieces that carry on from where they
// stopped, then the set's record.  Another device lists the sets and fetches a
// recording only when an instrument that uses it is first played, and keeps
// it.  A set deleted anywhere is gone everywhere at the next listing.
// Read only from the Instruments tab and score playback, never at start.
import { api } from "../client.svelte";
import { dropSet, fileOf, getSet, keepFile, listSets, pathsOf, putSet, type KeptSet } from "./store";

export type ServerSet = { id: string; name: string; format: string; bytes: number; created: number; updated: number; record: Partial<KeptSet> };
export type Listing = { sets: ServerSet[]; bytes: number; limit: number; chunk: number; max_file: number };
/** How far sending has come, in bytes, and the set being sent. */
export type Sending = (sent: number, total: number, name: string) => void;

/** What the server keeps of a set: its record, without what is this device's own. */
export function recordOf(set: KeptSet): Partial<KeptSet> {
  const { server: _s, files: _f, ...record } = set;
  return record;
}

/** A set as the server lists it, kept here as a record whose recordings are fetched when played. */
export function fromServer(s: ServerSet): KeptSet {
  const r = s.record;
  return { id: s.id, name: s.name, format: (s.format || r.format || "mixed") as KeptSet["format"], created: r.created ?? Math.round(s.created * 1000),
    bytes: s.bytes, licence: r.licence ?? null, says: r.says ?? null, instruments: r.instruments ?? [], warnings: r.warnings ?? [], server: s.updated };
}

/** What to do to make this device's sets the server's: sets to keep (new or
 *  changed there), sets to drop (gone there), sets to send (never sent). */
export function compare(here: KeptSet[], there: ServerSet[]): { keep: ServerSet[]; drop: KeptSet[]; send: KeptSet[] } {
  const mine = new Map(here.map((s) => [s.id, s])), theirs = new Set(there.map((s) => s.id));
  return {
    keep: there.filter((s) => (mine.get(s.id)?.server ?? -1) < s.updated),
    drop: here.filter((s) => s.server !== undefined && !theirs.has(s.id)),
    send: here.filter((s) => s.server === undefined),
  };
}

const K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
  0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
  0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
  0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]);

/** SHA-256 in script, for a page the browser gives no `crypto.subtle` (one
 *  reached over plain http, as on a home network). */
export function sha256(bytes: Uint8Array): string {
  const n = bytes.length, padded = new Uint8Array(((n + 9 + 63) >> 6) << 6);
  padded.set(bytes);
  padded[n] = 0x80;
  const view = new DataView(padded.buffer);
  view.setUint32(padded.length - 8, Math.floor(n / 2 ** 29));
  view.setUint32(padded.length - 4, (n << 3) >>> 0);
  const h = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]), w = new Uint32Array(64);
  for (let at = 0; at < padded.length; at += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(at + i * 4);
    for (let i = 16; i < 64; i++) {
      const a = w[i - 15], b = w[i - 2];
      w[i] = (((a >>> 7) | (a << 25)) ^ ((a >>> 18) | (a << 14)) ^ (a >>> 3)) + w[i - 7] + (((b >>> 17) | (b << 15)) ^ ((b >>> 19) | (b << 13)) ^ (b >>> 10)) + w[i - 16];
    }
    let [a, b, c, d, e, f, g, k] = h;
    for (let i = 0; i < 64; i++) {
      const t1 = (k + (((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7))) + ((e & f) ^ (~e & g)) + K[i] + w[i]) | 0;
      const t2 = ((((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10))) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
      k = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += k;
  }
  return [...h].map((x) => x.toString(16).padStart(8, "0")).join("");
}

async function hashOf(blob: Blob): Promise<string> {
  const bytes = await blob.arrayBuffer();
  if (!globalThis.crypto?.subtle) return sha256(new Uint8Array(bytes));
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** Send a set kept here to the server: the recordings it lacks, from where
 *  each stopped, then the record. */
export async function send(set: KeptSet, chunk: number, said: Sending = () => {}): Promise<void> {
  const files: { path: string; sha: string; size: number }[] = [], blobs = new Map<string, Blob>();
  for (const path of await pathsOf(set.id)) {
    const blob = await fileOf(set.id, path);
    if (!blob || !blob.size) continue;
    const sha = await hashOf(blob);
    files.push({ path, sha, size: blob.size });
    blobs.set(sha, blob);
  }
  const have = await api.post<Record<string, "have" | number>>("/api/sounds/have", [...blobs.keys()]);
  const wanted = [...blobs].filter(([sha]) => have[sha] !== "have");
  const total = wanted.reduce((n, [, b]) => n + b.size, 0);
  let sent = 0;
  said(0, total, set.name);
  for (const [sha, blob] of wanted) {
    let at = typeof have[sha] === "number" ? (have[sha] as number) : 0;
    sent += at;
    while (at < blob.size) {
      const end = Math.min(blob.size, at + chunk);
      try {
        await api.request("PUT", `/api/sounds/files/${sha}`, blob.slice(at, end), false,
          { "Content-Range": `bytes ${at}-${end - 1}/${blob.size}` });
      } catch (e) {
        // the server has a different amount: carry on from there
        const received = (e as { detail?: { received?: number } }).detail?.received;
        if (typeof received === "number" && received !== at) { sent += received - at; at = received; continue; }
        throw e;
      }
      sent += end - at; at = end;
      said(sent, total, set.name);
    }
  }
  const now = await api.put<{ updated: number }>(`/api/sounds/sets/${encodeURIComponent(set.id)}`,
    { id: set.id, name: set.name, format: set.format, record: recordOf(set), files });
  await putSet({ ...set, server: now.updated, files: Object.fromEntries(files.map((f) => [f.path, f.sha])) });
}

/** Who is told how far sending has come (the tab, the dialog). */
export const listeners = new Set<Sending>();
const tell: Sending = (sent, total, name) => { for (const l of listeners) l(sent, total, name); };
export type Reconciled = { changed: boolean; sent: number; failed: string | null; bytes: number; limit: number };
let running: Promise<Reconciled> | null = null;

/** This device's sets made the server's: new ones listed, deleted ones
 *  dropped, unsent ones sent.  One at a time: asked meanwhile, it runs once more after. */
let queued: Promise<Reconciled> | null = null;
export function reconcile(): Promise<Reconciled> {
  if (!running) return (running = reconciled().finally(() => (running = null)));
  // asked again meanwhile (a set brought in while another was sent): once more after
  const next = () => { queued = null; return reconcile(); };
  return (queued ??= running.then(next, next));
}

/** The server's list taken in (new sets listed, deleted ones dropped), nothing sent. */
export async function catchUp(): Promise<{ there: Listing; plan: ReturnType<typeof compare> }> {
  const there = await api.get<Listing>("/api/sounds", true);
  const plan = compare(await listSets(), there.sets);
  for (const s of plan.keep) {
    const was = await getSet(s.id);
    if (was && was.server !== undefined) await dropSet(s.id);   // changed there: its recordings may be others
    await putSet(was && was.server === undefined ? { ...was, server: s.updated } : fromServer(s));
  }
  for (const s of plan.drop) await dropSet(s.id);
  return { there, plan };
}

async function reconciled(): Promise<Reconciled> {
  const said = tell;
  const { there, plan } = await catchUp();
  let sent = 0, failed: string | null = null;
  for (const s of plan.send) {
    try { await send(s, there.chunk, said); sent++; } catch (e) { failed = `${s.name} is not on the server yet: ${(e as Error).message}`; break; }
  }
  // what was sent may share files with what was there: the server counts them once
  const bytes = sent ? (await api.get<Listing>("/api/sounds", true)).bytes : there.bytes;
  return { changed: plan.keep.length + plan.drop.length + sent > 0, sent, failed, bytes, limit: there.limit };
}

const maps = new Map<string, Promise<Record<string, string>>>();

/** A recording this device does not have, fetched from the server and kept. */
export async function fetchFile(id: string, path: string): Promise<Blob | null> {
  let map = maps.get(id);
  if (!map) {
    map = (async () => {
      const set = await getSet(id);
      if (!set || set.server === undefined) return {};
      if (set.files) return set.files;
      const whole = await api.get<{ files: { path: string; sha: string }[] }>(`/api/sounds/sets/${encodeURIComponent(id)}`);
      const files = Object.fromEntries(whole.files.map((f) => [f.path, f.sha]));
      await putSet({ ...set, files });
      return files;
    })();
    map.catch(() => maps.delete(id));
    maps.set(id, map);
  }
  const sha = (await map)[path];
  if (!sha) return null;
  const blob = await (await api.request("GET", `/api/sounds/files/${sha}`)).blob();
  await keepFile(id, path, blob);
  return blob;
}

/** A set gone here and, if it was sent, from the server and every device. */
export async function forget(set: KeptSet): Promise<void> {
  if (set.server !== undefined) {
    try { await api.del(`/api/sounds/sets/${encodeURIComponent(set.id)}`); }
    catch (e) { if ((e as { status?: number }).status !== 404) throw e; }
  }
  await dropSet(set.id);
}

// ------------------------------------------------------------- variants

const REVISION = "sheeets.variants.revision", DIRTY = "sheeets.variants.dirty";

/** Variants put together: this device's where both have one, the other's otherwise. */
export function merged<K extends { list: { id: string }[]; live: Record<string, string>; score: Record<string, string> }>(mine: K, theirs: K): K {
  const ids = new Set(mine.list.map((v) => v.id));
  return { ...theirs, ...mine, list: [...mine.list, ...theirs.list.filter((v) => !ids.has(v.id))],
    live: { ...theirs.live, ...mine.live }, score: { ...theirs.score, ...mine.score } };
}

/** The server's variants, where they are newer than this device's and it
 *  has nothing unsent; otherwise null. */
export async function pullVariants<K>(): Promise<K | null> {
  const got = await api.get<{ kept: K | null; revision: number }>("/api/sounds/variants", true);
  const rev = Number(localStorage.getItem(REVISION) ?? 0);
  if (!got.kept || got.revision <= rev || localStorage.getItem(DIRTY)) return null;
  localStorage.setItem(REVISION, String(got.revision));
  return got.kept;
}

/** Note that the variants changed here, to send. */
export function changedVariants(): void { try { localStorage.setItem(DIRTY, "1"); } catch { /* sent anyway this visit */ } }

/** Send the variants; where another device saved first, put the two
 *  together and send that.  Returns what is now kept. */
export async function pushVariants<K extends { list: { id: string }[]; live: Record<string, string>; score: Record<string, string> }>(kept: K): Promise<K> {
  let rev = Number(localStorage.getItem(REVISION) ?? 0), now = kept;
  for (let tries = 0; tries < 3; tries++) {
    try {
      rev = (await api.put<{ revision: number }>("/api/sounds/variants", { kept: now, revision: rev })).revision;
      localStorage.setItem(REVISION, String(rev));
      localStorage.removeItem(DIRTY);
      return now;
    } catch (e) {
      const d = (e as { status?: number; detail?: { kept?: K; revision?: number } });
      if (d.status !== 409 || !d.detail?.kept) throw e;
      now = merged(now, d.detail.kept); rev = d.detail.revision ?? rev;
    }
  }
  return now;
}
