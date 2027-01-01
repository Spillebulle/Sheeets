// The app's copy of the library, running: when it is brought up to date, when
// what was said with no network is sent, and what the screens say about it.
// In a browser none of this starts and every request goes straight out.
import { Api } from "../api";
import { api, desk, route, server, session, shell, signOut, way } from "../client.svelte";
import { keepMarkingsIn, markingsKept, nothingKept, type Kept, type Seen } from "../markstore";
import { forgetUnsent, sendUnsent, signOutWarning, unsentEdits } from "../piece/sender.svelte";
import { forgetPrefs, loadPrefs } from "../prefstore";
import { forgetLists, sendLists } from "../listkeep";
import { Desk } from "../desk";
import { keptOnce } from "../piece/kept";
import { keepPages, readyPieces, type Glancing } from "./ahead";
import { density } from "../density.svelte";
import { GLANCED_BY, pictureMade, tidyGlances } from "../piece/flatpic";
import { between } from "../quiet";
import { clearPictures } from "../piece/flatpic";
import { copySounds, setWays } from "../soundfiles";
import { AMISS, begin, type Footing } from "./begin";
import type { Guarded } from "./guard";
import { keepAll, lookAgain, type Shape } from "./keep";
import { Local, type Refusal } from "./local";
import { calm, type Calm } from "./polite";
import { allTwins, alsoTwin, losses, theSafe, type Loss } from "./safe";
import { openShelf, type Shelf } from "./shelf";

const ON = "sheeets.offline";
const SHAPES = "sheeets.shapes";
const OLD_MARKS = "sheeets.marks.";
const CHECK = 15_000;
const LOOK = 15 * 60 * 1000;
/** The first look after a start: the first screen has the server to itself. */
const FIRST_LOOK = 25_000;

export const link = $state({
  here: false,                       // there is a copy (the app), or could be
  on: true,                          // the person wants one
  online: true,
  waiting: 0,                        // things said here that the server does not know
  refused: [] as Refusal[],
  sent: 0,                           // goes up when what waited (said with no network) has been sent
  size: 0, pieces: 0,
  busy: false, done: 0, total: 0,
  checked: 0,                        // when everything was last here, ms
  trouble: "",
  footing: "whole" as Footing,       // what the copy stands on (`begin.ts`)
  amiss: "",                         // and what is wrong with it, in words
  mended: null as Loss | null,       // the last time the WebView lost what was here, and the app's own files had it
});

let local: Local | null = null;
/** The copy's own way to the server, past the count of what screens ask. */
let copyApi: Api | null = null;
/** And its way to ask for a drawn page by it: no editor is started. */
let copyDesk: Desk | null = null;
const marks = new Map<string, Kept>();          // drawn here and not sent, by piece

/** The pages drawn and kept on this device (`piece/kept.ts`), in bytes. */
let pagesSize = 0;
async function forgetPages(): Promise<void> {
  await keptOnce().then((store) => store.clear()).catch(() => {});
  await clearPictures().catch(() => {});
  pagesSize = 0;
}

function tally(): void {
  if (!local) return;
  link.online = local.online;
  link.waiting = local.waiting + [...marks.values()].reduce((n, k) => n + k.pending.length, 0);
  link.refused = local.refused;
  link.size = local.size + pagesSize;
}

async function openMarks(from: Shelf): Promise<void> {
  for (const [piece, kept] of await from.all<Kept>("pending")) marks.set(String(piece), kept);
  // Those of the version before, which kept them in a smaller place.
  for (const key of Object.keys(localStorage).filter((k) => k.startsWith(OLD_MARKS))) {
    const piece = key.slice(OLD_MARKS.length);
    try {
      const kept = JSON.parse(localStorage.getItem(key) ?? "null") as Kept | null;
      if (kept && Array.isArray(kept.pending) && !marks.has(piece)) {
        marks.set(piece, { pending: kept.pending, refused: kept.refused ?? [] });
        await from.put("pending", piece, marks.get(piece));
      }
      localStorage.removeItem(key);
    } catch { /* left where it is */ }
  }
  keepMarkingsIn({
    load: (piece) => marks.get(piece) ?? { pending: [], refused: [] },
    save: (piece, kept) => {
      const plain = JSON.parse(JSON.stringify(kept)) as Kept;
      const none = nothingKept(kept);
      if (none) marks.delete(piece); else marks.set(piece, plain);
      (none ? from.del("pending", piece) : from.put("pending", piece, plain)).catch((e) => { link.trouble = (e as Error).message; });
      tally();
    },
    keep: (piece, seen) => {
      // (the database copies it as it is put: by hand first only where something in it
      // cannot be copied so.  5,039 markings: 36 ms of 58 on the tablet, 2026-12-21)
      (seen ? from.put("marks", piece, seen).catch(() => from.put("marks", piece, JSON.parse(JSON.stringify(seen)))) : from.del("marks", piece)).catch(() => {});
    },
    recall: (piece) => from.get<Seen>("marks", piece),
  });
}

let starting: Promise<void> | null = null, mending = false;

/** The copy begun, on the best there is to be had (`begin.ts`). */
function startOn(first: string[]): Promise<void> {
  return (starting ??= begin({ open: () => openShelf(), safe: theSafe(), mending: () => { mending = true; } }, async (from, kept) => {
    const made = new Local(from, (input, init) => fetch(input, init), () => server.base, () => session.token, {
      changed: tally,
      back: () => { sendMarks().finally(() => soon(1000)); },
      // (an edit sent while online changes nothing a screen does not know)
      written: (queued) => { if (queued) link.sent++; soon(20_000); },
    });
    const checked = made.fact<number>("checked"), pieces = made.fact<number>("pieces");
    await Promise.all([made.open(first), openMarks(from)]);
    made.keeping = link.on;
    if (kept && (kept.said || kept.answers)) await made.doneAgain();
    const [last, many] = [(await checked) ?? 0, (await pieces) ?? 0];
    // (nothing below fails: what is tried after a failure finds everything as it was)
    local = made;
    copyApi = new Api(() => server.base, () => session.token, (why) => signOut(why), (input, init) => made.fetch(input, init));
    copyDesk = new Desk(copyApi, () => null);
    setWays({ ahead: (path) => copyApi!.request("GET", path) });
    way.fetch = (input, init) => screens(made, input, init);
    way.kept = (path) => made.atHand(path);
    way.stands = (path) => made.stands(path);
    way.forget = forget;
    way.entered = () => soon(5000);      // the first look is not at a quarter past
    link.checked = last;
    link.pieces = many;
    link.mended = losses().filter((l) => l.what !== "local").at(-1) ?? null;
    return kept;
  }).then(({ footing, made }) => {
    link.footing = footing;
    link.amiss = AMISS[footing];
    // (last: the first screen asks again as it sees it, `App.svelte`)
    link.here = true;
    // (with no network they go into the copy and its queue: the lists are seen as they were left)
    if (made && session.token) void sendLists(api);
    if (made) void copyOn(made, footing === "whole");
    tally();
  }).finally(() => { starting = null; }));
}

/** "Try again", where there is nothing to show.  A start still under way is waited for, for a while; one that came to
 *  nothing is made once more, unless something was said since that only it holds. */
export async function copyAgain(): Promise<void> {
  if (!shell || (!starting && link.here && (link.footing === "whole" || local?.waiting || marks.size))) return;
  await Promise.race([startOn(["/api/setup"]), new Promise((r) => setTimeout(r, 12_000))]).catch(() => {});
}

/** Before the first screen.  Never in its way for long. */
export async function startCopy(first: string[] = []): Promise<void> {
  if (!shell) return;
  try { link.on = localStorage.getItem(ON) !== "0"; } catch { /* on */ }
  const start = startOn(first);
  await Promise.race([start, new Promise((r) => setTimeout(r, 3000))]).catch(() => {});
  // (the copy was lost and is being put back: with no network there is nothing to show without it)
  if (mending) await Promise.race([start, new Promise((r) => setTimeout(r, 12_000))]).catch(() => {});
  navigator.storage?.persist?.().catch(() => {});       // not to be thrown away for room
  addEventListener("online", () => { local?.check(); });
  addEventListener("offline", () => { local?.check(); });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") return;
    local?.check();
    if (Date.now() - link.checked > LOOK) soon(3000);
  });
  setInterval(() => {
    if (!local || !session.token) return;
    // (put away with nothing to send: asked when it is back, above)
    if (document.visibilityState === "hidden" && !local.waiting && !drawn()) return;
    if (!local.online) local.check();
    else if (local.waiting) local.flush();
    else if (drawn()) sendMarks();
  }, CHECK);
  setInterval(() => soon(0), LOOK);
  for (const kind of ["pointerdown", "keydown", "wheel"]) addEventListener(kind, () => { busyAt = Date.now(); }, { capture: true, passive: true });
  addEventListener("hashchange", () => { busyAt = Date.now(); });
  soon(FIRST_LOOK);
  // The drawn pages' store opened now, not by the first piece: with the whole
  // library in it its list of names is a few thousand rows.
  setTimeout(() => { void keptOnce().then((store) => store.size()).then((n) => { pagesSize = n; tally(); }).catch(() => {}); }, 1500);
}

// ------------------------------------------- the same in the app's own files

/** The first copying after a start: the first screen has the device to itself. */
const FIRST_COPY = 20_000;
const NEXT_COPY = 3000;

/** What was lost put back, then what is new here copied to the app's own
 *  files (`safe.ts`), a record at a time and in quiet moments; for as long as
 *  the app runs. */
let copying = false;
async function copyOn(kept: Guarded, filled: boolean): Promise<void> {
  const rest = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
  // (put away it goes on for as long as the device lets it: nothing is waited for there)
  const free = () => calm(signals, () => document.visibilityState === "hidden");
  // (a database of this run alone is not filled: each answer is read from the files as it is asked for)
  if (kept.answers && filled) while (await kept.refill()) await rest(0);
  alsoTwin(kept.copy);
  if (copying) return;
  copying = true;
  await rest(FIRST_COPY);
  await keptOnce();
  copySounds();
  await import("../sampler/store").then((m) => m.copySets()).catch(() => {});
  for (const twin of allTwins()) { await free(); await twin.look().catch(() => {}); }
  for (;;) {
    for (const twin of allTwins()) {
      for (;;) { if (!twin.waiting) break; await free(); if (!(await twin.step())) break; }
      if (twin.trouble) console.warn(`Not copied to the app's own files (${twin.space}): ${twin.trouble}`);
    }
    await rest(NEXT_COPY);
  }
}

// ------------------------------------------------- what the owner is doing

let asking = 0, busyAt = 0, eager = false;
/** Not what a screen waits for: the server's health, asked every few
 *  seconds, and a job followed, which stays open. */
const BACKGROUND = /\/api\/health$|\/events$/;

/** A screen's request, counted while it is on its way (`polite.ts`). */
function screens(made: Local, input: string, init?: RequestInit): Promise<Response> {
  if (BACKGROUND.test(input.split("?")[0])) return made.fetch(input, init);
  asking++; busyAt = Date.now();
  return made.fetch(input, init).finally(() => { asking--; busyAt = Date.now(); });
}

const signals: Calm = {
  now: () => Date.now(),
  hidden: () => document.visibilityState === "hidden",
  onPiece: () => route.parts[0] === "piece" || route.parts[0] === "play",
  asking: () => asking,
  busyAt: () => busyAt,
  eager: () => eager,
};

/** Whether anything drawn waits to be sent (what else is kept beside it waits for the piece to be opened). */
const drawn = (): boolean => [...marks.values()].some((k) => k.pending.length || k.refused.length);
/** The markings of every piece, whichever is open, and the viewer's settings. */
async function sendMarks(): Promise<void> {
  for (const [piece, kept] of [...marks]) {
    if (!local?.online) return;
    if (kept.pending.length) await markingsKept(api, piece, null).catch(() => {});
  }
  await loadPrefs(api).catch(() => {});
}

// ------------------------------------------------------- the shapes of pages

/** Not what a keyboard leaves of one: the owner's tablet had 800 x 115 kept as its screen lying (2026-12-24). */
const aScreen = (size: Shape | undefined): size is Shape => !!size && Math.min(size.width, size.height) >= 300;

/** The viewer tells which screens it is drawn on, so that those are the ones
 *  kept.  Before it has been opened a tablet's whole screen is guessed. */
export function shapeSeen(size: Shape): void {
  if (!shell || !aScreen(size)) return;
  const all = shapesSeen(), lie = size.width > size.height ? "lying" : "upright";
  const was = all[lie];
  if (was && was.width === size.width && was.height === size.height && (all.last ?? "upright") === lie) return;
  try { localStorage.setItem(SHAPES, JSON.stringify({ ...all, last: lie, [lie]: { width: size.width, height: size.height } })); } catch { /* guessed again */ }
  soon(60_000);
}

/** The screen the viewer was last on: its pages are the ones kept ahead. */
function lastShape(): Shape {
  const [upright, lying] = shapes();
  return shapesSeen().last === "lying" ? lying : upright;
}

function shapesSeen(): { upright?: Shape; lying?: Shape; last?: "upright" | "lying" } {
  try {
    const { upright, lying, last } = JSON.parse(localStorage.getItem(SHAPES) ?? "{}") ?? {};
    return { ...(aScreen(upright) ? { upright } : {}), ...(aScreen(lying) ? { lying, last } : last === "lying" ? {} : { last }) };
  } catch { return {}; }
}

function shapes(): Shape[] {
  const seen = shapesSeen();
  const short = Math.min(screen.width, screen.height), long = Math.max(screen.width, screen.height);
  return [seen.upright ?? { width: short, height: long }, seen.lying ?? { width: long, height: short }];
}

// --------------------------------------------------------- bringing it here

let timer: ReturnType<typeof setTimeout> | undefined, due = Infinity, again = false, looking = false;

/** Look at the library, not later than this from now. */
export function soon(ms: number): void {
  if (!local) return;
  const at = Date.now() + ms;
  if (timer && due <= at) return;
  clearTimeout(timer);
  due = at;
  timer = setTimeout(() => { timer = undefined; due = Infinity; look(); }, ms);
}

async function look(): Promise<void> {
  if (!local || !link.on || !session.token || !server.base) return;
  if (looking) { again = true; return; }
  if (!local.online && !(await local.check())) return;
  const here = local, token = session.token;
  looking = true;
  link.busy = true; link.trouble = ""; link.done = 0; link.total = 0;
  try {
    await here.flush();
    await sendUnsent().catch(() => {});        // edits kept for pieces not open
    // (`again`: something was said since, or the quarter of an hour is up.  What is left is gone on with after it.)
    const stop = () => !link.on || session.token !== token, cut = () => stop() || (looked && again);
    let looked = false;
    const whole = await keepAll(copyApi ?? api, here, shapes(), (p) => { link.done = p.done; link.total = p.total; tally(); },
      cut, () => calm(signals, cut), async () => { looked = true; link.busy = false; tally(); await fetchPages(here, cut); });
    if (session.token !== token) return;
    link.pieces = link.total;
    if (whole) link.checked = Date.now();
    else if (link.on && !cut()) link.trouble = "Some of it could not be fetched. It is tried again later.";
    await here.setFact("checked", link.checked);
    await here.setFact("pieces", link.pieces);
    link.busy = false;
    tally();
  } catch (error) {
    if (local.online) link.trouble = (error as Error).message;
  } finally {
    link.busy = false;
    looking = false;
    eager = false;
    tally();
    if (again) { again = false; soon(5000); }
  }
}

/** Every piece has been looked at; now their pages, for as long as it takes.
 *  It stops for the next look, and goes on after it.  Not after the sounds,
 *  nor only where all of those came: on the owner's tablet that was never
 *  (2026-12-24: the last whole look was 15 days before). */
async function fetchPages(here: Local, stop: () => boolean): Promise<void> {
  try {
    const store = await keptOnce(), prefs = await loadPrefs(copyApi ?? api);
    await keepPages(copyDesk ?? desk, here, store, prefs, lastShape(), stop, () => calm(signals, stop), GLANCES);
    pagesSize = await store.size();
  } catch (error) { console.warn("The pages kept ahead stopped here, and go on at the next look:", error); }
}

const GLANCES: Glancing = { get by() { return `${GLANCED_BY}@${density.now}`; }, made: (key, id, width) => pictureMade(key, id, width, density.now), tidy: tidyGlances };

/** These pieces are likely played next (a set list is on the screen): their
 *  pages and their pictures here before Play is pressed.  Most are, and then
 *  nothing is done.  Call what is returned as the screen goes. */
export function likelyNext(ids: string[]): () => void {
  let over = false, end = () => {};
  if (!link.on || !ids.length) return () => {};
  void (async () => {
    const began = performance.now();
    const turn = async () => { const { still, stop } = between(400, began); end = stop; await still; };
    const { still, stop } = between(400, began, 600);
    end = stop;
    await still;
    if (over || !local) return;
    await readyPieces(copyDesk ?? desk, local, await keptOnce(), await loadPrefs(copyApi ?? api), lastShape(), ids, () => over, turn, GLANCES);
  })().catch(() => {});
  return () => { over = true; end(); };
}

/** Asked for in Settings. */
export function lookNow(): void { eager = true; void lookAgain(local).then(() => soon(0)); }

export async function setKeeping(on: boolean): Promise<void> {
  link.on = on;
  try { localStorage.setItem(ON, on ? "1" : "0"); } catch { /* this visit only */ }
  if (!local) return;
  local.keeping = on;
  if (on) { lookNow(); return; }
  await lookAgain(local);
  await local.clear(false);
  await forgetPages();
  link.checked = 0; link.pieces = 0;
}

export async function refusalsSeen(): Promise<void> { await local?.seen(); }

/** Somebody signed out: nothing of theirs stays on the device. */
async function forget(): Promise<void> {
  await lookAgain(local);
  marks.clear();
  forgetUnsent();
  forgetLists();
  forgetPrefs();
  void import("../piece/firstcover.svelte").then((m) => m.forgetFirstLooks()).catch(() => {});
  await local?.clear(true);
  // (the copy is not in the database this time, and what is there is theirs)
  if (link.footing === "no database" || link.footing === "nothing") try { indexedDB.deleteDatabase("sheeets"); } catch { /* it could not be opened either */ }
  await forgetPages();
  link.checked = 0; link.pieces = 0;
  tally();
}

/** What is asked before signing out, where something would be lost by it. */
export function leaving(): boolean {
  // (edits to the reading that autosave has not sent count too)
  const n = link.waiting + unsentEdits();
  return !n || confirm(signOutWarning(n, !!local));
}

export function bytes(n: number): string {
  if (n < 1e6) return `${Math.max(1, Math.round(n / 1e3))} KB`;
  return n < 1e9 ? `${Math.round(n / 1e6)} MB` : `${(n / 1e9).toFixed(1)} GB`;
}
