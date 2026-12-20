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

async function hashOf(blob: Blob): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** Send a set kept here to the server: the recordings it lacks, from where
 *  each stopped, then the record. */
export async function send(set: KeptSet, chunk: number, said: Sending = () => {}): Promise<void> {
  if (!crypto?.subtle) throw new Error("This page cannot check files (it is not on https), so nothing was sent.");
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
