// The editor's desk: where an edit is made and its page drawn again.
//
// Every press used to be a trip to the server, which worked out the page and
// sent it back.  The same Python now runs on this device (`desk/desk.worker.ts`),
// so a press is answered here.  The server stays the way round it: it answers
// until this device is ready, and wherever this device cannot.  Saving is the
// server's: it makes the edits once more on its own copy.
//
// The device has two workers, each with the edits made on its own copy
// (2026-12-05).  One answers a press with the bars it changed (`quick`, about
// 10 ms); the other draws the page, which takes ten times as long.  With one
// worker a press made while a page was being drawn waited for the drawing.
import { ApiError, type Api } from "./api";
import { way } from "./way";
import { indexPath } from "./pages";
import { whenQuiet } from "./quiet";

type Work = "preview" | "sound" | "copy";
type Body = Record<string, unknown> & { ops: unknown[] };
type Given = { music: string; title: string; spans: unknown[] };
type Answer = { id: number; answer?: unknown; failed?: string };
export type Bench = Pick<Worker, "postMessage" | "terminate"> & { onmessage: ((event: MessageEvent) => void) | null; onerror: ((event: ErrorEvent) => void) | null };
/** The worker that answers presses, and the one that draws. */
export type Lane = "edit" | "draw";

const LANES: Record<Work, Lane> = { preview: "draw", sound: "edit", copy: "edit" };
const CALLS: Record<Work, string> = { preview: "preview", sound: "sound", copy: "copied" };
const pyodide = "desk/pyodide-314.0.8/";

/** How long the player leaves everything alone before the editor is started,
 *  or given another piece, while nobody asks for it (`openSoon`). */
export const ENGINE_STILL = 10_000;
/** How long after Edit is pressed the editor is started: its screen and its
 *  tools are drawn first, which two workers starting beside them held back. */
export const EDIT_SHOWN = 600;

const TRIED = 3;
const typical = (times: number[]): number => [...times].sort((a, b) => a - b)[Math.floor(times.length / 2)] ?? 0;

/** How `view` (what the editor is drawn as) is asked for in an address. */
export function printAddress(view: Record<string, string>): string {
  const { profile = "page", ...rest } = view;
  const asked = new URLSearchParams(Object.entries(rest).filter(([, value]) => value)).toString();
  return asked ? `${profile}?${asked}` : profile;
}

class Worktop {
  private waiting = new Map<number, { done: (answer: unknown) => void; failed: (error: Error) => void }>();
  private next = 1;
  constructor(readonly bench: Bench, broke: () => void) {
    bench.onmessage = (event: MessageEvent<Answer>) => {
      const one = this.waiting.get(event.data.id);
      this.waiting.delete(event.data.id);
      if (event.data.failed !== undefined) one?.failed(new Error(event.data.failed));
      else one?.done(event.data.answer);
    };
    bench.onerror = () => broke();
  }
  ask<T>(call: string, ...args: unknown[]): Promise<T> {
    const id = this.next++;
    return new Promise<T>((done, failed) => {
      this.waiting.set(id, { done: done as (answer: unknown) => void, failed });
      this.bench.postMessage({ id, call, args });
    });
  }
  stop(): void {
    this.bench.terminate();
    for (const one of this.waiting.values()) one.failed(new Error("The editor on this device stopped."));
    this.waiting.clear();
  }
}

export class Desk {
  private lanes: Record<Lane, Worktop> | null = null;
  private starting: Promise<boolean> | null = null;
  private broken = false;
  private on = "";                         // the version that lies here
  private laid = new Set<string>();        // and the ways it can be drawn

  constructor(private api: Api, private make: (lane: Lane) => Bench | null = workbench) {}

  private ask<T>(lane: Lane, call: string, ...args: unknown[]): Promise<T> {
    return this.lanes![lane].ask<T>(call, ...args);
  }
  /** The same call to both workers, which keep the same edits. */
  private both<T>(call: string, ...args: unknown[]): Promise<[T, T]> {
    return Promise.all([this.ask<T>("edit", call, ...args), this.ask<T>("draw", call, ...args)]);
  }

  private giveUp(): void {
    this.broken = true;
    this.on = "";
    const lanes = this.lanes;
    this.lanes = null;
    if (lanes) { lanes.edit.stop(); lanes.draw.stop(); }
  }

  private start(): Promise<boolean> {
    return this.starting ??= (async () => {
      try {
        const edit = this.make("edit"), draw = edit && this.make("draw");
        if (!edit || !draw) { edit?.terminate(); this.broken = true; return false; }
        const broke = () => this.giveUp();
        this.lanes = { edit: new Worktop(edit, broke), draw: new Worktop(draw, broke) };
        // The rules are the server's that it will be saved on: an app may be
        // older or newer than its server.
        const code = await (await this.api.request("GET", "/desk/sheeets.zip", undefined, true)).arrayBuffer();
        if (new DataView(code).getUint16(0) !== 0x504b) throw new Error("The server has no editor to run here.");
        const runtime = new URL(pyodide, document.baseURI).href;
        await Promise.all([this.ask("edit", "start", runtime, code.slice(0), false), this.ask("draw", "start", runtime, code, true)]);
        this.isUp();
        return true;
      } catch (error) {
        console.warn("The editor runs on the server:", error);
        this.giveUp();
        return false;
      }
    })();
  }

  /** What names the way this device's editor draws (`boot.drawn_by`); null
   *  where the editor runs on the server, or its code is too old to say. */
  async drawnBy(): Promise<string | null> {
    if (this.broken || !(await this.start())) return null;
    return this.ask<string>("draw", "drawn_by").catch(() => null);
  }

  private isUp: () => void = () => {};
  private up = new Promise<void>((done) => { this.isUp = done; });
  /** As `drawnBy`, said once the editor has been started for something else:
   *  asking this way starts nothing. */
  async drawnByOnceUp(): Promise<string | null> {
    await this.up;
    return this.drawnBy();
  }

  // When the editor is started.  Its two workers are seconds of processor
  // each (Python started, the part read, its lines laid out), and they were
  // begun with every piece opened, in the seconds its pages and the first
  // turns wanted the processor (the owner's tablet with battery saver on,
  // 2026-12-21).  The pages come from the device's store or the server, so a
  // piece opened to play does not need it: it is started when Edit is wanted,
  // and otherwise once everything has been left alone for `ENGINE_STILL`, so
  // that it is mostly ready by the time Edit is.  Until it is, the server
  // answers, as it always did; with no server a page not kept starts it (`post`).
  private near = false;
  private resting: { version: string; view: Record<string, string>; stop: () => void } | null = null;

  /** Whether Edit is on the screen, or on its way there. */
  forEdit(on: boolean): void {
    if (this.near === on) return;
    this.near = on;
    clearTimeout(this.entering);
    this.entering = on ? setTimeout(() => { this.entering = undefined; this.wake(); }, EDIT_SHOWN) : undefined;
  }
  /** Edit's own frames come first (`EDIT_SHOWN`): until then a version waits. */
  private entering: ReturnType<typeof setTimeout> | undefined;
  private wake(): void {
    const rest = this.resting;
    this.resting = null;
    if (!rest) return;
    rest.stop();
    void this.open(rest.version, rest.view);
  }
  /** `open` when it is wanted, or in a long quiet moment.  One version waits
   *  at a time, the last one asked for; what is returned calls it off. */
  openSoon(version: string, view: Record<string, string>): () => void {
    this.resting?.stop();
    this.resting = null;
    if (this.near && this.entering === undefined) { void this.open(version, view); return () => {}; }
    const mine = { version, view, stop: whenQuiet(() => { if (this.resting === mine) this.wake(); }, ENGINE_STILL, ENGINE_STILL) };
    this.resting = mine;
    return () => { if (this.resting === mine) { mine.stop(); this.resting = null; } };
  }

  /** Lay a version out, drawn like this.  Takes a while the first time, and
   *  nothing waits for it. */
  // An open on its way, shared with another made meanwhile (the live drawing
  // and the edit session both open a version): one fetch of it, not two.
  private putting: { version: string; done: Promise<void> } | null = null;
  private wanted = "";                          // the version last asked to be put
  private laying = new Map<string, Promise<void>>();

  /** The last open of each version and print, for a drawing that could not
   *  reach the server to wait for. */
  private opens = new Map<string, Promise<void>>();

  open(version: string, view: Record<string, string>): Promise<void> {
    const done = this.opening(version, view);
    this.opens.set(`${version} ${JSON.stringify(view)}`, done);
    return done;
  }

  private async opening(version: string, view: Record<string, string>): Promise<void> {
    if (this.broken || !(await this.start())) return;
    try {
      if (this.on !== version) {
        if (this.putting?.version !== version) {
          // One score at a time in the workers: a piece opened while another
          // is being put waits for it, and is not put at all where a later
          // one was asked meanwhile (Task 9 fix round 1: a set list opened
          // every piece at once, and they raced).  The last one asked stays.
          const before = this.putting?.done.catch(() => {});
          this.wanted = version;
          const done = (async () => {
            await before;
            if (this.wanted !== version) return;
            // A version's file never changes: the device's copy of it is it, and nothing is asked.
            const path = `/api/versions/${version}/edit/desk`, kept = await way.kept(path).catch(() => null);
            const given = kept ? await kept.json() as Given : await this.api.get<Given>(path);
            this.on = "";
            await this.both("put", version, given.music, given.title, JSON.stringify(given.spans));
            this.on = version;
            this.laid.clear();
          })();
          const mine = { version, done };
          this.putting = mine;
          done.finally(() => { if (this.putting === mine) this.putting = null; }).catch(() => {});
        }
        await this.putting?.done;
        if (this.on !== version) return;
      }
      const how = JSON.stringify(view), key = `${version} ${how}`;
      if (!this.laid.has(how)) {
        let laying = this.laying.get(key);
        if (!laying) {
          laying = (async () => {
            const index = await this.indexOf(indexPath(version, printAddress(view).replaceAll("%2C", ",")));
            if (this.on !== version) return;
            await this.ask("draw", "laid", how, index);
            if (this.on === version) this.laid.add(how);
          })().finally(() => this.laying.delete(key));
          this.laying.set(key, laying);
        }
        await laying;
      }
    } catch (error) { console.warn("This version is edited on the server:", error); }
  }

  /** Where a version's pages begin: from the device's copy where it was laid
   *  out by the code this editor draws with, which an index says (`by`; one
   *  from an older server does not).  One kept from before a release that
   *  draws differently does not fit it. */
  // (the commas as they are: that is the address the copy keeps it under, `keep.ts`)
  private async indexOf(path: string): Promise<string> {
    const kept = await way.kept(path).catch(() => null);
    if (kept) {
      const text = await kept.text(), by = (JSON.parse(text) as { by?: string }).by;
      if (by && by === await this.ask<string>("draw", "drawn_by").catch(() => null)) return text;
    }
    return this.api.text(path);
  }

  /** A page of a saved version as the server draws it, not read here: for
   *  the pages kept before they are turned to.  The server's own page and not
   *  this device's: its editor would be busy with it when a note is written. */
  async ahead(version: string, view: Record<string, string>, page: number): Promise<string> {
    return (await this.api.request("POST", `/api/versions/${version}/edit/preview`, { ops: [], view, page })).text();
  }

  /** How long an answer takes here and from the server, of the last few. */
  private took = { here: [] as number[], there: [] as number[] };

  /** Which way is asked: both, until each has answered a few times, and then
   *  the quicker.  A tablet's processor may be slower than the server and the
   *  way to it together, and the server may be reading a piece. */
  private way(): "both" | "here" | "there" {
    const { here, there } = this.took;
    if (here.length < TRIED || there.length < TRIED) return "both";
    return typical(here) <= typical(there) ? "here" : "there";
  }

  private async timed<T>(where: "here" | "there", work: () => Promise<T>): Promise<T> {
    const began = performance.now();
    const answer = await work();
    this.took[where] = [...this.took[where], performance.now() - began].slice(-5);
    performance.measure?.(`desk ${where}`, { start: began });   // for app/tools/edit-speed.mjs
    return answer;
  }

  ready(version: string, view?: Record<string, string>): boolean {
    return !this.broken && !this.moving && this.on === version && (view === undefined || this.laid.has(JSON.stringify(view)));
  }

  /** What one more press changed, before its page is drawn: the bars it
   *  changed, what is selected, said and flagged (`desk.Desk.quick`).  Null
   *  where this device is not ready, or the page has to be drawn first. */
  async quick<T>(version: string, ops: unknown[]): Promise<T | null> {
    if (!this.ready(version)) return null;
    const began = performance.now();
    let got: (T & { refused?: string; op?: number }) | null;
    try {
      got = JSON.parse(await this.ask<string>("edit", "quick", JSON.stringify({ ops })));
    } catch { return null; }
    performance.measure?.("desk quick", { start: began });
    this.ask("edit", "ready_for", JSON.stringify({ ops })).catch(() => {});
    if (got && typeof got.refused === "string") throw new ApiError(got.refused, 409, { message: got.refused, op: got.op });
    return got;
  }

  /** What the server answers at `edit/<work>`, from here where it can be.
   *  `server` asks the server alone, as where this device is not ready (the
   *  measuring page's "Drawn by the server").  `after`: while both are
   *  asked, the server is asked only once that has come (a press's frame:
   *  the request is work on this thread, and the device's worker is asked
   *  at once). */
  async post<T>(version: string, work: Work, body: Body, opts: { server?: boolean; after?: Promise<unknown> } = {}): Promise<T> {
    const there = () => this.timed("there", () => this.api.post<T>(`/api/versions/${version}/edit/${work}`, body));
    const view = work === "preview" ? (body.view as Record<string, string>) ?? {} : undefined;
    if (opts.server || !this.ready(version, view)) {
      try { return await this.api.post<T>(`/api/versions/${version}/edit/${work}`, body); }
      catch (error) {
        // No server (offline): a page is drawn here once this device has
        // laid the version out, which an open on its way is doing, or one
        // waiting for a quiet moment begins now.
        const rest = this.resting;
        if (!opts.server && view && error instanceof ApiError && error.status === 0
          && rest?.version === version && JSON.stringify(rest.view) === JSON.stringify(view)) this.wake();
        const opening = view ? this.opens.get(`${version} ${JSON.stringify(view)}`) : undefined;
        if (opts.server || !(error instanceof ApiError) || error.status !== 0 || !opening) throw error;
        await opening;
        if (!this.ready(version, view)) throw error;
        return this.timed("here", () => this.here<T>(work, body));
      }
    }
    const here = () => this.timed("here", () => this.here<T>(work, body));
    // Only an edit says which is quicker: a page turned is drawn already.
    const way = work === "preview" && body.ops.length && body.page === undefined ? this.way() : typical(this.took.here) <= typical(this.took.there) ? "here" : "there";
    const refused = (error: unknown) => error instanceof ApiError && error.status === 409;
    if (way === "both") {
      const asked = [here(), opts.after ? opts.after.then(there) : there()];
      return Promise.any(asked.map((one) => one.catch((error) => {
        if (refused(error)) return { error };       // an answer too, and the same from both
        throw error;
      }))).then((got) => {
        if (got && typeof got === "object" && "error" in got) throw got.error;
        return got as T;
      }, (all: AggregateError) => { throw all.errors[1]; });
    }
    const [first, second] = way === "here" ? [here, there] : [there, here];
    try { return await first(); } catch (error) {
      if (refused(error)) throw error;
      this.took = { here: [], there: [] };
      return second();
    }
  }

  private async here<T>(work: Work, body: Body): Promise<T> {
    const lane = LANES[work];
    const got = JSON.parse(await this.ask<string>(lane, CALLS[work], JSON.stringify(body))) as T & { refused?: string; op?: number };
    this.ask(lane, "ready_for", JSON.stringify({ ops: body.ops })).catch(() => {});
    if (typeof got.refused === "string") throw new ApiError(got.refused, 409, { message: got.refused, op: got.op });
    return got;
  }

  /** A version's edits were saved as a new one: what lies here is that one. */
  // While the workers move onto a saved version, a press is the server's: the
  // workers do not know which version a press is counted from, and one sent
  // meanwhile reached them after the move with its edits counted from the old
  // one, the saved edits made twice (2026-12-11).
  private moving = false;

  async saved(from: string, ops: unknown[], to: string): Promise<void> {
    if (!this.ready(from)) return;
    this.moving = true;
    try {
      const [edit, draw] = await this.both<boolean>("saved", JSON.stringify({ ops, version: to }));
      this.on = edit && draw ? to : "";
      // The copy the first press on it is made on, where the save had none
      // to carry over (a draw worker that had not drawn the last press).
      if (this.on === to) void this.both("ready_for", JSON.stringify({ ops: [] })).catch(() => {});
    } catch { this.on = ""; } finally { this.moving = false; }
  }
}

function workbench(): Bench | null {
  if (typeof Worker === "undefined" || typeof WebAssembly === "undefined") return null;
  return new Worker(new URL("../desk/desk.worker.ts", import.meta.url), { type: "module" }) as Bench;
}
