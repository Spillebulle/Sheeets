// The app's own sounds downloaded ahead, by pack or all of them, from
// Settings (the owner, 2026-12-23: "an option to download packs or the entire
// instrument library in the settings preemptively (when new instruments get
// added, an option to update if already downloaded all)").  A pack is a family
// of the Instruments tab (`catalogue.FAMILIES`).  Only downloaded and kept
// (`soundfiles.ts`, IndexedDB); decoding stays on demand (`samples.ts`).  One
// part at a time, each after the owner has left the screen alone for a
// moment, so a press is never kept waiting; the choice is remembered, and a
// download stopped by closing the app goes on at the next start.
import { catalogue, FAMILIES } from "./catalogue";
import { listed, partsOf, type Recordings } from "./samples";
import { forget, forgetOthers, keptShas, soundBytes } from "./soundfiles";

export type PackPart = { key: string; sha: string; bytes: number };
export type Pack = { id: string; name: string; keys: string[]; parts: PackPart[]; bytes: number };
/** What the owner chose: packs by id, or all of them; kept up to date by themselves (`auto`). */
export type Chosen = { packs: string[]; all: boolean; auto: boolean; running: boolean };

const KEY = "sheeets.soundpacks";

/** Every family of the Instruments tab as a pack: its sounds and their parts. */
export function packsOf(all: Recordings): Pack[] {
  const by = new Map<string, Set<string>>();
  for (const i of catalogue(all)) {
    const key = all.sounds[i.key] ? i.key : all.like[i.key]?.[0];
    if (!key || !all.sounds[key]) continue;
    if (!by.has(i.family)) by.set(i.family, new Set());
    by.get(i.family)!.add(key);
  }
  const rank = (f: string) => { const k = FAMILIES.indexOf(f); return k < 0 ? FAMILIES.length : k; };
  return [...by].sort((a, b) => rank(a[0]) - rank(b[0])).map(([name, keys]) => {
    const parts = [...keys].flatMap((key) => partsOf(all.sounds[key]).map(([sha, bytes]) => ({ key, sha, bytes })));
    return { id: name, name, keys: [...keys], parts, bytes: parts.reduce((a, p) => a + p.bytes, 0) };
  });
}

/** How much of a pack is on this device. */
export function stateOf(pack: Pack, kept: Set<string>): { have: number; state: "none" | "partly" | "all" } {
  const have = pack.parts.reduce((a, p) => a + (kept.has(p.sha) ? p.bytes : 0), 0);
  return { have, state: have === 0 ? "none" : have >= pack.bytes ? "all" : "partly" };
}

/** Of the packs chosen, the parts not on this device: new sounds, or sounds
 *  made again since (a part made again has another sha256). */
export function wantedOf(packs: Pack[], chosen: Chosen, kept: Set<string>): PackPart[] {
  return packs.filter((p) => chosen.all || chosen.packs.includes(p.id)).flatMap((p) => p.parts).filter((p) => !kept.has(p.sha));
}

/** The update to offer: how many sounds are new or changed in the packs chosen, and their bytes. */
export function updateOf(packs: Pack[], chosen: Chosen, kept: Set<string>): { sounds: number; bytes: number } {
  const left = wantedOf(packs, chosen, kept);
  return { sounds: new Set(left.map((p) => p.key)).size, bytes: left.reduce((a, p) => a + p.bytes, 0) };
}

export function loadChosen(): Chosen {
  try {
    const c = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    return { packs: Array.isArray(c.packs) ? c.packs.filter((p: unknown) => typeof p === "string") : [], all: !!c.all, auto: c.auto !== false, running: !!c.running };
  } catch { return { packs: [], all: false, auto: true, running: false }; }
}
function saveChosen(c: Chosen) { try { localStorage.setItem(KEY, JSON.stringify(c)); } catch { /* this visit only */ } }

// --------------------------------------------------------------- the state

let lastTouch = 0;
if (typeof addEventListener === "function") for (const kind of ["pointerdown", "keydown"]) addEventListener(kind, () => { lastTouch = Date.now(); }, { capture: true, passive: true });
/** How long the screen is left alone before the next part is fetched. */
const QUIET = 1500;

export const packs = $state({
  list: [] as Pack[],
  kept: new Set<string>() as Set<string>,
  chosen: loadChosen(),
  busy: false,
  paused: false,
  got: 0,
  total: 0,
  trouble: "",
  storage: null as { usage: number; quota: number } | null,
  persisted: false,
});

let all: Recordings | null = null, stopping = false;

/** The packs and what of them is here, read again. */
export async function look(): Promise<void> {
  all = await listed();
  packs.list = packsOf(all);
  packs.kept = await keptShas();
  packs.storage = (await navigator.storage?.estimate?.().catch(() => null)) as { usage: number; quota: number } | null ?? null;
  packs.persisted = (await navigator.storage?.persisted?.().catch(() => false)) ?? false;
}

function choose(c: Partial<Chosen>) { packs.chosen = { ...packs.chosen, ...c }; saveChosen(packs.chosen); }

/** Download a pack (or every pack: "all") and keep it up to date. */
export async function download(id: string): Promise<void> {
  if (id === "all") choose({ all: true }); else if (!packs.chosen.packs.includes(id)) choose({ packs: [...packs.chosen.packs, id] });
  packs.paused = false;
  await run();
}

/** Stop after the part on its way; what is chosen stays, and goes on with `resume`. */
export function pause(): void { packs.paused = true; stopping = true; choose({ running: false }); }
export async function resume(): Promise<void> { packs.paused = false; await run(); }

/** Stop, and choose none of what is not here yet: what came is kept. */
export async function cancel(): Promise<void> {
  stopping = true;
  const here = packs.list.filter((p) => stateOf(p, packs.kept).state === "all").map((p) => p.id);
  choose({ all: false, packs: packs.chosen.packs.filter((id) => here.includes(id)), running: false });
  packs.paused = false;
}

/** Take a pack (or "all") off this device, to free room. */
export async function remove(id: string): Promise<void> {
  if (packs.busy) { stopping = true; while (packs.busy) await new Promise((r) => setTimeout(r, 50)); }
  const gone = id === "all" ? packs.list : packs.list.filter((p) => p.id === id);
  await forget(gone.flatMap((p) => p.parts.map((x) => x.sha)));
  if (id === "all") choose({ all: false, packs: [] });
  else choose({ all: false, packs: packs.chosen.packs.filter((p) => p !== id), ...(packs.chosen.all ? { packs: packs.list.map((p) => p.id).filter((p) => p !== id) } : {}) });
  await look();
}

export function setAuto(on: boolean): void { choose({ auto: on }); if (on) void run(); }

async function run(): Promise<void> {
  if (packs.busy) return;
  await look();
  const left = wantedOf(packs.list, packs.chosen, packs.kept);
  if (!left.length) { choose({ running: false }); return; }
  packs.busy = true; stopping = false; packs.trouble = "";
  packs.total = left.reduce((a, p) => a + p.bytes, 0);
  packs.got = 0;
  choose({ running: true });
  // asked for once, so that the browser does not throw them away for room
  if (!packs.persisted) packs.persisted = (await navigator.storage?.persist?.().catch(() => false)) ?? false;
  let failed = 0;
  try {
    for (const p of left) {
      while (!stopping && (document.visibilityState === "hidden" || Date.now() - lastTouch < QUIET)) await new Promise((r) => setTimeout(r, 300));
      if (stopping) break;
      if (await soundBytes(p.key, p.sha, p.bytes)) packs.kept.add(p.sha); else failed++;
      packs.got += p.bytes;
    }
  } finally {
    packs.busy = false;
    packs.kept = new Set(packs.kept);
    if (!stopping) choose({ running: false });
    if (failed) packs.trouble = `${failed === 1 ? "One part" : `${failed} parts`} could not be downloaded. Tried again at the next start.`;
    packs.storage = (await navigator.storage?.estimate?.().catch(() => null)) as { usage: number; quota: number } | null ?? null;
  }
}

/** At the app's start: parts no sound uses any more let go, and a download
 *  that was going on, or packs with new or changed sounds kept up to date by
 *  themselves, carried on. */
export async function startPacks(): Promise<void> {
  all = await listed();
  const shas = new Set(Object.values(all.sounds).flatMap((is) => partsOf(is).map(([sha]) => sha)));
  await forgetOthers(shas).catch(() => 0);
  const c = packs.chosen;
  if (!c.all && !c.packs.length) return;
  await look();
  if (c.running || (c.auto && updateOf(packs.list, c, packs.kept).bytes > 0)) await run();
}
