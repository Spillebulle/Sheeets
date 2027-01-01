// The press that opens a piece answered with its page (`firstlook.ts` says
// which): what is got ready and when, the page laid over everything, and what
// is pressed meanwhile kept and carried out once the piece's screen can.
import { mount, unmount } from "svelte";
import FirstCover from "../../components/piece/FirstCover.svelte";
import { afterFrame } from "../after.svelte";
import { density } from "../density.svelte";
import { heldMarkings } from "../markstore";
import { keptPrefs } from "../prefstore";
import { AFTER_PRESS, whenQuiet } from "../quiet";
import type { Setlist } from "../setlists";
import { loadBookmark, loadSettings } from "../viewer";
import { way } from "../way";
import { keptEdits } from "./entries.svelte";
import { itemsOf, plan, stampOf, targetOf, type Deps, type Plan, type Target } from "./firstlook";
import { glancesOf, renewPictures, wholePicture } from "./flatpic";
import { keptOnce } from "./kept";
import { nameOf } from "./nearby";
import { dropPicture, keepBitmap } from "./pictures";

const read = async <T>(path: string): Promise<T | null> => { const r = await way.kept(path).catch(() => null); return r ? (await r.json()) as T : null; };
const deps: Deps = {
  read, prefs: () => keptPrefs(), bookmark: loadBookmark, edits: keptEdits, kept: keptOnce, marks: heldMarkings, glances: glancesOf,
  room: () => (loadSettings().full ? { width: screen.width, height: screen.height } : { width: innerWidth, height: innerHeight }), density: () => density.now,
};

/** Plans held at most: no pictures, only where things are.  A long piece's is some 100 KB. */
const HELD = 24;
/** The pieces opened last, got ready too. */
const LATELY = "sheeets.lately", LATELY_MOST = 6;
const plans = new Map<string, Plan>();
const nameOfTarget = (t: Target) => `${t.setlist ?? ""}|${t.piece}`;

async function resolve(hash: string): Promise<Target | null> {
  const t = targetOf(hash);
  if (!t || "piece" in t) return t;
  const items = (await read<Setlist>(`/api/setlists/${t.setlist}`))?.items, item = items?.[Math.max(0, Math.min(t.entry, items.length - 1))];
  return item ? { piece: item.piece_id, setlist: t.setlist } : null;
}
async function ready(t: Target): Promise<Plan | null> {
  const name = nameOfTarget(t), had = plans.get(name);
  if (had && had.stamp === stampOf(deps, t) && (await read<{ current_version_id: string }>(`/api/pieces/${t.piece}`))?.current_version_id === had.version) return had;
  const made = await plan(deps, t).catch(() => null);
  plans.delete(name);
  if (made) plans.set(name, made);
  while (plans.size > HELD) plans.delete(plans.keys().next().value!);
  return made;
}

// ------------------------------------------------------------- in quiet moments

const LINKS = 'a[href^="#/piece/"][href$="/play"], a[href^="#/play/"]';
let calm: (() => void) | null = null, round = 0;
const lately = (): string[] => { try { const l = JSON.parse(localStorage.getItem(LATELY) ?? "[]"); return Array.isArray(l) ? l.filter((x) => typeof x === "string") : []; } catch { return []; } };
function soon(after = 400): void { calm?.(); calm = whenQuiet(() => { calm = null; void look(); }, after, 400); }
/** What is on the screen now, and the last ones played, planned one at a time. */
async function look(): Promise<void> {
  const mine = ++round;
  if (document.visibilityState === "hidden" || document.querySelector(".piece")) return;
  const near = [...document.querySelectorAll<HTMLAnchorElement>(LINKS)].filter((a) => { const r = a.getBoundingClientRect(); return r.height > 0 && r.bottom > -200 && r.top < innerHeight + 200; }).map((a) => a.getAttribute("href")!);
  for (const hash of [...near.slice(0, HELD - LATELY_MOST), ...lately()]) {
    const t = await resolve(hash).catch(() => null);
    if (t) await ready(t);
    await new Promise<void>((go) => whenQuiet(go, 10, 150));
    if (mine !== round) return;
  }
  // (what a piece just left behind in the picture worker is let go, and a fresh one is up for the next)
  renewPictures();
}

// ------------------------------------------------------------- the finger lands, and lifts

type Armed = { hash: string; plan: Plan; on: { state: "aside" | "in" | "caught"; laid: number }; bitmaps: ImageBitmap[]; made: ReturnType<typeof mount>; given: boolean; items: number };
let armed: Armed | null = null, arming: { hash: string; come: Promise<Armed | null> } | null = null, unused: ReturnType<typeof setTimeout> | undefined;

function disarm(): void {
  clearTimeout(unused);
  arming = null;
  if (!armed) return;
  const a = armed;
  armed = null;
  void unmount(a.made);
  if (!a.given) for (const b of a.bitmaps) dropPicture(b);
}
function arm(hash: string): Promise<Armed | null> {
  if (arming?.hash === hash) return arming.come;
  disarm();
  const one: NonNullable<typeof arming> = { hash, come: Promise.resolve(null) };
  arming = one;
  one.come = (async () => {
    const t = await resolve(hash), p = t && await ready(t);
    if (!p || arming !== one) return null;
    const got = await Promise.all(p.pages.map((q) => wholePicture(q.id, q.picture.width, q.picture.height))), items = itemsOf(p, heldMarkings(p.piece));
    if (got.some((g) => !g) || !items || arming !== one) { for (const g of got) if (g) dropPicture(g.bitmap); return null; }
    const bitmaps = got.map((g) => g!.bitmap), on = $state({ state: "aside" as const, laid: 0 }) as Armed["on"];
    armed = { hash, plan: p, on, bitmaps, given: false, items: items.reduce((n, l) => n + l.length, 0), made: mount(FirstCover, { target: document.body, props: { plan: p, bitmaps, items, on } }) };
    return armed;
  })().catch(() => null);
  // (the finger moved away: a scroll, another button)
  clearTimeout(unused);
  unused = setTimeout(() => { if (arming === one && !covering) disarm(); }, 3000);
  return one.come;
}

/** The address being opened under the page shown, or null. */
let covering: string | null = null;

function show(a: Armed): void {
  clearTimeout(unused);
  a.on.state = "in";
  covering = a.hash;
  // The stand finds the very pictures, and makes none of its own.
  a.given = true;
  a.plan.pages.forEach((p, k) => keepBitmap(nameOf(p.id, ""), p.picture.width, p.picture.height, a.bitmaps[k]));
  performance.mark?.("first page shown");
  catching(true);
  const began = performance.now();
  const wait = () => {
    if (armed !== a) return;
    const here = !!document.querySelector(".piece");             // (a set list's address changes as it opens)
    if (!here && performance.now() - began > 1500 || document.querySelector(".piece [data-fatal]")) { end(); return; }        // (gone elsewhere, or there is nothing to open)
    if ((here && standsOn(a)) || performance.now() - began > PATIENCE) { afterFrame(() => handOver(a)); return; }
    requestAnimationFrame(wait);
  };
  requestAnimationFrame(wait);
}
/** After this long what is under the page is shown, whatever it is. */
const PATIENCE = 8000;
/** The piece's own screen shows the page, with what is written on it. */
function standsOn(a: Armed): boolean {
  const seen = [...document.querySelectorAll<HTMLElement>(".piece .spot.seen[data-screen]")];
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
function end(): void { covering = null; catching(false); queue = []; fingers.clear(); disarm(); }

// ------------------------------------------------------------- what is pressed meanwhile
//
// Nothing pressed on the page shown is lost: a turn, a tap, a pen's stroke is
// kept as it came and given to the piece's screen once that is there, in order,
// a frame apart as presses are.

type Event_ = PointerEvent | KeyboardEvent;
let queue: Event_[] = [], given = false;
const fingers = new Map<number, Element | null>();
const KINDS = ["pointerdown", "pointermove", "pointerup", "pointercancel"] as const;
function caught(e: Event): void {
  if (!covering || !e.isTrusted) return;
  if (e instanceof KeyboardEvent && (e.ctrlKey || e.metaKey || e.altKey)) return;
  e.stopImmediatePropagation();
  if (e.cancelable) e.preventDefault();
  queue.push(e as Event_);
  if (given) pump();
}
function catching(on: boolean): void {
  given = false;
  const how = { capture: true, passive: false } as const;
  for (const k of KINDS) if (on) addEventListener(k, caught, how); else removeEventListener(k, caught, how);
  if (on) addEventListener("keydown", caught, how); else removeEventListener("keydown", caught, how);
}
function again(e: Event_): void {
  if (e instanceof KeyboardEvent) { (document.activeElement ?? document.body).dispatchEvent(new KeyboardEvent("keydown", { key: e.key, code: e.code, shiftKey: e.shiftKey, repeat: e.repeat, bubbles: true, cancelable: true })); return; }
  if (e.type === "pointerdown") fingers.set(e.pointerId, document.elementsFromPoint(e.clientX, e.clientY).find((el) => !el.closest("[data-first-cover]")) ?? null);
  const to = fingers.get(e.pointerId);
  if (e.type === "pointerup" || e.type === "pointercancel") fingers.delete(e.pointerId);
  const more = e.type === "pointermove" ? e.getCoalescedEvents?.() ?? [] : [];
  for (const one of more.length ? more : [e]) to?.dispatchEvent(new PointerEvent(e.type, { bubbles: true, cancelable: true, composed: true, pointerId: e.pointerId, pointerType: e.pointerType, isPrimary: e.isPrimary, button: e.button, buttons: e.buttons,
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
  a.on.state = "caught";
  performance.mark?.("first page handed over");
  given = true;
  pump();
}

// ------------------------------------------------------------- listening

const linkOf = (e: Event): HTMLAnchorElement | null => (e.target instanceof Element ? e.target.closest<HTMLAnchorElement>(LINKS) : null);
/** From the app's start.  (A browser has no copy of its pieces: nothing to plan from.) */
export function startFirstLooks(): void {
  try { if (localStorage.getItem("sheeets.first-look") === "off") return; } catch { /* on */ }          // (to measure against: `app/late/steps.mjs`)
  addEventListener("pointerdown", (e) => { const a = linkOf(e); if (a && !covering) void arm(a.getAttribute("href")!); }, { capture: true, passive: true });
  addEventListener("click", (e) => {
    const a = linkOf(e), hash = a?.getAttribute("href");
    if (!hash || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || covering) return;
    const now = armed;
    if (now?.hash === hash && now.on.laid >= now.plan.pages.length && now.plan.stamp === stampOf(deps, { piece: now.plan.piece, setlist: (targetOf(hash) as { setlist?: string }).setlist })) {
      e.preventDefault();
      show(now);
      // (the piece's screen is made once the page is on the glass: making it is most of a frame and more)
      afterFrame(() => { location.hash = hash; });
      return;
    }
    // Not ready as the finger lifted: the piece opens, and the page comes over it if it is there first.
    void arm(hash).then((late) => { if (late && armed === late && !covering && location.hash === hash && !standsOn(late)) show(late); else if (late && armed === late && !covering) disarm(); });
  });
  for (const k of ["scroll", "input", "resize"]) addEventListener(k, () => soon(), { capture: true, passive: true });
  addEventListener("hashchange", () => {
    const t = targetOf(location.hash);
    if (t) { round++; calm?.(); try { localStorage.setItem(LATELY, JSON.stringify([location.hash, ...lately().filter((h) => h !== location.hash)].slice(0, LATELY_MOST))); } catch { /* not kept */ } } else { if (covering && !location.hash.startsWith("#/piece/") && !location.hash.startsWith("#/play/")) end(); soon(); }
  });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") { round++; calm?.(); plans.clear(); if (!covering) disarm(); } else soon(AFTER_PRESS); });
  soon(AFTER_PRESS);
}
/** Somebody signed out: nothing of their pieces stays. */
export function forgetFirstLooks(): void { round++; plans.clear(); disarm(); try { localStorage.removeItem(LATELY); } catch { /* nothing kept */ } }
