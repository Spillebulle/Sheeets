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
import { snapshotKey } from "../desk/snapshot";

type Work = "preview" | "sound" | "copy";
type Body = Record<string, unknown> & { ops: unknown[] };
type Given = { music: string; title: string; spans: unknown[] };
type Answer = { id: number; answer?: unknown; failed?: string };
export type Bench = Pick<Worker, "postMessage" | "terminate"> & { onmessage: ((event: MessageEvent) => void) | null; onerror: ((event: ErrorEvent) => void) | null };
/** The worker that answers presses, and the one that draws. */
export type Lane = "edit" | "draw";

const LANES: Record<Work, Lane> = { preview: "draw", sound: "edit", copy: "edit" };
const CALLS: Record<Work, string> = { preview: "preview", sound: "sound", copy: "copied" };
const pyodide = "desk/pyodide-314.0.8/", verovio = "desk/verovio-6.4.1/";

/** How long the player leaves everything alone before the editor is started,
 *  or given another piece, while nobody asks for it (`openSoon`). */
export const ENGINE_STILL = 10_000;
/** How long after Edit is pressed the editor is started: its screen and its
 *  tools are drawn first, which two workers starting beside them held back. */
export const EDIT_SHOWN = 600;
/** How long after Edit is left the two workers are let go: 200 to 800 MB on
 *  the owner's tablet, held until the app was closed (2026-12-22). */
export const LET_GO = 120_000;
/** The editor's code this device has a start kept of (`desk/snapshot.ts`). */
const STARTED = "sheeets.desk-started";

const TRIED = 3;
/** Versions held in the workers at once: the one edited and those it was saved
 *  from, which an undo past a save counts from (`boot.drop`). */
const HELD = 3;
/** How long the way chosen is waited for before the other is asked too: twice
 *  what it takes, and at least this. */
const SLOW_MS = 300;
/** And the server at most this long. */
const SERVER_LATE_MS = 800;
const typical = (times: number[]): number => [...times].sort((a, b) => a - b)[Math.floor(times.length / 2)] ?? 0;

/** How long a version saved waits for the one before it to be laid out here. */
const LIES_MS = 30_000;
/** How long the next question waits for an answer to the one before it. */
const LOST_MS = 8000;

/** One question at a time to whoever answers slowly, and of those waiting only
 *  the last: a page a press was drawn for is of no use to anybody once
 *  another press is made, and three of them were worked on at once on the
 *  server, each slowing the next, 5 to 9 s (2026-12-22). */
export class Turns {
  private on = false;
  private next: { go: () => void; off: () => void } | null = null;
  /** `off`: nobody needs it any more; begun, it is let finish. */
  run<T>(work: () => Promise<T>): { answer: Promise<T>; off: () => void } {
    let off = () => {};
    const answer = new Promise<T>((done, failed) => {
      const go = () => {
        this.on = true;
        let over = false;
        const free = () => { if (over) return; over = true; clearTimeout(lost); this.on = false; const next = this.next; this.next = null; next?.go(); };
        const lost = setTimeout(free, LOST_MS);          // (an answer that never comes holds up nobody for good)
        void work().then(done, failed).finally(free);
      };
      const mine = { go,
        off: () => { if (this.next === mine) this.next = null; failed(new Error("Another page is asked for.")); } };
      off = () => { if (this.next === mine) mine.off(); };
      if (!this.on) mine.go();
      else { this.next?.off(); this.next = mine; }
    });
    return { answer, off };
  }
}

/** How `view` (what the editor is drawn as) is asked for in an address. */
export function printAddress(view: Record<string, string>): string {
  const { profile = "page", ...rest } = view;
  const asked = new URLSearchParams(Object.entries(rest).filter(([, value]) => value)).toString();
  return asked ? `${profile}?${asked}` : profile;
}

class Worktop {
  private waiting = new Map<number, { done: (answer: unknown) => void; failed: (error: Error) => void }>();
  private next = 1;
  /** When it was last asked something. */
  asked = -Infinity;
  constructor(readonly bench: Bench, broke: () => void) {
    bench.onmessage = (event: MessageEvent<Answer>) => {
      const one = this.waiting.get(event.data.id);
      this.waiting.delete(event.data.id);
      if (event.data.failed !== undefined) one?.failed(new Error(event.data.failed));
      else one?.done(event.data.answer);
      this.idle();
    };
    bench.onerror = () => broke();
  }
  ask<T>(call: string, ...args: unknown[]): Promise<T> {
    const id = this.next++;
    this.asked = performance.now();
    return new Promise<T>((done, failed) => {
      this.waiting.set(id, { done: done as (answer: unknown) => void, failed });
      this.bench.postMessage({ id, call, args });
    });
  }
  // What nobody waits for (a page beside the one edited, the copy the next
  // press is made on) is kept here until the worker has nothing else to do: a
  // worker answers in the order it is asked, and a press made after two such
  // pages were asked for waited for both, 0.6 s each on the owner's tablet.
  private later: { call: string; go: () => void }[] = [];
  /** Asked once nothing else is being answered.  Of copies to be made ahead
   *  only the last asked for: the press after the others has been made. */
  askLater<T>(call: string, ...args: unknown[]): Promise<T> {
    return new Promise<T>((done, failed) => {
      if (call === "ready_for") this.later = this.later.filter((one) => one.call !== call);
      this.later.push({ call, go: () => { this.ask<T>(call, ...args).then(done, failed); } });
      this.idle();
    });
  }
  private idle(): void {
    if (!this.waiting.size) this.later.shift()?.go();
  }
  /** What waits asked now, in its order: the version it is counted from goes. */
  asks(): void { for (const one of this.later.splice(0)) if (one.call !== "ready_for") one.go(); }
  get busy(): boolean { return this.waiting.size > 0 || this.later.length > 0; }
  stop(): void {
    this.bench.terminate();
    this.later = [];
    for (const one of this.waiting.values()) one.failed(new Error("The editor on this device stopped."));
    this.waiting.clear();
  }
}

export class Desk {
  private lanes: Record<Lane, Worktop> | null = null;
  private starting: Promise<boolean> | null = null;
  private broken = false;
  private holds: string[] = [];            // the versions that lie here, the one used last at the end
  private laid = new Set<string>();        // and the ways each can be drawn: "version how"
  /** What the workers' code does beyond the first (`boot.can`): its server may be older than this app. */
  private can = new Set<string>();
  private lines: Promise<boolean> | null = null;   // the worker answering presses has an engraver, to draw a line
  private linesReady = false;

  constructor(private api: Api, private make: (lane: Lane) => Bench | null = workbench) {}

  private ask<T>(lane: Lane, call: string, ...args: unknown[]): Promise<T> {
    return this.lanes![lane].ask<T>(call, ...args);
  }
  /** The same call to both workers, which keep the same edits. */
  private both<T>(call: string, ...args: unknown[]): Promise<[T, T]> {
    // (code that knows of one version only is asked in the order things happen)
    if (!this.can.has("versions") && (call === "put" || call === "saved")) for (const top of Object.values(this.lanes!)) top.asks();
    return Promise.all([this.ask<T>("edit", call, ...args), this.ask<T>("draw", call, ...args)]);
  }

  private giveUp(): void {
    this.broken = true;
    this.holds = [];
    const lanes = this.lanes;
    this.lanes = null;
    if (lanes) { lanes.edit.stop(); lanes.draw.stop(); }
  }

  private start(): Promise<boolean> {
    return this.starting ??= (async () => {
      const began = performance.now();
      try {
        const edit = this.make("edit"), draw = edit && this.make("draw");
        if (!edit || !draw) { edit?.terminate(); this.broken = true; return false; }
        const broke = () => this.giveUp();
        this.lanes = { edit: new Worktop(edit, broke), draw: new Worktop(draw, broke) };
        // The rules are the server's that it will be saved on: an app may be
        // older or newer than its server.
        const code = await (await this.api.request("GET", "/desk/sheeets.zip", undefined, true)).arrayBuffer();
        if (new DataView(code).getUint16(0) !== 0x504b) throw new Error("The server has no editor to run here.");
        const runtime = new URL(pyodide, document.baseURI).href, engraver = new URL(verovio, document.baseURI).href, key = snapshotKey(code, pyodide);
        const [can] = await Promise.all([this.ask<string | null>("edit", "start", runtime, code.slice(0), false, key, engraver), this.ask("draw", "start", runtime, code, true, key, engraver)]);
        this.can = new Set(can ? JSON.parse(can) as string[] : []);
        this.by = null;
        performance.measure?.("desk up", { start: began });       // (these: app/tools/edit-ready.mjs)
        this.isUp(); this.wasUp();
        this.letGoLater();
        this.lanes?.edit.askLater<boolean>("kept").then((kept) => { if (kept) localStorage.setItem(STARTED, key); }).catch(() => {});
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
  private wasUp: () => void = () => {};
  private onceUp = new Promise<void>((done) => { this.wasUp = done; });
  private by: string | null = null;
  /** As `drawnBy`, said once the editor has been started for something else:
   *  asking this way starts nothing, nor again once it was let go. */
  async drawnByOnceUp(): Promise<string | null> {
    await this.onceUp;
    if (!this.by && this.lanes) this.by = await this.drawnBy();
    return this.by;
  }

  // When the editor is started.  Its two workers are begun when Edit is
  // wanted, and never for a piece opened to play: the pages come from the
  // device's store or the server.  They were begun with every piece
  // (2026-12-21), then once everything had been left alone for ten seconds,
  // because Edit waited 8 s for them: 45 s of processor time after every
  // start of the app on the owner's tablet, and 190 MB held, for an Edit
  // mostly not entered.  From what is kept of an earlier start they are up
  // soon enough (`desk/snapshot.ts`, 2026-12-22).  So the long quiet moment is
  // used only where that is still to be made: the first start with this code.
  // Until they are up the server answers, as it always did; with no server a
  // page not kept starts them (`post`).  Some time after Edit is left they
  // are let go (`LET_GO`).
  private near = false;
  private resting: { version: string; view: Record<string, string>; stop: () => void } | null = null;

  /** Whether Edit is on the screen, or on its way there. */
  forEdit(on: boolean): void {
    if (this.near === on) return;
    this.near = on;
    clearTimeout(this.entering);
    this.letGoLater();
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
  private leaving: ReturnType<typeof setTimeout> | undefined;
  private letGoLater(): void {
    clearTimeout(this.leaving);
    if (!this.near) this.leaving = setTimeout(() => this.letGo(), LET_GO);
  }
  /** The workers stopped, and what they were given last waits as a piece just
   *  opened does (`openSoon`): Edit, or a page to draw here, starts them again. */
  private letGo(): void {
    const last = this.last, lanes = this.lanes;
    if (this.near || this.broken || !lanes) return;
    // (with no server a piece's pages are drawn here in Play too)
    const asked = Math.max(lanes.edit.asked, lanes.draw.asked);
    if (lanes.edit.busy || lanes.draw.busy || this.moving || this.putting || this.pending.size || performance.now() - asked < LET_GO - 100) { this.letGoLater(); return; }
    this.lanes = null; this.starting = null; this.holds = []; this.laid.clear(); this.laying.clear(); this.opens.clear();
    this.lines = null; this.linesReady = false; this.gone = null; this.took = { here: [], there: [] };
    this.up = new Promise<void>((done) => { this.isUp = done; });
    lanes.edit.stop(); lanes.draw.stop();
    if (last && !this.resting) this.resting = { ...last, stop: () => {} };
  }
  private last: { version: string; view: Record<string, string> } | null = null;

  /** Whether a start with the code there is now is kept on this device. */
  private async startKept(): Promise<boolean> {
    try {
      const said = localStorage.getItem(STARTED);
      if (!said) return false;
      const code = await (await this.api.request("GET", "/desk/sheeets.zip", undefined, true)).arrayBuffer();
      return snapshotKey(code, pyodide) === said;
    } catch { return false; }
  }

  /** `open` when it is wanted, or in a long quiet moment.  One version waits
   *  at a time, the last one asked for; what is returned calls it off. */
  openSoon(version: string, view: Record<string, string>): () => void {
    this.resting?.stop();
    this.resting = null;
    if (this.near && this.entering === undefined) { void this.open(version, view); return () => {}; }
    const mine = { version, view, stop: whenQuiet(() => {
      if (this.resting === mine) void this.startKept().then((kept) => { if (!kept && this.resting === mine) this.wake(); });
    }, ENGINE_STILL, ENGINE_STILL) };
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
  /** Those of them still on their way. */
  private pending = new Set<Promise<void>>();

  open(version: string, view: Record<string, string>): Promise<void> {
    this.last = { version, view };
    const done = this.opening(version, view), key = `${version} ${JSON.stringify(view)}`;
    this.opens.set(key, done);
    this.pending.add(done);
    void done.finally(() => this.pending.delete(done)).catch(() => {});
    return done;
  }

  private async opening(version: string, view: Record<string, string>): Promise<void> {
    if (this.broken || !(await this.start())) return;
    try {
      if (this.holds.includes(version)) this.hold(version);
      else {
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
            if (!this.can.has("versions")) { this.holds = []; this.laid.clear(); }
            await this.both("put", version, given.music, given.title, JSON.stringify(given.spans));
            this.hold(version);
          })();
          const mine = { version, done };
          this.putting = mine;
          done.finally(() => { if (this.putting === mine) this.putting = null; }).catch(() => {});
        }
        await this.putting?.done;
        if (!this.holds.includes(version)) return;
      }
      const how = JSON.stringify(view), key = `${version} ${how}`;
      if (!this.laid.has(key)) {
        let laying = this.laying.get(key);
        if (!laying) {
          laying = (async () => {
            const index = await this.indexOf(indexPath(version, printAddress(view).replaceAll("%2C", ",")));
            if (!this.holds.includes(version)) return;
            // (the worker that answers presses tells the page after one from it: `boot.settle`)
            if (this.can.has("settle")) await this.both("laid", how, index, version);
            else await this.ask("draw", "laid", how, index, ...(this.can.has("versions") ? [version] : []));
            if (this.holds.includes(version)) { this.laid.add(key); performance.mark?.("desk laid"); }
          })().finally(() => this.laying.delete(key));
          this.laying.set(key, laying);
        }
        await laying;
      }
    } catch (error) { console.warn("This version is edited on the server:", error); }
  }

  /** A version lies here, or is used again: past `HELD` the one used longest ago goes. */
  private hold(version: string): void {
    this.holds = [...this.holds.filter((v) => v !== version), version];
    while (this.holds.length > (this.can.has("versions") ? HELD : 1)) {
      const gone = this.holds.shift()!;
      for (const key of [...this.laid]) if (key.startsWith(`${gone} `)) this.laid.delete(key);
      if (this.can.has("versions")) this.both("drop", gone).catch(() => {});
    }
  }

  /** Edit is entered: what the first press on a version needs is got ready
   *  (its file read and copied, its bars counted, 0.4-0.7 s of that press in
   *  node Pyodide), and an engraver for the worker that answers presses, which
   *  draws the line pressed (`line`).  Nothing waits for it. */
  async warm(version: string, ops: unknown[] = []): Promise<void> {
    // (once it is up, and never the reason it is started: `openSoon`)
    await this.up;
    await Promise.all([...this.opens].filter(([key]) => key.startsWith(`${version} `)).map(([, done]) => done));
    if (!this.holds.includes(version)) return;
    if (this.can.has("line")) this.lines ??= this.ask("edit", "engraver").then(() => { performance.mark?.("desk lines"); return (this.linesReady = true); }, () => false);
    if (!this.can.has("warm")) return;
    const asked = JSON.stringify({ ops, version });
    this.lanes?.edit.askLater("warm", asked).then(() => { performance.mark?.("desk warm"); }).catch(() => {});
    this.lanes?.draw.askLater("warm", asked).catch(() => {});
  }

  /** The line pressed drawn again, before its page is: as `boot.line` answers
   *  it, or null where this device is not ready or it cannot be drawn alone.
   *  `where` says which bars it is of (`lib/piece/line.ts`). */
  async line<T>(version: string, ops: unknown[], view: Record<string, string>, where: unknown): Promise<T | null> {
    if (!this.linesReady || !this.ready(version)) return null;
    const began = performance.now();
    try {
      const got = JSON.parse(await this.ask<string>("edit", "line", JSON.stringify({ ops, view, where, version }))) as T | null;
      performance.measure?.("desk line", { start: began });
      return got;
    } catch { return null; }
  }

  /** Whether this device can say how the page stands with a line pressed on it, without its being drawn. */
  get settles(): boolean { return this.linesReady && this.can.has("settle"); }

  /** The page with the line pressed on it (`boot.settle`), where `line` could not
   *  say so yet: the line as it was has to be drawn too. */
  async settle<T>(version: string, ops: unknown[], view: Record<string, string>, where: unknown): Promise<T | null> {
    if (!this.settles || !this.ready(version)) return null;
    const began = performance.now();
    try {
      const got = JSON.parse(await this.ask<string>("edit", "settle", JSON.stringify({ ops, view, where, version }))) as T;
      performance.measure?.("desk settle", { start: began });
      return got;
    } catch { return null; }
  }

  /** The page shown measured (`boot.plain`), which `settle` needs to say how
   *  its lines stand once one of them is higher or lower.  It takes as long
   *  as drawing the page: for a pause. */
  async ruler(version: string, ops: unknown[], view: Record<string, string>, where: unknown): Promise<unknown> {
    if (!this.settles || !this.ready(version)) return null;
    return JSON.parse(await this.lanes!.draw.askLater<string>("plain", JSON.stringify({ ops, view, where, version })).catch(() => "null"));
  }

  /** What is asked of a worker, naming the version it counts from where the worker knows of several. */
  private counted(version: string, body: Record<string, unknown>): string {
    return JSON.stringify(this.can.has("versions") ? { ...body, version } : body);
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

  /** The same drawn by this device, once it has nothing else to do; null
   *  where the version is not laid out here. */
  async drawnHere(version: string, view: Record<string, string>, page: number): Promise<string | null> {
    if (this.moving || !this.holds.includes(version) || !this.ready(version, view)) return null;
    const text = await this.lanes!.draw.askLater<string>(CALLS.preview, this.counted(version, { ops: [], view, page })).catch(() => "");
    return /"svg":/.test(text) ? text : null;
  }

  /** How long an answer takes here and from the server, of the last few. */
  private took = { here: [] as number[], there: [] as number[] };

  /** Which way is asked: both, until each has answered a few times, and then
   *  this device alone where it is the quicker.  Never the server alone: it
   *  answered in 0.6 s mostly and in 2 to 3 now and then, and the device, asked
   *  0.8 s later, made 1.7 s of a page both would have had in 0.9 (the owner's
   *  tablet, 19 presses each, 2026-12-22). */
  private way(): "both" | "here" {
    // Editor code of an older server cannot draw the line first, so the page is
    // all a press waits for: both are asked every time.  Chosen by the last
    // few answers, a device of 1.5 s was asked alone while the server took
    // 0.6, and a server that stalled was waited for (both 2026-12-22).
    if (!this.versions) return "both";
    const { here, there } = this.took;
    if (here.length < TRIED || there.length < TRIED) return "both";
    return typical(here) <= typical(there) ? "here" : "both";
  }

  private turns = { here: new Turns(), there: new Turns() };

  private async timed<T>(where: "here" | "there", work: () => Promise<T>): Promise<T> {
    const began = performance.now();
    const answer = await work();
    this.took[where] = [...this.took[where], performance.now() - began].slice(-5);
    performance.measure?.(`desk ${where}`, { start: began });   // for app/tools/edit-speed.mjs
    return answer;
  }

  ready(version: string, view?: Record<string, string>): boolean {
    const on = this.holds.includes(version) ? version : this.gone?.from === version ? this.gone.to : null;
    return !this.broken && on !== null && this.holds.includes(on) && (view === undefined || this.laid.has(`${on} ${JSON.stringify(view)}`));
  }

  /** What one more press changed, before its page is drawn: the bars it
   *  changed, what is selected, said and flagged (`desk.Desk.quick`).  Null
   *  where this device is not ready, or the page has to be drawn first. */
  async quick<T>(version: string, ops: unknown[]): Promise<T | null> {
    if (!this.ready(version)) return null;
    const began = performance.now();
    if (this.moving) await this.moving;
    const on = this.onto(version, ops);
    if (!on) return null;
    let got: (T & { refused?: string; op?: number }) | null;
    try {
      got = JSON.parse(await this.ask<string>("edit", "quick", this.counted(on.version, { ops: on.ops })));
    } catch { return null; }
    performance.measure?.("desk quick", { start: began });
    this.lanes?.edit.askLater("ready_for", this.counted(on.version, { ops: on.ops })).catch(() => {});
    if (got && typeof got.refused === "string") throw refusal(got.refused, got.op, on.skipped);
    return got;
  }

  /** What the server answers at `edit/<work>`, from here where it can be.
   *  `server` asks the server alone, as where this device is not ready (the
   *  measuring page's "Drawn by the server").  `after`: while both are
   *  asked, the server is asked only once that has come (a press's frame:
   *  the request is work on this thread, and the device's worker is asked
   *  at once).  `later`: nobody is waiting for it, and this device draws it
   *  once it has nothing else to do.  `device`: this device alone. */
  async post<T>(version: string, work: Work, body: Body, opts: { server?: boolean; after?: Promise<unknown>; later?: boolean; device?: boolean } = {}): Promise<T> {
    const server = async () => from(await this.api.post<T>(`/api/versions/${version}/edit/${work}`, body), version);
    const there = () => this.timed("there", server);
    const view = work === "preview" ? (body.view as Record<string, string>) ?? {} : undefined;
    if (opts.server || !this.ready(version, view)) {
      try { return await server(); }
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
        return this.timed("here", () => this.here<T>(version, work, body, opts.later));
      }
    }
    const here = () => this.timed("here", () => this.here<T>(version, work, body, opts.later));
    if (opts.device) return here();
    // Only an edit says which is quicker: a page turned is drawn already.
    const way = work === "preview" && body.ops.length && body.page === undefined ? this.way() : typical(this.took.here) <= typical(this.took.there) ? "here" : "there";
    const refused = (error: unknown) => error instanceof ApiError && error.status === 409;
    if (way === "both") {
      // (each works on one page at a time, and the last press is the next: `Turns`)
      const mine = this.turns.here.run(here), theirs = this.turns.there.run(() => (opts.after ?? Promise.resolve()).then(there));
      const asked = [mine.answer, theirs.answer];
      return Promise.any(asked.map((one) => one.catch((error) => {
        if (refused(error)) return { error };       // an answer too, and the same from both
        throw error;
      }))).finally(() => { mine.off(); theirs.off(); }).then((got) => {
        if (got && typeof got === "object" && "error" in got) throw got.error;
        return got as T;
      }, (all: AggregateError) => { throw all.errors[1]; });
    }
    const [first, second] = way === "here" ? [here, there] : [there, here];
    // The way chosen may be held up by something it was asked before (a
    // preview was once 12 s in the device's queue, 2026-12-22): the other is
    // asked too when it takes far longer than it does.
    let late: Promise<{ got: T } | { error: unknown }> | null = null;
    const answered = (work: Promise<T>) => work.then((got) => ({ got }), (error: unknown) => ({ error }));
    const chosen = answered(first());
    // (this device's worker has nothing else to do meanwhile: it is asked soon after the server is late, not at twice its
    // time, which a slow answer or two made 4 s on the owner's tablet, 2026-12-22)
    const wait = Math.max(SLOW_MS, way === "there" ? Math.min(SERVER_LATE_MS, 1.2 * typical(this.took.there)) : 2 * typical(this.took.here));
    let timer: ReturnType<typeof setTimeout> | undefined;
    const slow = opts.later ? new Promise<null>(() => {}) : new Promise<null>((done) => { timer = setTimeout(() => done(null), wait); });
    let answer = await Promise.race([chosen, slow]);
    clearTimeout(timer);
    if (answer === null) {
      late = answered(second());
      answer = await Promise.race([chosen, late]);
      // (one that failed says nothing of the other)
      if ("error" in answer && !refused(answer.error)) { const [a, b] = await Promise.all([chosen, late]); answer = "error" in a ? b : a; }
    }
    if ("got" in answer) return answer.got;
    if (refused(answer.error) || late) throw answer.error;
    this.took = { here: [], there: [] };
    return second();
  }

  private async here<T>(version: string, work: Work, body: Body, later = false): Promise<T> {
    if (this.moving) await this.moving;
    const on = this.onto(version, body.ops);
    if (!on) throw new Error("This version is no longer the one on this device.");
    const asked = this.counted(on.version, { ...body, ops: on.ops }), top = this.lanes![LANES[work]];
    const got = JSON.parse(await (later ? top.askLater<string>(CALLS[work], asked) : top.ask<string>(CALLS[work], asked))) as T & { refused?: string; op?: number };
    top.askLater("ready_for", this.counted(on.version, { ops: on.ops })).catch(() => {});
    if (typeof got.refused === "string") throw refusal(got.refused, got.op, on.skipped);
    return from(got, on.version);
  }

  /** A version's edits were saved as a new one: what lies here is that one. */
  //
  // The version it was saved from stays too, to be counted from after an undo
  // past the save, and to answer the presses made until the workers have moved
  // (`versions`).
  //
  // Code that knows of one version only does not know which version a press is
  // counted from: one sent while the workers move onto a saved version
  // reached them after the move with its edits counted from the old one, the
  // saved edits made twice (2026-12-11).  So a press counted from the version
  // that is gone waits for the move, and is counted from the new one: the
  // edits saved are taken off its list (`onto`).  It was the server's alone
  // until 2026-12-22, whose first page of a version just saved took 10 s.
  private moving: Promise<unknown> | null = null;
  private gone: { from: string; ops: unknown[]; to: string } | null = null;
  /** The version lying here that these edits can be counted from, and how many of them it holds already. */
  private onto(version: string, ops: unknown[]): { version: string; ops: unknown[]; skipped: number } | null {
    if (this.holds.includes(version)) return { version, ops, skipped: 0 };
    const gone = this.gone;
    if (gone?.from !== version || !this.holds.includes(gone.to) || !gone.ops.every((o, k) => ops[k] === o)) return null;
    return { version: gone.to, ops: ops.slice(gone.ops.length), skipped: gone.ops.length };
  }
  /** Whether an undo past a save can be counted from the version before it here. */
  get versions(): boolean { return this.can.has("versions"); }

  /** Done with laying a version out here, or never going to: what is saved
   *  from it is it with its edits, as it lies here.  Saved before it was, the
   *  new version was never laid out on the device, nor any saved after it: the
   *  server alone drew every page from then on, 9 to 13 s each for a version
   *  a moment old (the owner's tablet, 2026-12-22). */
  private async lies(version: string): Promise<void> {
    const end = performance.now() + LIES_MS;
    while (!this.broken && performance.now() < end) {
      const opens = [...this.opens].filter(([key]) => key.startsWith(`${version} `)).map(([, done]) => done);
      if (opens.length) { await Promise.race([Promise.all(opens), new Promise((done) => setTimeout(done, LIES_MS))]); return; }
      if (this.holds.includes(version) || !this.near) return;
      await new Promise((done) => setTimeout(done, 100));         // (Edit was just entered: it is opened soon)
    }
  }

  async saved(from: string, ops: unknown[], to: string): Promise<void> {
    if (!this.holds.includes(from) || [...this.opens].some(([key, done]) => key.startsWith(`${from} `) && this.pending.has(done))) await this.lies(from);
    if (this.moving) await this.moving;
    // (saved after an undo past the save before: with code that holds one version, what lies here is that save,
    // and none of it may be taken for this one.  It was: the app drew and answered from bars the file did not
    // have, 2026-12-22, found by `tools/edit-check.mjs`)
    const on = this.ready(from) ? this.onto(from, ops) : null;
    if (!on) return;
    const versions = this.can.has("versions"), move = this.both<boolean>("saved", JSON.stringify({ ops: on.ops, version: to, ...(versions ? { from: on.version } : {}) }));
    let moved: () => void = () => {};
    if (!versions) { this.moving = new Promise<void>((done) => { moved = done; }); this.gone = { from, ops, to }; }
    try {
      const [edit, draw] = await move;
      if (!edit || !draw) { if (!versions) this.holds = []; return; }
      for (const key of [...this.laid]) {
        if (!key.startsWith(`${on.version} `)) continue;
        this.laid.add(`${to}${key.slice(on.version.length)}`);
      }
      this.hold(to);
      // The copy the first press on it is made on, where the save had none
      // to carry over (a draw worker that had not drawn the last press).
      const ready = this.counted(to, { ops: [] });
      for (const top of [this.lanes?.edit, this.lanes?.draw]) top?.askLater("ready_for", ready).catch(() => {});
    } catch { if (!versions) this.holds = []; } finally { if (!versions) { this.moving = null; moved(); } }
  }
}

/** A page, saying which version its bars are counted from (`editor.storedBars`). */
function from<T>(got: T, version: string): T {
  if (got && typeof got === "object" && "origins" in got) (got as { of?: string }).of = version;
  return got;
}

/** An edit that cannot be made, as the server says it: which one, of all that were asked. */
const refusal = (said: string, op: number | undefined, skipped: number) =>
  new ApiError(said, 409, { message: said, op: op === undefined ? op : op + skipped });

function workbench(): Bench | null {
  if (typeof Worker === "undefined" || typeof WebAssembly === "undefined") return null;
  return new Worker(new URL("../desk/desk.worker.ts", import.meta.url), { type: "module" }) as Bench;
}
