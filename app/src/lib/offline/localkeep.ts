// What lies in localStorage, in the app's own files as well (`safe.ts`): the
// server and who is signed in, without which the copy cannot be opened with no
// network, the edits not sent yet, and the settings of this device.
//
// localStorage was not lost with the databases on 2026-12-24.  It lies in the
// same folder of the WebView's, and is not to be the next.  And it reaches the
// disk late: an app killed within 0.6 s of an edit had lost it 21 of 21 times
// (qa, 2027-01-01).  So what is dear (`DEAR`) is written to the files as it is
// said, and a start takes whichever of the two is the later.  Each such change
// is counted, and the count is in both places.
//
// An edit is written with its piece's whole history, which has no end: 2,000
// edits are 245 KB, and handing them over took 13 ms of the page's thread
// (6 times slowed), at every press.  So of a long text only what is new is
// written, as a part of its own behind the whole one: 0.2 ms.
import { lost, nameOf, type Head, type Safe } from "./safe";

const OURS = "sheeets.";
/** Here as long as localStorage is the one that was written to. */
const HERE = "sheeets.here";
/** How many dear changes there have been. */
const COUNT = "sheeets.count";
const TOKEN = "sheeets.token";
/** A setting or the page a piece was left at: written behind the turning. */
const LATER = 4000;
const FIRST = 6000;
/** A start does not wait longer than this for the files. */
const WAIT = 3000;
const DEAR = /^sheeets\.(token|server|unsent|draft|marks|viewerprefs\.unsent)/;
/** From this length on only what is new is written, in this many parts at most. */
const LONG = 16_000;
const MOST = 200;

/** (what the pictures were doing when the app was last closed is of that run alone) */
const ours = (key: string) => key.startsWith(OURS) && key !== HERE && key !== COUNT && !key.startsWith("sheeets.pictures.");

const keys = (at: Storage) => Array.from({ length: at.length }, (_, i) => at.key(i)!).filter(ours);
const counted = (at: Storage) => Number(at.getItem(COUNT)) || 0;

/** A dear text as the files have it.  `last`: as it last was, where it is gone now (an edit sent): the next is written as what differs from it. */
type Chain = { last: string; gone: boolean; n: number; stamp: string; parts: number };
type There = { of: Map<string, Chain>; over: string[]; read: boolean };

const partName = (key: string, i: number) => `${nameOf(key)}-${i}`;

/** The whole texts, and on each its parts in their order: as far as they go without a gap. */
function chains(rows: [string, Head][]): There {
  const of = new Map<string, Chain>(), parts = new Map<string, [string, Head][]>(), over: string[] = [];
  for (const [name, h] of rows) {
    if (typeof h.k !== "string") continue;
    if (h.i !== undefined) parts.set(h.k, [...(parts.get(h.k) ?? []), [name, h]]);
    else of.set(h.k, { last: typeof h.v === "string" ? h.v : "", gone: typeof h.v !== "string", n: Number(h.n) || 0, stamp: String(h.stamp), parts: 0 });
  }
  for (const [key, all] of parts) {
    const c = of.get(key);
    let broken = false;
    for (const [name, h] of all.sort(([, a], [, b]) => Number(a.i) - Number(b.i))) {
      if (!c || h.stamp !== c.stamp) { over.push(name); continue; }
      const text = h.gone ? c.last : c.last.slice(0, Number(h.from)) + String(h.mid) + c.last.slice(c.last.length - Number(h.end));
      if (broken || h.i !== c.parts + 1 || (!h.gone && text.length !== h.long)) { broken = true; over.push(name); continue; }
      Object.assign(c, { last: text, gone: !!h.gone, n: Number(h.n) || 0, parts: c.parts + 1 });
    }
    // (what lies behind a gap would be taken for parts of what is written next: that is written whole)
    if (c && broken) c.parts = MOST;
  }
  return { of, over, read: true };
}

type Begun = { there: Promise<There>; /** What localStorage had counted when the app started. */ count: number; taken: boolean;
  /** Dear keys localStorage had no room for: until it has, the count there stays, and the files are the later. */ full: Set<string> };
const begun = new WeakMap<Safe, Begun>();
const beginning = (safe: Safe, at: Storage): Begun => {
  const made: Begun = { there: (async () => chains(await safe.heads("dear")))().catch(() => ({ of: new Map(), over: [], read: false })), count: counted(at), taken: false, full: new Set() };
  begun.set(safe, made);
  return made;
};

/** What the files have later than localStorage put there; how many. */
function bring(at: Storage, { of }: There, { count, full }: Begun, but: (key: string) => boolean = () => false): number {
  let back = 0, high = count;
  for (const [key, c] of of) {
    if (c.n <= count || but(key)) continue;
    high = Math.max(high, c.n);
    const was = at.getItem(key), now = c.gone ? null : c.last;
    if (was === now) continue;
    try { if (now === null) at.removeItem(key); else at.setItem(key, now); back++; } catch { full.add(key); }
  }
  if (!full.size && high > count) try { at.setItem(COUNT, String(high)); } catch { /* looked at again */ }
  return back;
}

/** Before anything reads it.  True where the files had something later, or all of it: the page starts again. */
export async function localBack(safe: Safe, at: Storage = localStorage): Promise<boolean> {
  let here: boolean;
  try { here = !!at.getItem(HERE); } catch { return false; }
  const mine = beginning(safe, at);
  const there = here ? await Promise.race([mine.there, new Promise<null>((r) => setTimeout(() => r(null), WAIT))]) : await mine.there;
  let back = 0;
  if (there) { mine.taken = true; back = bring(at, there, mine); }
  if (here) return back > 0;
  // (what is there already was written by this start)
  for (const [, h] of await safe.heads("local").catch(() => [])) {
    if (typeof h.k === "string" && typeof h.v === "string" && at.getItem(h.k) === null && !there?.of.has(h.k)) { at.setItem(h.k, h.v); back++; }
  }
  at.setItem(HERE, "1");
  if (back) lost("local");
  return back > 0;
}

/** How far two texts are the same from their beginning, or from their end past `but` (slices compared whole: a letter at a time took 20 times as long). */
function alike(a: string, b: string, but = 0, end = false): number {
  let low = 0, high = Math.min(a.length, b.length) - but;
  while (low < high) {
    const mid = (low + high + 1) >> 1;
    const same = end ? a.slice(a.length - mid, a.length - low) === b.slice(b.length - mid, b.length - low) : a.slice(low, mid) === b.slice(low, mid);
    if (same) low = mid; else high = mid - 1;
  }
  return low;
}

/** Every change followed from now on, and what is there copied once. */
export function followLocal(safe: Safe, at: Storage = localStorage): { flush(): Promise<void> } {
  const mine = begun.get(safe) ?? beginning(safe, at);
  begun.delete(safe);
  const proto = Object.getPrototypeOf(at) as Storage;
  const { setItem, removeItem } = proto;
  type Said = { v: string | null; n: number };
  const dear = new Map<string, Said>(), rest = new Set<string>();
  for (const key of keys(at)) if (DEAR.test(key)) dear.set(key, { v: at.getItem(key), n: mine.count }); else rest.add(key);

  let timer: ReturnType<typeof setTimeout> | undefined, when = Infinity, running: Promise<void> | null = null;
  /** The settings' turn has come too. */
  let ripe = false, tidied = false;
  const soon = (ms: number) => {
    const then = Date.now() + ms;
    if (timer && when <= then) return;
    clearTimeout(timer);
    when = then;
    timer = setTimeout(flush, ms);
  };

  // ------------------------------------------------------------- what is dear

  let known: There | null = null;
  const there = mine.there.then((t) => {
    // (they came too late for the start: what was not said over since is taken from them now)
    if (!mine.taken) bring(at, t, mine, (key) => dear.has(key));
    return (known = t);
  });

  const writeDear = async (key: string, { v, n: said }: Said): Promise<void> => {
    const { of } = await there, c = of.get(key);
    if (c && (c.gone ? null : c.last) === v) return;
    const n = Math.max(said, (c?.n ?? 0) + 1), i = (c?.parts ?? 0) + 1;
    // Nobody is signed in: nothing of what was made is left behind, sent or not.
    const goes = v === null && (key === TOKEN || at.getItem(TOKEN) === null);
    if (c && c.last.length >= LONG && i <= MOST && !goes) {
      if (v === null) {
        await safe.put("dear", partName(key, i), { k: key, stamp: c.stamp, i, n, gone: true }, null, true);
        of.set(key, { ...c, gone: true, n, parts: i });
        return;
      }
      const from = alike(c.last, v), end = alike(c.last, v, from, true), mid = v.slice(from, v.length - end);
      if (mid.length * 2 < v.length) {
        await safe.put("dear", partName(key, i), { k: key, stamp: c.stamp, i, n, from, end, long: v.length, mid }, null, true);
        of.set(key, { ...c, last: v, gone: false, n, parts: i });
        return;
      }
    }
    const stamp = `${Date.now().toString(36)}.${n}`;
    await safe.put("dear", nameOf(key), { k: key, ...(v === null ? { gone: true } : { v }), n, stamp }, null, true);
    of.set(key, { last: v ?? "", gone: v === null, n, stamp, parts: 0 });
    // (parts of the text before it, which its stamp already says are nothing)
    if (c?.parts) await safe.drop("dear", Array.from({ length: c.parts }, (_, k) => partName(key, k + 1))).catch(() => {});
    if (goes) for (const [other, o] of of) if (o.gone && o.last && !dear.has(other)) { o.gone = false; dear.set(other, { v: null, n: o.n + 1 }); }
  };

  /** Once, when the start is over: what lies in the files and is of nothing any more. */
  const tidy = async (): Promise<void> => {
    const { of, over, read } = await there;
    if (!read) return;
    const count = counted(at);
    for (const [key, c] of of) {
      if (!c.gone && c.n <= count && at.getItem(key) === null && !dear.has(key) && !mine.full.has(key)) dear.set(key, { v: null, n: count });
    }
    if (over.length) await safe.drop("dear", over.splice(0));
    // Gone, and localStorage knew it when the app started: nothing can bring it back.
    for (const [key, c] of [...of]) {
      if (!c.gone || c.n > mine.count || dear.has(key)) continue;
      of.delete(key);
      await safe.drop("dear", [...Array.from({ length: Math.min(c.parts, MOST) }, (_, k) => partName(key, k + 1)), nameOf(key)]);
    }
    // The trial versions of 0.9.3 kept these among the settings.
    const old = (await written()).old.splice(0);
    if (old.length) await safe.drop("local", old);
  };

  // ------------------------------------------------------------- the settings

  let asked: Promise<{ now: Map<string, string>; old: string[] }> | undefined;
  const written = () => (asked ??= safe.heads("local").catch(() => []).then((rows) => {
    const now = new Map<string, string>(), old: string[] = [];
    for (const [name, h] of rows) if (DEAR.test(String(h.k))) old.push(name); else now.set(String(h.k), String(h.v));
    return { now, old };
  }));
  const writeRest = async (key: string): Promise<void> => {
    const { now: had } = await written(), now = at.getItem(key);
    if (now === (had.get(key) ?? null)) return;
    if (now === null) { await safe.drop("local", [nameOf(key)]); had.delete(key); }
    else { await safe.put("local", nameOf(key), { k: key, v: now }, null, true); had.set(key, now); }
  };

  // -------------------------------------------------------------- in turn

  /** One at a time, what is dear before the rest; said again while it was written, the last of it. */
  const work = async (): Promise<void> => {
    for (;;) {
      const next = dear.entries().next(), key = next.done && ripe && tidied ? rest.values().next() : null;
      try {
        if (!next.done) {
          const [k, said] = next.value;
          dear.delete(k);
          try { await writeDear(k, said); } catch (e) { if (!dear.has(k)) dear.set(k, said); throw e; }
        } else if (ripe && !tidied) { tidied = true; await tidy(); }
        else if (key && !key.done) {
          rest.delete(key.value);
          try { await writeRest(key.value); } catch (e) { rest.add(key.value); throw e; }
        } else { ripe = false; running = null; return; }
      } catch { running = null; soon(LATER); return; }
    }
  };
  const go = (): Promise<void> => (running ??= work());
  const flush = (): Promise<void> => {
    clearTimeout(timer);
    timer = undefined;
    ripe = true;
    return go();
  };

  let count = mine.count;
  const note = (self: Storage, key: string, v: string | null, room = true) => {
    if (self !== at || !ours(key)) return;
    if (!DEAR.test(key)) { rest.add(key); soon(LATER); return; }
    // (another window of the app counts too)
    count = Math.max(count, counted(at)) + 1;
    if (room) mine.full.delete(key); else mine.full.add(key);
    if (!mine.full.size) try { setItem.call(at, COUNT, String(count)); } catch { /* the files are the later then, and say the same */ }
    dear.set(key, { v, n: count });
    void go();
  };
  proto.setItem = function (key, value) {
    // (no room in localStorage: in the files all the same)
    try { setItem.call(this, key, value); } catch (e) { if (this === at && DEAR.test(String(key))) note(this, String(key), String(value), false); throw e; }
    note(this, String(key), String(value));
  };
  proto.removeItem = function (key) {
    const k = String(key), c = known?.of.get(k);
    // (let go of again and again, as a piece's edits are where there are none: nothing to write)
    const nothing = this === at && DEAR.test(k) && at.getItem(k) === null && !dear.has(k) && !!known && (!c || c.gone);
    removeItem.call(this, key);
    if (!nothing) note(this, k, null);
  };
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") void flush(); });
  soon(FIRST);
  return { flush };
}
