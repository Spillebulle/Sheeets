// Measuring on the device itself: how long a page turn, a change of mode, a
// note written, an undo and a pinch take on the owner's tablet, with each of a
// few things switched off in turn to see what it costs.  The release is held
// to these figures (the plan's "Global Constraints"), not to a PC's.
//
// A mounted screen offers what it can be asked to do (`offer`); each method
// resolves once the change is on the screen.  The run makes a piece
// (`measurepiece.ts`: the stress part, then the stress score; the 0.6.2
// baseline's small one on asking), asks the screens on offer, and times each call from the
// press to the second animation frame after it resolves (`after`).  While it
// measures it also watches where the time inside each call went (`trace.ts`).
//
// A run can be partial (`Options`: which actions, switches, rounds, piece),
// started by the button or by an address (`#/settings/measure?actions=mode&
// rounds=1&start=1`, `parseOptions`), and every run is posted to the server
// as it goes (`/api/measurements`, `server/measuring.py`).
import type { Api } from "./api";
import { makePiece, NAME, PIECES, TITLE, type Made, type PieceKind } from "./measurepiece";
import { forgetPages } from "./pages";
import { breakdown, countNow, line, mean, Tracer, type Breakdown, type Counts, type Window } from "./trace";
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

export const ACTIONS: Action[] = ["open-cold", "open-warm", "turn", "mode", "check", "check-turn", "write", "undo", "pinch", "noop"];

/** Rounds measured, after the warm-up round. */
export const ROUNDS = 3;
/** One switch's turn in a round: the probes, each this many times, so that
 *  over the rounds every switch gets the samples one long turn each gave
 *  before (open 3, turn 12, mode 6, check 3 and its turns 12, write 6,
 *  undo 6, pinch 12, noop 6). */
export const PER_ROUND = { cold: 1, warm: 1, turns: 4, modes: 1, checks: 1, checkTurns: 4, writes: 2, undos: 2, pinches: 4, noops: 2 } as const;

// ------------------------------------------------------------------ options

/** What a run measures. */
export type Options = {
  /** measured one after the other, the actions and switches on each */
  pieces: PieceKind[];
  actions: Action[];
  switches: SwitchId[];
  rounds: number;
  /** a first round, thrown away, before the rounds measured */
  warm: boolean;
  /** where the time went, per probe (`trace.ts`) */
  trace: boolean;
  /** keep the piece afterwards, and use one kept before */
  keep: boolean;
  /** said with the results on the server, to find this run by (`?tag=`) */
  tag: string;
};

export const WHOLE_RUN: Options = {
  pieces: ["part", "score"], actions: [...ACTIONS], switches: [...IN_BUILD].sort((a, b) => SWITCHES.findIndex((s) => s.id === a) - SWITCHES.findIndex((s) => s.id === b)),
  rounds: ROUNDS, warm: true, trace: true, keep: false, tag: "",
};
/** The 0.6.2 baseline's run: its small piece, everything else as the whole run. */
export const SMALL_RUN: Options = { ...WHOLE_RUN, pieces: ["small"] };
/** The pieces of a run that asks for none: both where it is the whole run
 *  ("When we do full test passes we can do both pieces", the owner,
 *  2026-12-07), the part alone where it asks for fewer actions, switches or
 *  rounds. */
function piecesFor(o: Options): PieceKind[] {
  const whole = o.actions.length === ACTIONS.length && o.switches.join() === WHOLE_RUN.switches.join() && o.rounds === ROUNDS;
  return whole ? [...WHOLE_RUN.pieces] : ["part"];
}

const ALIASES: Record<string, Action[]> = { open: ["open-cold", "open-warm"], all: [...ACTIONS] };

/** Options from an address's query (`actions=mode,turn&switches=asis&rounds=1
 *  &piece=score&warm=0&trace=0&keep=1&tag=x`), from the whole run's; what is
 *  not understood is listed, not guessed at.  `piece` is part, score, small,
 *  several with commas, or both (part and score); left out it is both for
 *  the whole run and the part for a partial one (`piecesFor`).  `start` says
 *  to begin at once. */
export function parseOptions(query: string): { options: Options; start: boolean; problems: string[] } {
  const q = new URLSearchParams(query.replace(/^[?#]/, ""));
  const options: Options = { ...WHOLE_RUN, actions: [...WHOLE_RUN.actions], switches: [...WHOLE_RUN.switches] };
  const problems: string[] = [];
  const list = <T extends string>(name: string, known: readonly string[], alias: Record<string, T[]> = {}): T[] | null => {
    const raw = q.get(name);
    if (raw === null || raw === "") return null;
    const out: T[] = [];
    for (const one of raw.split(",").map((s) => s.trim()).filter(Boolean)) {
      if (alias[one]) out.push(...alias[one]);
      else if (known.includes(one)) out.push(one as T);
      else problems.push(`${name}: "${one}" is not one of ${[...known, ...Object.keys(alias)].join(", ")}.`);
    }
    return [...new Set(out)];
  };
  const actions = list<Action>("actions", ACTIONS, ALIASES);
  if (actions?.length) options.actions = ACTIONS.filter((a) => actions.includes(a));
  const switches = list<SwitchId>("switches", SWITCHES.map((s) => s.id), { all: [...WHOLE_RUN.switches] });
  if (switches?.length) options.switches = SWITCHES.map((s) => s.id).filter((s) => switches.includes(s));
  const rounds = q.get("rounds");
  if (rounds) { const n = Number(rounds); if (Number.isInteger(n) && n >= 1 && n <= 20) options.rounds = n; else problems.push(`rounds: "${rounds}" is not a whole number from 1 to 20.`); }
  const pieces = list<PieceKind>("piece", PIECES, { both: [...WHOLE_RUN.pieces] });
  options.pieces = pieces?.length ? pieces : piecesFor(options);
  const yes = (name: string, was: boolean) => { const v = q.get(name); return v === null ? was : !(v === "0" || v === "no" || v === "false"); };
  options.warm = yes("warm", options.warm);
  options.trace = yes("trace", options.trace);
  options.keep = yes("keep", options.keep);
  options.tag = (q.get("tag") ?? "").slice(0, 80);
  return { options, start: yes("start", false), problems };
}

/** The options as a query, back again: `parseOptions(queryOf(o))` is `o`. */
export function queryOf(o: Options, start = false): string {
  const q = new URLSearchParams();
  if (o.pieces.join() !== piecesFor(o).join()) q.set("piece", o.pieces.join(","));
  if (o.actions.length !== ACTIONS.length) q.set("actions", o.actions.join(","));
  if (o.switches.join() !== WHOLE_RUN.switches.join()) q.set("switches", o.switches.join(","));
  if (o.rounds !== ROUNDS) q.set("rounds", String(o.rounds));
  if (!o.warm) q.set("warm", "0");
  if (!o.trace) q.set("trace", "0");
  if (o.keep) q.set("keep", "1");
  if (o.tag) q.set("tag", o.tag);
  if (start) q.set("start", "1");
  return q.toString();
}

/** The options in a line, for the results. */
export function describe(o: Options): string {
  const all = o.actions.length === ACTIONS.length, every = o.switches.join() === WHOLE_RUN.switches.join();
  return `${o.pieces.length === 1 ? "piece" : "pieces"} ${o.pieces.join(", ")}; actions ${all ? "all" : o.actions.join(", ")}; switches ${every ? "all" : o.switches.join(", ")}; `
    + `${o.rounds} ${o.rounds === 1 ? "round" : "rounds"}${o.warm ? " after a warm-up round" : ", no warm-up"}`
    + `${o.trace ? "" : "; no breakdown"}${o.keep ? "; piece kept" : ""}${o.tag ? `; tag ${o.tag}` : ""}`;
}

/** The order the switches are tried in: every switch once a round, a first
 *  round (`warm`) whose samples are thrown away, then `rounds` rounds, each
 *  in the order turned on so that no switch keeps a place in it.  One switch
 *  after another put the device's warm-up on the first: on the owner's
 *  tablet (0.6.3-beta.5) "As it is" was the slowest row for open, write and
 *  the tails, even against switches that cannot change them (write 580 ms
 *  against 401 with only the turn animation off). */
export function schedule(ids: SwitchId[], rounds = ROUNDS, warm = true): { round: number; warm: boolean; switch: SwitchId }[] {
  const n = ids.length, by = Math.max(1, Math.round(n / Math.max(1, rounds)));
  const out: { round: number; warm: boolean; switch: SwitchId }[] = [];
  for (let r = warm ? 0 : 1; r <= rounds; r++) {
    const from = r === 0 ? 0 : ((r * by) % n);
    for (let k = 0; k < n; k++) out.push({ round: r, warm: r === 0, switch: ids[(from + k) % n] });
  }
  return out;
}
/** The pinch's scales in round `round` (0, the warm-up, as 1): the 0.6.2
 *  baseline's twelve steps, 1.1 to 2.2 by 0.1 in one long turn, dealt out
 *  PER_ROUND.pinches a round in order, each round led in (unmeasured) from
 *  the step before its first, so that every measured step is 0.1 from the
 *  last as in the baseline.  Task 21 gave every round 1.3 to 2.2, steps of
 *  0.3, and the pinch row no longer read against the baseline.  With fewer
 *  rounds than three the first rounds' steps are taken. */
export function pinchSteps(round: number): { from: number; measured: number[] } {
  const per = PER_ROUND.pinches, all = per * ROUNDS, first = ((Math.max(1, round) - 1) % ROUNDS) * per;
  const at = (j: number) => 1 + (j * 1.2) / all;
  return { from: at(first), measured: Array.from({ length: per }, (_, k) => at(first + k + 1)) };
}
/** In the results' header: which scales the pinch row was measured at. */
export const PINCH_SCALES = `1.1 to 2.2 by 0.1, as the 0.6.2 baseline, ${PER_ROUND.pinches} a round in order, each round led in from the step before`;

/** Said with the results, so that a run of this order is not read against one of the old. */
export const ORDER_NOTE = `order: every switch once a round, in a turned order, after a warm-up round thrown away.`;

function median(sorted: number[]): number {
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}
/** Nearest rank: the smallest sample at or above 95 in every hundred. */
const p95 = (sorted: number[]) => sorted[Math.max(0, Math.ceil(sorted.length * 0.95) - 1)];

/** The results as text to send: the facts of the device, then one line for
 *  each action under each switch; each line begins with `piece` where it is
 *  given, so that a row copied alone still says which piece it was. */
export function summary(facts: Record<string, string>, samples: { switch: SwitchId; action: Action; ms: number[] }[], piece = ""): string {
  const head = Object.entries(facts).map(([k, v]) => `${k}: ${v}`);
  const rank = (s: { switch: SwitchId; action: Action }) =>
    ACTIONS.indexOf(s.action) * SWITCHES.length + SWITCHES.findIndex((one) => one.id === s.switch);
  const lines = samples.filter((s) => s.ms.length).sort((a, b) => rank(a) - rank(b)).map((s) => {
    const sorted = [...s.ms].sort((a, b) => a - b);
    const label = SWITCHES.find((one) => one.id === s.switch)?.label ?? s.switch;
    return `${piece ? `${piece.padEnd(6)}` : ""}${s.action.padEnd(9)} ${label.padEnd(34)} median ${Math.round(median(sorted))} ms  p95 ${Math.round(p95(sorted))} ms  n ${sorted.length}`;
  });
  return [...head, "", ...lines].join("\n");
}

/** One timed probe, with where its time went. */
export type Sample = { piece: PieceKind; switch: SwitchId; action: Action; round: number; at: number; ms: number; breakdown?: Breakdown; window?: Window; counts?: Counts };

/** Where the time went, one line an action: under "As it is" where it ran,
 *  else under the first switch that did, as means over its samples. */
export function breakdowns(samples: Sample[], piece?: PieceKind): string[] {
  const out: string[] = [];
  for (const action of ACTIONS) {
    const mine = samples.filter((s) => s.action === action && s.breakdown && (!piece || s.piece === piece));
    if (!mine.length) continue;
    const under = mine.some((s) => s.switch === "asis") ? "asis" : mine[0].switch;
    const these = mine.filter((s) => s.switch === under);
    const b = mean(these.map((s) => s.breakdown!));
    const counts = [...these].reverse().find((s) => s.counts)?.counts ?? null;
    if (b) out.push((piece ? piece.padEnd(6) : "") + line(action, b, counts) + (under === "asis" ? "" : ` (${SWITCHES.find((s) => s.id === under)?.label})`));
  }
  return out;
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
/** The run gives its own piece an original so that Check can be timed;
 *  where that cannot be done, it says so with the results rather than
 *  leaving Check out unsaid. */
export const CHECK_CAVEAT = "check: not timed. The run's own piece could not be given an original, so Check could not be entered.";
export const BREAKDOWN_NOTE = "Where the time went: means over the samples; long frames are the browser's frames over 50 ms (Long Animation Frames), "
  + "script by function or caller (a minified name: app/tools/loaf-names.mjs turns file:position into the source), app: the app's own marks.";
const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));
/** How long the run rests after opening a piece, as a reader would. */
const READER_REST = 3500;
class Stopped extends Error {}

/** The run's results: the text the page shows and the detail kept on the server. */
export type Results = { text: string; detail: Record<string, unknown> | null; state: "done" | "stopped" | "failed" };

/** Where a run is kept on the server as it goes.  A server without the
 *  routes, or one that cannot be reached, keeps nothing and the run goes on. */
class Kept {
  id = "";
  why = "";
  constructor(private api: Api) {}
  async begin(options: Options, facts: Record<string, string>): Promise<void> {
    try { this.id = (await this.api.post<{ id: string }>("/api/measurements", { state: "running", tag: options.tag, options, facts, line: "Starting." })).id; }
    catch (e) { this.why = (e as Error).message; }
  }
  async line(text: string): Promise<void> {
    if (!this.id) return;
    try { await this.api.put(`/api/measurements/${this.id}`, { line: text }); } catch { /* the next one, or the end */ }
  }
  async end(r: Results): Promise<void> {
    if (!this.id) return;
    try { await this.api.put(`/api/measurements/${this.id}`, { state: r.state, line: "", text: r.text, detail: r.detail }); }
    catch (e) { this.why = (e as Error).message; this.id = ""; }
  }
}

const KEPT = "sheeets.measure.kept";
function keptPiece(kind: PieceKind): { piece: string; checkable: boolean; facts: Record<string, string> } | null {
  try { return JSON.parse(localStorage.getItem(KEPT) ?? "{}")[kind] ?? null; } catch { return null; }
}
function keepPiece(kind: PieceKind, made: Made | null): void {
  try {
    const all = JSON.parse(localStorage.getItem(KEPT) ?? "{}");
    if (made) all[kind] = { piece: made.piece, checkable: made.checkable, facts: made.facts }; else delete all[kind];
    localStorage.setItem(KEPT, JSON.stringify(all));
  } catch { /* not kept */ }
}

/** The whole run, or the part `options` asks for.  `say` hears what it is
 *  doing; `stopped` is asked between steps.  Resolves to the results, or to
 *  why there are none. */
export async function run(api: Api, say: (line: string) => void, stopped: () => boolean, options: Options = WHOLE_RUN): Promise<string> {
  return (await measure(api, say, stopped, options)).text;
}

export async function measure(api: Api, say: (line: string) => void, stopped: () => boolean, options: Options = WHOLE_RUN): Promise<Results> {
  if (!probe()) return { text: NO_PROBE, detail: null, state: "failed" };
  const began = Date.now();
  const kept = new Kept(api);
  const counted: { piece: PieceKind; switch: SwitchId; action: Action; ms: number[] }[] = [];
  const samples: Sample[] = [];
  const facts: Record<string, string> = { ...factsOf(), "run": describe(options), "pinch scales": PINCH_SCALES };
  const pieceFacts = new Map<PieceKind, Record<string, string>>();
  const wants = (a: Action) => options.actions.includes(a);
  let trouble = "", uncheckable = false;
  const tracer = options.trace ? new Tracer() : null;
  const tell = async (text: string) => { say(text); await kept.line(text); };
  await kept.begin(options, facts);

  const need = <K extends keyof Probe>(name: K): NonNullable<Probe[K]> => {
    const found = probe()?.[name];
    if (!found) throw new Error(`No screen offers "${name}" here.`);
    return found as NonNullable<Probe[K]>;
  };
  // Edit's screen mounts after the mode change has drawn, and offers `write`
  // and `undo` only then: a run of write and undo alone asked a frame too
  // early and stopped ("No screen offers write", beta.38 on the tablet).
  const offered = async (name: keyof Probe) => {
    const until = performance.now() + 10_000;
    while (!probe()?.[name] && performance.now() < until) await frame();
  };
  const check = () => { if (stopped()) throw new Stopped(); };
  let where = { piece: options.pieces[0], switch: "asis" as SwitchId, round: 0, warm: true };
  const time = async (action: Action, into: number[], call: () => Promise<void>) => {
    check();
    tracer?.begin();
    const from = performance.now();
    await call();
    const to = await after();
    into.push(to - from);
    if (where.warm) { if (tracer) await tracer.end(from, to); return; }
    const sample: Sample = { piece: where.piece, switch: where.switch, action, round: where.round, at: Math.round(from), ms: Math.round((to - from) * 10) / 10 };
    if (tracer) {
      const w = await tracer.end(from, to);
      sample.counts = countNow();
      sample.breakdown = breakdown(w, to - from);
      sample.window = w;
    }
    samples.push(sample);
  };
  const leave = async () => {
    go("settings");
    await until(() => !probe()?.open, "Leaving the piece");
    await wait(300);
  };

  /** One piece: made (or the one kept), opened, and every switch's rounds. */
  const measurePiece = async (kind: PieceKind) => {
    let made: Made | null = null, mine = false;
    const said: Record<string, string> = {};
    pieceFacts.set(kind, said);
    const piecesTell = options.pieces.length > 1 ? async (text: string) => tell(`${kind}: ${text}`) : tell;
    try {
      const old = options.keep ? keptPiece(kind) : null;
      if (old) {
        try {
          const row = await api.get<{ title: string; current_version_id?: string | null }>(`/api/pieces/${old.piece}`);
          if (row.title === TITLE[kind] && row.current_version_id) made = { ...old, others: [] };
        } catch { /* gone: made again */ }
      }
      if (made) await piecesTell("Using the piece kept from the last run.");
      else { made = await makePiece(api, kind, piecesTell); mine = true; }
      Object.assign(said, made.facts);
      const checkable = made.checkable;
      if (!checkable) uncheckable = true;
      go(`piece/${made.piece}/play`);
      await until(() => !!probe()?.open, "Opening the piece", 120000);
      const opener = need("open");
      const pages = /of (\d+)/.exec(document.querySelector<HTMLElement>(".viewer")?.dataset.where ?? "")?.[1];
      if (pages) said["pages drawn here"] = pages;

      // One list of samples for each switch and action, filled over the rounds;
      // the warm-up round's go into lists that are thrown away.
      const lists = new Map<string, number[]>();
      const take = (id: SwitchId, action: Action, warm: boolean) => {
        if (warm || !wants(action)) return [] as number[];
        const key = `${id}|${action}`;
        let ms = lists.get(key);
        if (!ms) { lists.set(key, ms = []); counted.push({ piece: kind, switch: id, action, ms }); }
        return ms;
      };
      const ids = options.switches.filter((s) => IN_BUILD.includes(s));
      // (listed in the switches' order whatever order they run in, so the results read as before)
      for (const id of ids) for (const action of ACTIONS) take(id, action, false);
      const n = PER_ROUND;
      const turnsWanted = wants("turn"), modesWanted = wants("mode"), checkWanted = checkable && (wants("check") || wants("check-turn"));
      const writeWanted = wants("write") || wants("undo"), pinchWanted = wants("pinch");

      for (const { round, warm: warming, switch: id } of schedule(ids, options.rounds, options.warm)) {
        check();
        where = { piece: kind, switch: id, round, warm: warming };
        const one = SWITCHES.find((s) => s.id === id)!;
        for (const k of Object.keys(off) as SwitchId[]) off[k] = k === id && k !== "asis";
        const at = warming ? "warming up" : `round ${round} of ${options.rounds}`;
        const cold = take(id, "open-cold", warming), warm = take(id, "open-warm", warming), turns = take(id, "turn", warming), modes = take(id, "mode", warming);
        const checks = take(id, "check", warming), checkTurns = take(id, "check-turn", warming);
        const writes = take(id, "write", warming), undos = take(id, "undo", warming), pinches = take(id, "pinch", warming), noops = take(id, "noop", warming);

        // Every turn begins with the piece opened again under its switch, so
        // that nothing the last switch drew or kept is still on the screen;
        // timed where the opens are asked for.
        await piecesTell(`${one.label} (${at}): opening the piece.`);
        if (wants("open-cold")) for (let k = 0; k < n.cold; k++) { await leave(); forgetPages(); await time("open-cold", cold, opener); }
        if (wants("open-warm")) for (let k = 0; k < n.warm; k++) { await leave(); await time("open-warm", warm, opener); }
        if (!wants("open-cold") && !wants("open-warm")) { await leave(); await opener(); await after(); }
        // A reader looks at the page before pressing anything, and what the
        // piece makes ahead once the screen is quiet (`whenQuiet`: 1.5 s, then
        // a second untouched) is made then, not inside the first presses
        // (the owner, 2026-12-08: wait as makes sense).
        await wait(READER_REST);

        if (turnsWanted) {
          await piecesTell(`${one.label} (${at}): turning pages.`);
          await need("turn")(1); await need("turn")(-1);
          for (let k = 0; k < n.turns; k++) {
            const began = performance.now();
            await time("turn", turns, () => need("turn")(k % 2 ? -1 : 1));
            await wait(Math.max(0, 450 - (performance.now() - began)));
          }
        }

        if (modesWanted) {
          await piecesTell(`${one.label} (${at}): changing between Play and Edit.`);
          for (let k = 0; k < n.modes; k++) {
            await time("mode", modes, () => need("mode")("edit"));
            await time("mode", modes, () => need("mode")("play"));
          }
        }

        if (checkWanted) {
          // Entering Check from Play, and its turns (the stand's pages with what
          // is said coloured on them); back to Play untimed.
          await piecesTell(`${one.label} (${at}): entering Check and turning its pages.`);
          for (let k = 0; k < n.checks; k++) {
            if (wants("check")) await time("check", checks, () => need("mode")("check"));
            else { await need("mode")("check"); await after(); }
            if (k === 0 && wants("check-turn")) {
              await need("turn")(1); await need("turn")(-1);
              for (let j = 0; j < n.checkTurns; j++) {
                const began = performance.now();
                await time("check-turn", checkTurns, () => need("turn")(j % 2 ? -1 : 1));
                await wait(Math.max(0, 450 - (performance.now() - began)));
              }
            }
            await need("mode")("play");
          }
        }

        if (writeWanted) {
          await piecesTell(`${one.label} (${at}): writing notes and undoing them.`);
          check();
          await need("mode")("edit");
          await offered("write");
          // (undo alone still writes first, untimed: there must be something to undo)
          for (let k = 0; k < n.writes; k++) {
            if (wants("write")) await time("write", writes, () => need("write")()); else await need("write")();
          }
          for (let k = 0; k < n.undos; k++) {
            if (wants("undo")) await time("undo", undos, () => need("undo")()); else await need("undo")();
          }
          await need("mode")("play");
        }

        if (pinchWanted) {
          await piecesTell(`${one.label} (${at}): pinching.`);
          const scales = pinchSteps(round);
          if (scales.from > 1) await need("pinch")(scales.from);
          for (const scale of scales.measured) await time("pinch", pinches, () => need("pinch")(scale));
          await need("pinch")(1);
        }
        if (wants("noop")) for (let k = 0; k < n.noops; k++) await time("noop", noops, () => need("noop")());
      }
    } finally {
      for (const id of Object.keys(off) as SwitchId[]) off[id] = false;
      if (made && options.keep) keepPiece(kind, made);
      else if (made && mine) { go("settings"); await api.del(`/api/pieces/${made.piece}`).catch(() => {}); }
    }
  };

  try {
    tracer?.start();
    for (const kind of options.pieces) { check(); await measurePiece(kind); }
  } catch (e) {
    trouble = e instanceof Stopped ? "Cancelled before the end." : `Stopped: ${(e as Error).message}`;
  } finally {
    tracer?.stop();
    say("Putting things back.");
    go("settings");
  }

  const missing = SWITCHES.filter((one) => !IN_BUILD.includes(one.id)).map((one) => `${one.label}: not in this build`);
  const seconds = Math.round((Date.now() - began) / 1000);
  facts["run took"] = `${seconds} s`;
  const several = options.pieces.length > 1;
  const sections: string[] = [];
  let anyBreakdown = false;
  for (const kind of options.pieces) {
    const said = pieceFacts.get(kind);
    if (!said) continue;
    const rows = counted.filter((c) => c.piece === kind);
    const where_ = breakdowns(samples, several ? kind : undefined);
    anyBreakdown ||= where_.length > 0;
    sections.push(
      "", `On ${NAME[kind]}:`,
      summary(said, rows.map(({ switch: s, action, ms }) => ({ switch: s, action, ms })), several ? kind : ""),
      ...(where_.length ? ["", "Where the time went (" + (tracer?.loaf ? "long frames" : "this browser reports no long frames") + "):", ...where_] : []),
    );
  }
  const text = [
    summary(facts, []).trimEnd(), ...sections, "",
    ...(wants("open-cold") ? [COLD_CAVEAT] : []), ...(options.warm ? [ORDER_NOTE] : []),
    ...(uncheckable && (wants("check") || wants("check-turn")) ? [CHECK_CAVEAT] : []),
    ...(anyBreakdown ? [BREAKDOWN_NOTE] : []),
    "", ...missing, ...(trouble ? ["", trouble] : []),
    ...(kept.why ? ["", `Not kept on the server: ${kept.why}`] : kept.id ? ["", `Kept on the server as ${kept.id}.`] : []),
  ].join("\n");
  const results: Results = {
    text, state: trouble ? (trouble.startsWith("Cancelled") ? "stopped" : "failed") : "done",
    detail: { version: 2, options, facts, pieces: Object.fromEntries(pieceFacts), began, seconds, samples, summary: counted.map((c) => {
      const sorted = [...c.ms].sort((a, b) => a - b);
      return { piece: c.piece, switch: c.switch, action: c.action, n: sorted.length, median: sorted.length ? median(sorted) : null, p95: sorted.length ? p95(sorted) : null, ms: c.ms };
    }) },
  };
  await kept.end(results);
  if (kept.why && !results.text.includes("Not kept")) results.text += `\n\nNot kept on the server: ${kept.why}`;
  return results;
}