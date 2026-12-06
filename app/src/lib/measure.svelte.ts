// Measuring on the device itself: how long a page turn, a change of mode, a
// note written, an undo and a pinch take on the owner's tablet, with each of a
// few things switched off in turn to see what it costs.  The release is held
// to these figures (the plan's "Global Constraints"), not to a PC's.
//
// A mounted screen offers what it can be asked to do (`offer`); each method
// resolves once the change is on the screen.  The run makes a scratch piece,
// asks the screens on offer, and times each call from the press to the second
// animation frame after it resolves (`after`).
import type { Api } from "./api";
import { forgetPages } from "./pages";
import { stavesPdf } from "./stavespdf";
import { __version__ } from "./version";

// As `client.svelte.ts` `go`, without the client: the run is tested without one.
const go = (path: string) => { location.hash = `#/${path}`; };

export type Action = "open-cold" | "open-warm" | "turn" | "mode" | "check" | "check-turn" | "write" | "undo" | "pinch" | "noop";
export type SwitchId = "asis" | "no-neighbours" | "laid-out" | "no-markings" | "no-animation" | "no-kept" | "server-draws";

export const SWITCHES: { id: SwitchId; label: string }[] = [
  { id: "asis", label: "As it is" },
  { id: "no-neighbours", label: "Only the page shown kept ready" },
  // Play turns flat pictures (the owner's tablet, 0.6.3-beta.3: a turn 27 ms
  // as pictures, 49 laid out); this switch shows them laid out, to compare.
  { id: "laid-out", label: "Pages laid out, not pictures" },
  { id: "no-markings", label: "No markings" },
  { id: "no-animation", label: "No turn animation" },
  { id: "no-kept", label: "Nothing kept from last time" },
  { id: "server-draws", label: "Drawn by the server" },
];

/** The switches something in this build reads.  A task that gives one a
 *  reader adds it here; the others are listed as not in this build. */
const IN_BUILD: SwitchId[] = [
  "asis", "no-animation", "no-markings",
  "no-kept", "server-draws",            // read by `piece/drawing.svelte.ts` (Task 7)
  "no-neighbours", "laid-out",          // read by `components/piece/PageStack.svelte` (Tasks 8, 12)
];

/** What components read: true while a run has that thing switched off. */
export const off: Record<SwitchId, boolean> = $state({
  "asis": false, "no-neighbours": false, "laid-out": false, "no-markings": false,
  "no-animation": false, "no-kept": false, "server-draws": false,
});

export interface Probe {
  open?(): Promise<void>;
  turn?(by: 1 | -1): Promise<void>;
  mode?(to: "play" | "edit" | "check"): Promise<void>;
  write?(): Promise<void>;
  undo?(): Promise<void>;
  pinch?(scale: number): Promise<void>;
  noop(): Promise<void>;
}

// In the order they were offered: for each method the last one offering it wins.
const offers: Probe[] = [];

/** A mounted screen offers its methods; call what this returns when it goes. */
export function offer(p: Probe): () => void {
  const mine = { ...p };
  offers.push(mine);
  return () => { const i = offers.indexOf(mine); if (i >= 0) offers.splice(i, 1); };
}

const METHODS = ["open", "turn", "mode", "write", "undo", "pinch", "noop"] as const;

/** The methods on offer now, merged; null when no screen offers any. */
export function probe(): Probe | null {
  if (!offers.length) return null;
  const merged: Partial<Probe> = {};
  for (const name of METHODS) {
    for (let i = offers.length - 1; i >= 0; i--) {
      const found = offers[i][name];
      if (found) { (merged as Record<string, unknown>)[name] = found; break; }
    }
  }
  return merged as Probe;
}

const frame = () => new Promise<number>((done) => requestAnimationFrame(() => done(performance.now())));

/** performance.now() at the second animation frame from now: by then what
 *  the last change drew has been on the screen for a frame. */
export async function after(): Promise<number> {
  await frame();
  return frame();
}

/** Resolves at the first frame `ready()` holds; refuses after `ms`. */
export function until(ready: () => boolean, what: string, ms = 20000): Promise<void> {
  return new Promise((done, fail) => {
    const give = setTimeout(() => { stop = true; fail(new Error(`${what} did not happen within ${ms / 1000} s.`)); }, ms);
    let stop = false;
    const look = () => {
      if (stop) return;
      if (ready()) { clearTimeout(give); done(); return; }
      requestAnimationFrame(look);
    };
    look();
  });
}

const ACTIONS: Action[] = ["open-cold", "open-warm", "turn", "mode", "check", "check-turn", "write", "undo", "pinch", "noop"];

function median(sorted: number[]): number {
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}
/** Nearest rank: the smallest sample at or above 95 in every hundred. */
const p95 = (sorted: number[]) => sorted[Math.max(0, Math.ceil(sorted.length * 0.95) - 1)];

/** The results as text to send: the facts of the device, then one line for
 *  each action under each switch. */
export function summary(facts: Record<string, string>, samples: { switch: SwitchId; action: Action; ms: number[] }[]): string {
  const head = Object.entries(facts).map(([k, v]) => `${k}: ${v}`);
  const rank = (s: { switch: SwitchId; action: Action }) =>
    ACTIONS.indexOf(s.action) * SWITCHES.length + SWITCHES.findIndex((one) => one.id === s.switch);
  const lines = samples.filter((s) => s.ms.length).sort((a, b) => rank(a) - rank(b)).map((s) => {
    const sorted = [...s.ms].sort((a, b) => a - b);
    const label = SWITCHES.find((one) => one.id === s.switch)?.label ?? s.switch;
    return `${s.action.padEnd(9)} ${label.padEnd(34)} median ${Math.round(median(sorted))} ms  p95 ${Math.round(p95(sorted))} ms  n ${sorted.length}`;
  });
  return [...head, "", ...lines].join("\n");
}

/** What can be said of the device, and nothing of what is on it. */
function factsOf(): Record<string, string> {
  const nav = navigator as Navigator & { deviceMemory?: number };
  let renderer = "unknown";
  try {
    const gl = document.createElement("canvas").getContext("webgl");
    const info = gl?.getExtension("WEBGL_debug_renderer_info");
    if (gl) renderer = String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
  } catch { /* no WebGL */ }
  return {
    "app version": __version__,
    "browser": navigator.userAgent,
    "screen": `${screen.width} x ${screen.height}, ${devicePixelRatio} pixels to a point`,
    "memory": nav.deviceMemory ? `${nav.deviceMemory} GB` : "not said",
    "processors": String(navigator.hardwareConcurrency || "not said"),
    "graphics": renderer,
  };
}

const NO_PROBE = "No screen offers a probe: open a piece first.";
/** The server marks page pictures as never changing, and nothing a page can
 *  do empties the browser's own store of them. */
export const COLD_CAVEAT = "open-cold: what the app held is cleared first, but the browser can still have the pictures of the pages, so a first open on a new device can be slower.";
/** The run gives its own piece an original (drawn staves) so that Check can
 *  be timed; where that cannot be done, it says so with the results rather
 *  than leaving Check out unsaid. */
export const CHECK_CAVEAT = "check: not timed. The run's own piece could not be given an original, so Check could not be entered.";
const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));
class Stopped extends Error {}

/** The whole run.  `say` hears what it is doing; `stopped` is asked between
 *  steps.  Resolves to the results, or to why there are none. */
export async function run(api: Api, say: (line: string) => void, stopped: () => boolean): Promise<string> {
  if (!probe()) return NO_PROBE;
  const samples: { switch: SwitchId; action: Action; ms: number[] }[] = [];
  const facts = factsOf();
  let piece: string | null = null, source: string | null = null;
  let checkable = false;
  let trouble = "";

  const need = <K extends keyof Probe>(name: K): NonNullable<Probe[K]> => {
    const found = probe()?.[name];
    if (!found) throw new Error(`No screen offers "${name}" here.`);
    return found as NonNullable<Probe[K]>;
  };
  const check = () => { if (stopped()) throw new Stopped(); };
  const time = async (into: number[], call: () => Promise<void>) => {
    check();
    const began = performance.now();
    await call();
    into.push((await after()) - began);
  };
  const leave = async () => {
    go("settings");
    await until(() => !probe()?.open, "Leaving the piece");
    await wait(300);
  };

  try {
    say("Making a piece to measure with.");
    const made = await api.post<{ piece: string; version: string }>("/api/pieces/new",
      { title: "Measuring run", instruments: [{ name: "Marimba", clefs: ["treble"] }], bars: 160 });
    piece = made.piece;
    const ops: Record<string, unknown>[] = [];
    for (let m = 0; m < 160; m++) for (const [k, step] of [[0, "C"], [2, "E"]] as const)
      ops.push({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: String(k), type: "half", dots: 0, step, octave: 5 });
    ops.push({ op: "dynamic", part: "P1", measure: 1, note: 0, value: "ff" });
    const edited = await api.post<{ version?: string }>(`/api/versions/${made.version}/edits`, { ops });
    // An original for it, so that Check can be entered and timed: drawn
    // staves kept unread, and the reading given as a version, the way the
    // walks' `scannedPiece` makes one (review I2).
    try {
      say("Giving it an original, so that Check can be timed.");
      const musicxml = await api.text(`/api/versions/${edited?.version ?? made.version}/files/score.musicxml`);
      const up = new FormData();
      up.append("files", new Blob([stavesPdf(4) as BlobPart], { type: "application/pdf" }), "staves.pdf");
      up.append("title", "Measuring run");
      up.append("read", "0");
      const scanned = (await api.post<{ piece: { id: string } }>("/api/pieces", up)).piece.id;
      source = piece; piece = scanned;
      const file = new FormData();
      file.append("file", new Blob([musicxml], { type: "application/vnd.recordare.musicxml+xml" }), "reading.musicxml");
      await api.post(`/api/pieces/${scanned}/versions/import`, file);
      const row = await api.get<{ scan_pages?: number; current_version_id?: string | null }>(`/api/pieces/${scanned}`);
      checkable = (row.scan_pages ?? 0) > 0 && !!row.current_version_id;
      if (!checkable) { await api.del(`/api/pieces/${scanned}`).catch(() => {}); piece = source; source = null; }
    } catch {
      if (source) { await api.del(`/api/pieces/${piece}`).catch(() => {}); piece = source; source = null; }
      checkable = false;
    }
    if (source) { await api.del(`/api/pieces/${source}`).catch(() => {}); source = null; }
    go(`piece/${piece}/play`);
    await until(() => !!probe()?.open, "Opening the piece");
    const opener = need("open");

    for (const one of SWITCHES) {
      if (!IN_BUILD.includes(one.id)) continue;
      check();
      for (const id of Object.keys(off) as SwitchId[]) off[id] = id === one.id && id !== "asis";
      const take = (action: Action) => { const ms: number[] = []; samples.push({ switch: one.id, action, ms }); return ms; };
      const cold = take("open-cold"), warm = take("open-warm"), turns = take("turn"), modes = take("mode");
      const checks = take("check"), checkTurns = take("check-turn");
      const writes = take("write"), undos = take("undo"), pinches = take("pinch"), noops = take("noop");

      say(`${one.label}: opening the piece.`);
      for (let k = 0; k < 3; k++) { await leave(); forgetPages(); await time(cold, opener); }
      for (let k = 0; k < 3; k++) { await leave(); await time(warm, opener); }

      say(`${one.label}: turning pages.`);
      await need("turn")(1); await need("turn")(-1);
      for (let k = 0; k < 12; k++) {
        const began = performance.now();
        await time(turns, () => need("turn")(k % 2 ? -1 : 1));
        await wait(Math.max(0, 450 - (performance.now() - began)));
      }

      say(`${one.label}: changing between Play and Edit.`);
      for (let k = 0; k < 3; k++) {
        await time(modes, () => need("mode")("edit"));
        await time(modes, () => need("mode")("play"));
      }

      if (checkable) {
        // Entering Check from Play, and its turns (the stand's pages with what
        // is said coloured on them); back to Play untimed.
        say(`${one.label}: entering Check and turning its pages.`);
        for (let k = 0; k < 3; k++) {
          await time(checks, () => need("mode")("check"));
          if (k === 0) {
            await need("turn")(1); await need("turn")(-1);
            for (let j = 0; j < 12; j++) {
              const began = performance.now();
              await time(checkTurns, () => need("turn")(j % 2 ? -1 : 1));
              await wait(Math.max(0, 450 - (performance.now() - began)));
            }
          }
          await need("mode")("play");
        }
      }

      say(`${one.label}: writing notes and undoing them.`);
      check();
      await need("mode")("edit");
      for (let k = 0; k < 6; k++) await time(writes, () => need("write")());
      for (let k = 0; k < 6; k++) await time(undos, () => need("undo")());
      await need("mode")("play");

      say(`${one.label}: pinching and pressing.`);
      for (let k = 1; k <= 12; k++) await time(pinches, () => need("pinch")(1 + k / 10));
      await need("pinch")(1);
      for (let k = 0; k < 6; k++) await time(noops, () => need("noop")());
    }
  } catch (e) {
    trouble = e instanceof Stopped ? "Cancelled before the end." : `Stopped: ${(e as Error).message}`;
  } finally {
    for (const id of Object.keys(off) as SwitchId[]) off[id] = false;
    say("Putting things back.");
    if (piece) await api.del(`/api/pieces/${piece}`).catch(() => {});
    if (source) await api.del(`/api/pieces/${source}`).catch(() => {});
    go("settings");
  }

  const missing = SWITCHES.filter((one) => !IN_BUILD.includes(one.id)).map((one) => `${one.label}: not in this build`);
  return [summary(facts, samples), "", COLD_CAVEAT, ...(checkable ? [] : [CHECK_CAVEAT]), "", ...missing, ...(trouble ? ["", trouble] : [])].join("\n");
}
