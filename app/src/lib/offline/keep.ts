// Fetching the whole library to this device, so that a piece never opened on
// it opens with no network.
//
// Everything goes through the same `Api` a screen uses, and what the server
// answers is kept on the way (`local.ts`).  So this only has to ask for what a
// screen would: the pieces, each one's version, its original and markings,
// and what this device's own editor needs to draw the reading: the editor
// itself (once), what a version's editor is given to start (`edit/desk`),
// and the index of each print this device lays a piece out in, upright and
// lying, as the viewer's settings would have it for the piece alone and in
// each set list it is in.  The reading is drawn here (the piece screen's
// live drawing), not fetched as pictures.  For a piece with an original, its
// doubts and what was said about its bars too: Check loads them in idle time
// and must find them with no network.
//
// The app's own sounds that the pieces are played with are fetched last, one
// at a time and only when the owner is idle, and kept by `soundfiles.ts`: the
// app carries none of them (the owner, 2026-12-22: "On demand, kept"), so
// with no network a piece would otherwise play with stand-ins.  Which sounds
// a piece uses is remembered with it (`SOUNDS`), so that an unchanged piece
// is not asked for its sound again.
//
// It runs behind whatever the owner is doing (`link.svelte.ts` gives it
// `turn`), one request at a time, and what it looked at is kept on the device
// (`looked`, a fact on the shelf), so that a start of the app does not ask
// again for 171 pieces that have not changed (2026-12-11: 1,757 requests a
// cold start before, NOTES "The offline copy out of the way").
import type { Api } from "../api";
import { latestPath } from "../library";
import { markingsKept } from "../markstore";
import { indexPath, SCAN_WIDTH, scanPath } from "../pages";
import { inForce, placeOf, printOf, type AllPrefs, type Prefs } from "../prefs";
import { loadPrefs } from "../prefstore";
import type { Setlist } from "../setlists";
import type { Piece, Version } from "../types";
import type { Local } from "./local";
import type { Sound } from "../player";
import { soundPath } from "../piece/papers";
import { listed, partsOf, partsWantedBy } from "../samples";
import { forgetOthers, keepAhead } from "../soundfiles";

export type Shape = { width: number; height: number };
export type Progress = { done: number; total: number; pieces: number };

/** What was looked at, kept on the device: by piece (and `list:` set list),
 *  a hash of the row the list gave with its prints, and when.  `server`: the
 *  server's version then.  A release can change how a reading is drawn, and
 *  the index of a print kept from before it would not fit the editor this
 *  device runs after it (the editor's code is fetched again with it), so a
 *  new server version looks at everything again. */
export type Looked = { server: string; at: Record<string, [string, number]> };
const LOOKED = "looked";
/** The app's own sounds each piece is played with, by piece: [its mark when looked at, the sounds]. */
// (each piece's parts of the sounds, by sha256; "sounds" held whole sounds' names before 2026-12-23)
const SOUNDS = "soundparts";
/** A piece unchanged in the list is looked at again after a day or two
 *  (spread by its id, so that they do not all come due at once): what its row
 *  does not show (a doubt answered on another device) still arrives.  A piece
 *  screen asks afresh when opened anyway. */
export const LOOK_AGAIN = 24 * 3600 * 1000;
/** The memo is written down every so many pieces, so that a run cut short
 *  (the app closed) is not done again from the start. */
const SAVE_EVERY = 10;

const gone = (error: unknown) => (error as { status?: number }).status === 0;

/** A short hash of a string (53 bits, cyrb53): a row is a kilobyte or two,
 *  and the memo is written often. */
export function hashOf(text: string): string {
  let h1 = 0xdeadbeef, h2 = 0x41c6ce57;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    h1 = Math.imul(h1 ^ c, 2654435761);
    h2 = Math.imul(h2 ^ c, 1597334677);
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(36);
}

/** How long after it was looked at this one is due again: one to two days. */
const dueAfter = (key: string) => LOOK_AGAIN * (1 + (parseInt(hashOf(key).slice(-4), 36) % 1000) / 1000);

export function printsOf(piece: string, prefs: AllPrefs, lists: Setlist[], shapes: Shape[]): string[] {
  return [...drawnAs(piece, prefs, lists, shapes).keys()];
}
/** The same, and the settings each is first shown with. */
export function drawnAs(piece: string, prefs: AllPrefs, lists: Setlist[], shapes: Shape[]): Map<string, Prefs> {
  const out = new Map<string, Prefs>();
  for (const list of [null, ...lists.filter((l) => l.items.some((i) => i.piece_id === piece)).map((l) => l.id)]) {
    const values = inForce(prefs, list, piece).values;
    for (const s of shapes) { const print = printOf(values, placeOf(values, s.width, s.height)); if (!out.has(print)) out.set(print, values); }
  }
  return out;
}

/**
 * One whole look at the library.  Answers whether everything there is here
 * now.  Throws where the server is not there; a piece that could not be had
 * for another reason is left for the next time.  `turn` is waited for before
 * each request: the owner's own work goes first.
 * `pages`: what is got ready of the pieces' pages once every piece has been
 * looked at, before any sound: the sounds are hours the first time.
 */
export async function keepAll(api: Api, local: Local, shapes: Shape[], say: (p: Progress) => void, stop: () => boolean,
  turn: () => Promise<void> = async () => {}, pages: () => Promise<void> = async () => {}): Promise<boolean> {
  const started = Date.now(), wanted = new Set<string>();
  let whole = true;

  const ask = async <T>(path: string): Promise<T> => { wanted.add(path); await turn(); return api.get<T>(path); };
  /** Fetched only where it is not here. */
  const once = async (path: string) => {
    wanted.add(path);
    if (local.has(path)) return;
    await turn();
    await (await api.request("GET", path)).arrayBuffer();
  };
  /** Kept and the server has not changed since: not asked again. */
  const keptAlready = (path: string) => same && local.trusts(path);
  const each = async <T>(list: T[], work: (item: T) => Promise<unknown>) => {
    for (const item of list) {
      if (stop()) return;
      try { await work(item); } catch (error) { if (gone(error)) throw error; whole = false; }
    }
  };

  // The server's version: a new one draws differently (`Looked`).
  await turn();
  const health = await api.get<{ version?: string }>("/api/health").catch((e): { version?: string } => { if (gone(e)) throw e; return {}; });
  const server = health.version ?? "";
  const kept = await local.fact<Looked>(LOOKED).catch(() => undefined);
  const same = !!server && kept?.server === server;
  const memo: Looked = { server, at: same ? { ...kept!.at } : {} };
  const recordings = await listed();
  const heard: Record<string, [string, string[]]> = { ...((await local.fact<Record<string, [string, string[]]>>(SOUNDS).catch(() => undefined)) ?? {}) };
  const soundsOf = (sound: Partial<Sound> | null) => (sound && Array.isArray(sound.notes) && Array.isArray(sound.strokes) && Array.isArray(sound.rolls)
    ? partsWantedBy(recordings, sound as Sound).map((p) => p.sha) : []);
  /** The sound of a version kept, of several printed parts each one's: the recordings they play.  (A server from before 0.4 has none.) */
  const soundOf = async (version: string): Promise<string[] | null> => {
    const out = new Set<string>();
    for (let paper = 0, papers = 1; paper < papers; paper++) {
      if (paper && stop()) return null;
      const sound = await ask<Sound>(soundPath(version, paper)).catch((e) => { if (gone(e)) throw e; return null; });
      papers = sound?.papers ?? 1;
      for (const sha of soundsOf(sound)) out.add(sha);
    }
    return [...out];
  };
  let unsaved = 0;
  const save = async (force = false) => {
    if (!unsaved || (!force && unsaved < SAVE_EVERY)) return;
    unsaved = 0;
    await local.setFact(LOOKED, memo).catch(() => {});
  };
  const fresh = (key: string, mark: string) => {
    const last = memo.at[key];
    return !!last && last[0] === mark && Date.now() - last[1] < dueAfter(key);
  };
  const looked = (key: string, mark: string) => { memo.at[key] = [mark, Date.now()]; unsaved++; };
  const seen = new Set<string>();

  try {
    for (const path of ["/api/setup", "/api/formats"]) {
      if (keptAlready(path)) wanted.add(path); else await ask(path);
    }
    const pieces = await ask<Piece[]>("/api/pieces");
    const lists = await ask<Setlist[]>("/api/setlists");
    // the editor this device runs: asked when the server is another or it is not here, kept as it passes
    wanted.add("/desk/sheeets.zip");
    if (!keptAlready("/desk/sheeets.zip")) {
      await turn();
      // (a server with no editor to run here, or one that fails, stops nothing else)
      await api.request("GET", "/desk/sheeets.zip", undefined, true).then((r) => r.arrayBuffer()).catch(() => {});
    }
    await turn();
    const prefs = await loadPrefs(api);
    await each(lists, async (l) => {
      const key = `list:${l.id}`, mark = hashOf(JSON.stringify(l)), path = `/api/setlists/${l.id}`;
      seen.add(key);
      if (fresh(key, mark) && local.trusts(path)) { wanted.add(path); return; }
      await ask(path);
      looked(key, mark);
    });

    // What is kept, by the piece or version its address names: found once,
    // not by walking every kept address for each piece.
    const byOwner = new Map<string, string[]>();
    for (const path of local.paths()) {
      const owner = /^\/api\/(?:pieces|versions)\/([^/?]+)/.exec(path)?.[1];
      if (owner) { const all = byOwner.get(owner); if (all) all.push(path); else byOwner.set(owner, [path]); }
    }

    let done = 0;
    const tell = () => say({ done, total: pieces.length, pieces: pieces.length });
    tell();

    await each(pieces, async (row) => {
      const prints = printsOf(row.id, prefs, lists, shapes);
      const mark = hashOf(JSON.stringify([row, prints])), current = row.current_version_id;
      seen.add(row.id);
      // What a piece needs to open with no network is still here.
      const needed = [`/api/pieces/${row.id}`, latestPath(row.id),
        ...(current ? [`/api/versions/${current}`, `/api/versions/${current}/edit/desk`, ...prints.map((p) => indexPath(current, p))] : [])];
      if (fresh(row.id, mark) && needed.every((p) => local.trusts(p))) {
        for (const owner of current ? [row.id, current] : [row.id]) for (const path of byOwner.get(owner) ?? []) wanted.add(path);
        // (looked at before its sounds were remembered: asked once)
        if (current && heard[row.id]?.[0] !== mark) {
          const sounds = await soundOf(current);
          if (sounds) heard[row.id] = [mark, sounds];
        }
      } else {
        const all: string[] = [];
        const piece = await ask<Piece>(`/api/pieces/${row.id}`);
        await ask(latestPath(row.id));      // what the library shows unfolded: not every version (`library.ts`)
        const current = piece.current_version_id;
        for (let p = 1; p <= (piece.scan_pages ?? 0); p++) all.push(scanPath(row.id, p, SCAN_WIDTH));
        if (current) {
          await ask<Version>(`/api/versions/${current}`);
          if ((piece.scan_pages ?? 0) > 0) {
            await ask(`/api/pieces/${row.id}/feedback`);
            await ask(`/api/versions/${current}/feedback`);
          }
          await ask(`/api/versions/${current}/edit/desk`);
          // (a reading that cannot be drawn: that is the answer, and the rest of the piece is still kept.  Taken for
          // something missing, one such piece kept every look from being whole)
          for (const print of prints) await ask(indexPath(current, print)).catch((e) => { if ((e as { status?: number }).status !== 422) throw e; });
          await ask(`/api/versions/${current}/bars`).catch((e) => { if (gone(e)) throw e; });     // a server from before 0.3 has none
          const sounds = await soundOf(current);
          if (!sounds) return;
          heard[row.id] = [mark, sounds];
        }
        for (const path of all) { if (stop()) return; await once(path); }
        await turn();
        await markingsKept(api, row.id, current);
        looked(row.id, mark);
        await save();
      }
      done++;
      tell();
    });
    // (pieces and set lists that are gone are not remembered)
    if (!stop()) for (const key of Object.keys(memo.at)) if (!seen.has(key)) { delete memo.at[key]; unsaved++; }
    if (!stop()) for (const key of Object.keys(heard)) if (!seen.has(key)) delete heard[key];
  } finally {
    await save(true);
    await local.setFact(SOUNDS, heard).catch(() => {});
  }

  if (!stop()) await pages();

  // The sounds the pieces are played with, kept on this device; those the
  // app's list no longer names (made again since) let go.
  if (stop()) return false;
  // First the parts the pieces' notes play, then the rest of those sounds (a part played on another
  // instrument or the instrument played live, with no network): a sound is fetched in parts, by sha256.
  const parts = new Map<string, { key: string; sha: string; bytes: number }>();
  for (const [key, is] of Object.entries(recordings.sounds)) for (const [sha, bytes] of partsOf(is)) parts.set(sha, { key, sha, bytes });
  const asked = [...new Set(Object.values(heard).flatMap(([, k]) => k))].map((sha) => parts.get(sha)).filter((p): p is { key: string; sha: string; bytes: number } => !!p);
  const used = new Set(asked.map((p) => p.key)), first = new Set(asked.map((p) => p.sha));
  const rest = [...parts.values()].filter((p) => used.has(p.key) && !first.has(p.sha));
  if (!(await keepAhead(asked, turn, stop))) whole = false;
  if (!stop()) await keepAhead(rest, turn, stop);
  await forgetOthers(new Set(parts.keys())).catch(() => 0);

  if (stop()) return false;
  // What nothing asked for and nobody has opened since yesterday.
  if (whole) await local.prune(wanted, started - 24 * 3600 * 1000);
  return whole;
}

/** Everything is looked at again on the next run: asked for in Settings, or
 *  the copy thrown away. */
export async function lookAgain(local: Local | null): Promise<void> {
  await local?.setFact(LOOKED, null).catch(() => {});
}
