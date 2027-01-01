// The press that opens a piece answered with its page (`firstlook.ts` says
// which): what is got ready and when, the page laid over everything, and what
// is pressed meanwhile kept and carried out once the piece's screen can.
import { mount, tick, unmount } from "svelte";
import FirstCover from "../../components/piece/FirstCover.svelte";
import { afterFrame } from "../after.svelte";
import { density } from "../density.svelte";
import { heldMarkings } from "../markstore";
import { keptPrefs, prefsText } from "../prefstore";
import { whenQuiet } from "../quiet";
import type { Setlist } from "../setlists";
import { bookmarkText, loadBookmark, loadSettings } from "../viewer";
import { step } from "../timing";
import { way } from "../way";
import { UNSENT } from "./autosave.svelte";
import { keptEdits } from "./entries.svelte";
import { itemsOf, plan, targetOf, type Deps, type Plan, type PlannedPage, type Target } from "./firstlook";
import { glancesOf, loadPictures, renewPictures, wholePicture } from "./flatpic";
import { keptOnce } from "./kept";
import { nameOf } from "./nearby";
import { scanPicture, scanShape } from "./scanpic";
import { dropPicture, keepBitmap, KEPT_BYTES, watchChip } from "./pictures";

const read = async <T>(path: string): Promise<T | null> => { const r = await way.kept(path).catch(() => null); return r ? (await r.json()) as T : null; };
const deps: Deps = {
  read, stands: (path) => way.stands(path),
  said: (piece) => { let edits: string | null = null; try { edits = localStorage.getItem(UNSENT + piece); } catch { /* none */ } return `${prefsText()}|${bookmarkText(piece)}|${edits}`; },
  prefs: () => keptPrefs(), bookmark: loadBookmark, edits: keptEdits, kept: keptOnce, marks: heldMarkings, glances: glancesOf, shape: scanShape,
  room: () => (loadSettings().full ? { width: screen.width, height: screen.height } : { width: innerWidth, height: innerHeight }), density: () => density.now,
};

/** Plans held at most: no pictures, only where things are.  A long piece's is some 100 KB. */
const HELD = 24;
/** The pieces opened last, got ready too. */
const LATELY = "sheeets.lately", LATELY_MOST = 6;
const plans = new Map<string, Plan>();
const nameOfTarget = (t: Target) => `${t.setlist ?? ""}|${t.piece}`;

/** Which piece an entry of a set list is, by its address, and the list it was read from. */
const entries = new Map<string, { of: object; is: Target }>();
const listPath = (setlist: string) => `/api/setlists/${setlist}`;
async function resolve(hash: string): Promise<Target | null> {
  const t = targetOf(hash);
  if (!t || "piece" in t) return t;
  const of = way.stands(listPath(t.setlist)), items = of && (await read<Setlist>(listPath(t.setlist)))?.items, item = items?.[Math.max(0, Math.min(t.entry, items.length - 1))];
  if (!of || !item) return null;
  const is = { piece: item.piece_id, setlist: t.setlist };
  entries.set(hash, { of, is });
  return is;
}
async function ready(t: Target): Promise<Plan | null> {
  const name = nameOfTarget(t), had = plans.get(name), made = had?.still() ? had : await plan(deps, t).catch(() => null);
  plans.delete(name);
  if (made) plans.set(name, made);
  while (plans.size > HELD) plans.delete(plans.keys().next().value!);
  return made;
}
/** The plan there is for an address, where it still holds; nothing is waited for. */
function planNow(hash: string): Plan | null {
  const t = targetOf(hash), e = t && !("piece" in t) ? entries.get(hash) : undefined;
  const is = !t ? null : "piece" in t ? t : e && way.stands(listPath(t.setlist)) === e.of ? e.is : null, p = is && plans.get(nameOfTarget(is));
  return p?.still() ? p : null;
}

// ------------------------------------------------------------- pictures in hand
//
// The likeliest pieces' first pages are held finished, no more of them than Play
// holds of a piece; of the others the picture is in the worker's memory, packed
// (0.2 MB each), and some 20 ms away.  All are let go as a piece opens and as
// the app is put away.

const pictures = new Map<string, ImageBitmap>();
let holding = 0;
const named = (p: PlannedPage) => `${p.id}|${p.picture.width}x${p.picture.height}`, bytes = (p: PlannedPage) => p.picture.width * p.picture.height * 4;
function letGo(name: string): void { const b = pictures.get(name); if (!b) return; pictures.delete(name); holding -= b.width * b.height * 4; dropPicture(b); }
function letAllGo(): void { for (const name of [...pictures.keys()]) letGo(name); }
function hold(p: PlannedPage, bitmap: ImageBitmap): void {
  if (pictures.has(named(p)) || holding + bytes(p) > KEPT_BYTES) { dropPicture(bitmap); return; }
  pictures.set(named(p), bitmap);
  holding += bytes(p);
}
/** The finished picture of a page of a plan, got from the device. */
const fetched = async (p: PlannedPage, surface: Plan["surface"]): Promise<ImageBitmap | null> =>
  (surface === "scan" ? scanPicture(p.id, p.picture.width, p.picture.height) : ((await wholePicture(p.id, p.picture.width, p.picture.height))?.bitmap ?? null));
/** The same, no longer held here where it was. */
async function take(p: PlannedPage, surface: Plan["surface"]): Promise<ImageBitmap | null> {
  const had = pictures.get(named(p));
  if (had) { pictures.delete(named(p)); holding -= bytes(p); return had; }
  return fetched(p, surface);
}

// ------------------------------------------------------------- in quiet moments

/** The screen of an open piece (a row of the library is a `.piece` too). */
const OPEN = ".viewer[data-leaf]";
const LINKS = 'a[href^="#/piece/"][href$="/play"], a[href^="#/play/"]';
let calm: (() => void) | null = null, round = 0, left = false;
const lately = (): string[] => { try { const l = JSON.parse(localStorage.getItem(LATELY) ?? "[]"); return Array.isArray(l) ? l.filter((x) => typeof x === "string") : []; } catch { return []; } };
function soon(after = 400): void { round++; calm?.(); calm = whenQuiet(() => { calm = null; void look(); }, after, 300); }
/** What is on the screen now, and the last ones played, got ready one at a time, the likeliest first. */
async function look(): Promise<void> {
  const mine = ++round, over = () => mine !== round;
  if (document.visibilityState === "hidden" || document.querySelector(OPEN)) return;
  // (what a piece just left behind in the picture worker is let go)
  if (left) { left = false; renewPictures(); }
  const last = lately(), seen = [...document.querySelectorAll<HTMLAnchorElement>(LINKS)].filter((a) => { const r = a.getBoundingClientRect(); return r.height > 0 && r.bottom > 0 && r.top < innerHeight; }).map((a) => a.getAttribute("href")!);
  const wanted = [...new Set([...last.filter((h) => seen.includes(h)), ...seen.slice(0, HELD - LATELY_MOST), ...last])];
  const mineToo = new Set<string>(), packed: { page: string; size: string }[] = [];
  let room = KEPT_BYTES;
  for (const hash of wanted) {
    const t = await resolve(hash).catch(() => null), p = t && await ready(t);
    if (over()) return;
    const need = p ? p.pages.reduce((n, q) => n + bytes(q), 0) : 0;
    if (p && need <= room) {
      room -= need;
      for (const q of p.pages) mineToo.add(named(q));
      for (const q of p.pages) {
        if (pictures.has(named(q))) continue;
        for (const name of pictures.keys()) if (holding + bytes(q) > KEPT_BYTES && !mineToo.has(name)) letGo(name);
        const got = await fetched(q, p.surface);
        if (got) { if (over()) dropPicture(got); else hold(q, got); }
        if (over()) return;
      }
    } else if (p?.surface === "scan") room = 0; else if (p) { room = 0; packed.push(...p.pages.map((q) => ({ page: q.id, size: `${q.picture.width}x${q.picture.height}` }))); }
    await new Promise<void>((go) => whenQuiet(go, 10, 150));
    if (over()) return;
  }
  for (const name of [...pictures.keys()]) if (!mineToo.has(name)) letGo(name);
  await loadPictures(packed);
}

// ------------------------------------------------------------- the finger lands, and lifts

type Armed = { hash: string; plan: Plan; on: { state: "aside" | "in" | "caught"; laid: number }; bitmaps: ImageBitmap[]; made: ReturnType<typeof mount>; host: HTMLElement; slide: Animation | null; given: boolean; items: number };
/** `plan`: known already as the finger landed, or since. */
type Arming = { hash: string; plan: Plan | null; come: Promise<Armed | null> };
let armed: Armed | null = null, arming: Arming | null = null, unused: ReturnType<typeof setTimeout> | undefined;

function disarm(): void {
  clearTimeout(unused);
  arming = null;
  if (!armed) return;
  const a = armed;
  armed = null;
  a.slide?.cancel();
  void unmount(a.made);
  if (!a.given) a.plan.pages.forEach((p, k) => { if (a.on.state === "aside") hold(p, a.bitmaps[k]); else dropPicture(a.bitmaps[k]); });
}
function arm(hash: string): Arming {
  if (arming?.hash === hash) return arming;
  disarm();
  const one: Arming = { hash, plan: planNow(hash), come: Promise.resolve(null) };
  arming = one;
  step(one.plan ? "first: asked, known" : "first: asked");
  // (the frame that answers the finger first: most that land on a list are about to move it.  In the frame after it, no
  // timer: the browser holds timers back while a finger is down and may be going to scroll, 180 ms of them, 2027-01-01)
  const answered = new Promise<void>((go) => { requestAnimationFrame(() => requestAnimationFrame(() => go())); });
  one.come = (async () => {
    if (!one.plan) { const t = await resolve(hash); one.plan = t && await ready(t); step("first: known"); }
    const p = one.plan;
    if (!p || arming !== one) return null;
    const got = await Promise.all(p.pages.map((q) => take(q, p.surface)));
    step("first: picture here");
    await answered;
    const items = arming === one && got.every((g) => g) && p.still() ? itemsOf(p, heldMarkings(p.piece)) : null;
    if (!items) { got.forEach((g, k) => { if (g) hold(p.pages[k], g); }); return null; }
    const bitmaps = got as ImageBitmap[], on = $state({ state: "aside" as const, laid: 0 }) as Armed["on"];
    const made = mount(FirstCover, { target: document.body, props: { plan: p, bitmaps, items, on } }), host = document.querySelector<HTMLElement>("[data-first-cover]")!;
    // Moved in by an animation that stands ready: the compositor does it alone (`ahead.ts`).
    const slide = host.animate?.([{ transform: "translateX(0)", offset: 0 }, { transform: "translateX(-100vw)", offset: 0.0001 }, { transform: "translateX(-100vw)", offset: 1 }], { duration: 1000, fill: "both" }) ?? null;
    slide?.pause();
    armed = { hash, plan: p, on, bitmaps, given: false, host, slide, items: items.reduce((n, l) => n + l.length, 0), made };
    step("first: laid out");
    return armed;
  })().catch(() => null);
  // (the finger moved away: another button)
  clearTimeout(unused);
  unused = setTimeout(() => { if (arming === one && !covering) disarm(); }, 3000);
  return one;
}
/** Its picture and what is written on it are on the page laid beside the screen. */
const whole = (a: Armed) => a.on.laid >= a.plan.pages.length && !a.host.querySelector('[data-whole="0"]');

/** The address being opened under the page shown, or null. */
let covering: string | null = null;
/** It is being opened, and its page is not shown: what is seen is still the screen it was opened from. */
let bare = false;

/** From the press that opens a piece nothing reaches the screen it was pressed on: a turn made at once, before the piece
 *  was there, came down on the bin of a row of the library (an emulator, 2027-01-01).  It is kept, and the piece has it. */
function leave(hash: string): void {
  covering = hash;
  bare = true;
  catching(true);
  const began = performance.now();
  const wait = () => {
    if (!bare || covering !== hash) return;
    if (document.querySelector(OPEN)) { given = true; pump(); return; }
    if (performance.now() - began > 1500) { end(); return; }                // (it did not open)
    requestAnimationFrame(wait);
  };
  requestAnimationFrame(wait);
}
function show(a: Armed): void {
  clearTimeout(unused);
  bare = false;
  if (a.slide) { a.slide.currentTime = 500; a.slide.play(); } else a.on.state = "in";
  covering = a.hash;
  // The stand finds the very pictures, and makes none of its own.  (An original's it draws itself.)
  a.given = a.plan.surface === "score";
  if (a.given) a.plan.pages.forEach((p, k) => keepBitmap(nameOf(p.id, ""), p.picture.width, p.picture.height, a.bitmaps[k]));
  performance.mark?.("first page shown");
  catching(true);
  const began = performance.now();
  const wait = () => {
    if (armed !== a) return;
    const here = !!document.querySelector(OPEN);             // (a set list's address changes as it opens)
    if (!here && performance.now() - began > 1500 || document.querySelector(".viewer [data-fatal]")) { end(); return; }        // (gone elsewhere, or there is nothing to open)
    if ((here && standsOn(a)) || performance.now() - began > PATIENCE) { afterFrame(() => handOver(a)); return; }
    requestAnimationFrame(wait);
  };
  requestAnimationFrame(wait);
}
/** Shown, and the piece opened under it once it is on the glass: making its screen is most of a frame and more. */
function opened(a: Armed): void {
  show(a);
  afterFrame(() => {
    if (armed !== a) return;
    a.on.state = "in";
    void tick().then(() => { a.slide?.cancel(); a.slide = null; });
    location.hash = a.hash;
  });
}
/** A page known to be there is waited for this long after the finger has lifted; then the piece opens without it. */
const GRACE = 150;
function open(one: Arming): void {
  const began = performance.now();
  leave(one.hash);
  const go = () => {
    if (arming !== one) return;
    const a = armed;
    if (a && whole(a)) { if (a.plan.still()) { opened(a); return; } }
    else if (performance.now() - began < GRACE) { requestAnimationFrame(go); return; }
    location.hash = one.hash;
    late(one);
  };
  go();
}
/** Not ready as the finger lifted: the piece opens, and the page comes over it if it is there first. */
function late(one: Arming): void {
  void one.come.then((a) => { if (!a || armed !== a || (covering && !bare)) return; if (location.hash === one.hash && a.plan.still() && !standsOn(a)) { a.slide?.cancel(); a.slide = null; show(a); } else disarm(); });
}
/** After this long what is under the page is shown, whatever it is. */
const PATIENCE = 8000;
/** The piece's own screen shows the page, with what is written on it. */
function standsOn(a: Armed): boolean {
  const seen = [...document.querySelectorAll<HTMLElement>(".viewer .spot.seen[data-screen]")];
  if (!seen.length) return false;
  let marked = 0;
  for (const s of seen) {
    const p = s.querySelector<HTMLElement>(".page, .paper");
    if (!p || p.hasAttribute("data-bare") || p.dataset.drawn === "0" || (p.classList.contains("waiting") && p.dataset.music !== "whole")) return false;
    const d = s.querySelector<HTMLElement>(".drawn");
    if (d && d.dataset.whole !== "1") return false;
    if (d || s.querySelector(".marks path, .marks text")) marked++;
  }
  return !a.items || marked > 0;
}
function end(): void {
  const waits = bare;                                // (its page may come yet: `late`)
  covering = null; bare = false; catching(false); queue = []; fingers.clear();
  if (!waits) disarm();
}

// ------------------------------------------------------------- what is pressed meanwhile
//
// Nothing pressed on the page shown is lost: a turn, a tap, a pen's stroke is
// kept as it came and given to the piece's screen once that is there, in order,
// a frame apart as presses are.

type Event_ = PointerEvent | KeyboardEvent;
let queue: Event_[] = [], given = false;
const fingers = new Map<number, Element | null>();
const KINDS = ["pointerdown", "pointermove", "pointerup", "pointercancel"] as const;
/** Those given on, which are not to be kept again. */
const ours = new WeakSet<Event>();
const give = (to: Element | null | undefined, e: Event) => { ours.add(e); to?.dispatchEvent(e); };
function caught(e: Event): void {
  if (!covering || ours.has(e)) return;
  if (e instanceof KeyboardEvent && (e.ctrlKey || e.metaKey || e.altKey)) return;
  e.stopImmediatePropagation();
  if (e.cancelable) e.preventDefault();
  queue.push(e as Event_);
  if (given) pump();
}
/** A tap's click comes by itself, whatever became of its finger. */
function unheard(e: Event): void { if (covering && !given && !ours.has(e)) { e.stopImmediatePropagation(); e.preventDefault(); } }
function catching(on: boolean): void {
  given = false;
  const how = { capture: true, passive: false } as const;
  for (const k of KINDS) if (on) addEventListener(k, caught, how); else removeEventListener(k, caught, how);
  if (on) { addEventListener("keydown", caught, how); addEventListener("click", unheard, how); } else { removeEventListener("keydown", caught, how); removeEventListener("click", unheard, how); }
}
function again(e: Event_): void {
  if (e instanceof KeyboardEvent) { give(document.activeElement ?? document.body, new KeyboardEvent("keydown", { key: e.key, code: e.code, shiftKey: e.shiftKey, repeat: e.repeat, bubbles: true, cancelable: true })); return; }
  if (e.type === "pointerdown") fingers.set(e.pointerId, document.elementsFromPoint(e.clientX, e.clientY).find((el) => !el.closest("[data-first-cover]")) ?? null);
  const to = fingers.get(e.pointerId);
  if (e.type === "pointerup" || e.type === "pointercancel") fingers.delete(e.pointerId);
  const more = e.type === "pointermove" ? e.getCoalescedEvents?.() ?? [] : [];
  for (const one of more.length ? more : [e]) give(to, new PointerEvent(e.type, { bubbles: true, cancelable: true, composed: true, pointerId: e.pointerId, pointerType: e.pointerType, isPrimary: e.isPrimary, button: e.button, buttons: e.buttons,
    clientX: one.clientX, clientY: one.clientY, screenX: one.screenX, screenY: one.screenY, pressure: one.pressure, width: one.width, height: one.height, tiltX: one.tiltX, tiltY: one.tiltY }));
}
let pumping = false;
/** What was kept is given on; once it all is and no finger that came down on the page is still down, the piece's screen has the next itself. */
function pump(): void {
  if (pumping || !given) return;
  while (queue.length) {
    const e = queue.shift()!;
    try { again(e); } catch (error) { console.warn("A press while the piece was opening could not be given on:", error); }
    const over = e.type === "keydown" || (!fingers.size && (e.type === "pointerup" || e.type === "pointercancel"));
    if (over && queue.length) { pumping = true; afterFrame(() => { pumping = false; pump(); }); return; }
  }
  if (!fingers.size) end();
}
function handOver(a: Armed): void {
  if (armed !== a) return;
  a.slide?.cancel();
  a.slide = null;
  a.on.state = "caught";
  performance.mark?.("first page handed over");
  given = true;
  pump();
}

// ------------------------------------------------------------- listening

const linkOf = (e: Event): HTMLAnchorElement | null => (e.target instanceof Element ? e.target.closest<HTMLAnchorElement>(LINKS) : null);
/** How long after a start of the app, or its coming back, the first look is. */
const FIRST = 300;
/** From the app's start.  (A browser has no copy of its pieces: nothing to plan from.) */
export function startFirstLooks(): void {
  try { if (localStorage.getItem("sheeets.first-look") === "off") return; } catch { /* on */ }          // (to measure against: `app/late/steps.mjs`)
  addEventListener("pointerdown", (e) => { const a = linkOf(e); if (a && !covering) arm(a.getAttribute("href")!); }, { capture: true, passive: true });
  // (it was a scroll)
  addEventListener("pointercancel", () => { if (!covering) disarm(); }, { capture: true, passive: true });
  addEventListener("click", (e) => {
    const a = linkOf(e), hash = a?.getAttribute("href");
    if (!hash || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || covering) return;
    const one = arm(hash);
    if (one.plan?.still()) { e.preventDefault(); open(one); } else { if (location.hash !== hash) leave(hash); late(one); }
  });
  for (const k of ["scroll", "input", "resize"]) addEventListener(k, () => soon(), { capture: true, passive: true });
  addEventListener("hashchange", () => {
    const t = targetOf(location.hash);
    if (t) { left = true; round++; calm?.(); letAllGo(); try { localStorage.setItem(LATELY, JSON.stringify([location.hash, ...lately().filter((h) => h !== location.hash)].slice(0, LATELY_MOST))); } catch { /* not kept */ } } else { if (covering && !location.hash.startsWith("#/piece/") && !location.hash.startsWith("#/play/")) end(); soon(); }
  });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") { round++; calm?.(); plans.clear(); if (!covering) disarm(); letAllGo(); } else soon(FIRST); });
  // (the graphics chip lost what it held: those would be white)
  watchChip(letAllGo);
  soon(FIRST);
}
/** Somebody signed out: nothing of their pieces stays. */
export function forgetFirstLooks(): void { round++; plans.clear(); entries.clear(); disarm(); letAllGo(); try { localStorage.removeItem(LATELY); } catch { /* nothing kept */ } }
