// Where the time inside one measured action went: the measuring run's deeper
// figures (`measure.svelte.ts`).  Nothing here runs outside a run.
//
// For each probe, from the press to the second frame after it resolved:
// - the **long animation frames** in it (Chrome 123+, `long-animation-frame`:
//   only frames over 50 ms are reported), each split into script (with what
//   called it and which function), forced style and layout inside script,
//   the rendering steps (animation-frame callbacks, observers), style and
//   layout to the end of the frame, and what is left;
// - the app's own `performance.mark` and `measure` entries in it (the old
//   ones, "picture made", "page measured", ..., and the steps of `timing.ts`);
// - every animation frame (a requestAnimationFrame loop running only while a
//   probe is timed), so that a probe with no long frame still says how many
//   frames it took and the longest;
// - the requests it made, and what the document held after it.
import { timing } from "./timing";

export type Script = { invoker: string; type: string; fn: string; url: string; pos: number; ms: number; forced: number; pause: number };
export type Frame = { start: number; ms: number; render: number; layout: number; blocking: number; scripts: Script[] };
export type Mark = { name: string; start: number; ms: number };
export type Request = { path: string; start: number; ms: number; bytes: number };
export type Counts = { elements: number; pages: number; svgs: number; canvases: number; imgs: number; heapMB: number | null };

/** One probe's window, as found. */
export type Window = { from: number; frames: Frame[]; marks: Mark[]; requests: Request[]; ticks: number[]; counts: Counts | null };

/** The window as sums: what the text shows. */
export type Breakdown = {
  ms: number;
  long: number; inLong: number;           // long frames, and their time
  script: number; forced: number; rendering: number; layout: number; other: number; blocking: number;
  top: [string, number][];                // script by who: the heaviest few
  frames: number; longest: number;        // every frame in the window
  marks: [string, number, number, number][];   // [name, count, ms, first at]: when it came, from the press
  requests: number; kb: number;
};

const short = (url: string) => url.replace(/^.*\//, "").replace(/\?.*$/, "");

/** Who a script entry is, for the totals: its function where the browser
 *  names one, else what called it. */
export function who(s: Script): string {
  const where = s.url ? ` ${short(s.url)}:${s.pos}` : "";
  return s.fn ? `${s.fn}${where}` : `${s.invoker || s.type || "script"}${where}`;
}

const r1 = (v: number) => Math.round(v * 10) / 10;

/** The window's sums.  A long frame partly in the window counts whole. */
export function breakdown(w: Window, ms: number): Breakdown {
  let script = 0, forced = 0, rendering = 0, layout = 0, inLong = 0, blocking = 0;
  const by = new Map<string, number>();
  for (const f of w.frames) {
    inLong += f.ms; blocking += f.blocking;
    const end = f.start + f.ms;
    const styleAt = f.layout > 0 ? f.layout : end, renderAt = f.render > 0 ? f.render : styleAt;
    rendering += Math.max(0, styleAt - renderAt);
    layout += Math.max(0, end - styleAt);
    for (const s of f.scripts) {
      script += s.ms; forced += s.forced;
      by.set(who(s), (by.get(who(s)) ?? 0) + s.ms);
    }
  }
  const other = Math.max(0, inLong - script - rendering - layout);
  const top = [...by].sort((a, b) => b[1] - a[1]).slice(0, 5).map(([k, v]) => [k, r1(v)] as [string, number]);
  // (the press to the first frame, and the last frame to the end, are gaps too)
  const edges = [w.from, ...w.ticks.filter((t) => t > w.from && t < w.from + ms), w.from + ms];
  let longest = 0;
  for (let i = 1; i < edges.length; i++) longest = Math.max(longest, edges[i] - edges[i - 1]);
  const marks = new Map<string, [number, number, number]>();
  for (const m of w.marks) {
    const had = marks.get(m.name) ?? [0, 0, m.start - w.from];
    marks.set(m.name, [had[0] + 1, had[1] + m.ms, Math.min(had[2], m.start - w.from)]);
  }
  return {
    ms: r1(ms), long: w.frames.length, inLong: r1(inLong), script: r1(script), forced: r1(forced), rendering: r1(rendering),
    layout: r1(layout), other: r1(other), blocking: r1(blocking), top, frames: edges.length - 2, longest: r1(longest),
    marks: [...marks].sort((a, b) => a[1][2] - b[1][2]).map(([name, [n, t, at]]) => [name, n, r1(t), r1(at)] as [string, number, number, number]),
    requests: w.requests.length, kb: r1(w.requests.reduce((t, q) => t + q.bytes, 0) / 1024),
  };
}

/** Breakdowns of several samples of one action, as means. */
export function mean(all: Breakdown[]): Breakdown | null {
  if (!all.length) return null;
  const n = all.length, avg = (f: (b: Breakdown) => number) => r1(all.reduce((t, b) => t + f(b), 0) / n);
  const tops = new Map<string, number>(), marks = new Map<string, [number, number, number, number]>();
  for (const b of all) {
    for (const [k, v] of b.top) tops.set(k, (tops.get(k) ?? 0) + v);
    for (const [k, c, t, at] of b.marks) { const had = marks.get(k) ?? [0, 0, 0, 0]; marks.set(k, [had[0] + c, had[1] + t, had[2] + at, had[3] + 1]); }
  }
  return {
    ms: avg((b) => b.ms), long: avg((b) => b.long), inLong: avg((b) => b.inLong), script: avg((b) => b.script), forced: avg((b) => b.forced),
    rendering: avg((b) => b.rendering), layout: avg((b) => b.layout), other: avg((b) => b.other), blocking: avg((b) => b.blocking),
    top: [...tops].sort((a, b) => b[1] - a[1]).slice(0, 4).map(([k, v]) => [k, r1(v / n)]),
    frames: avg((b) => b.frames), longest: avg((b) => b.longest),
    // (when a mark came: the mean over the samples it came in)
    marks: [...marks].map(([k, [c, t, at, seen]]) => [k, r1(c / n), r1(t / n), r1(at / seen)] as [string, number, number, number]).sort((a, b) => a[3] - b[3]),
    requests: avg((b) => b.requests), kb: avg((b) => b.kb),
  };
}

const ms0 = (v: number) => String(Math.round(v));

/** One line for an action: "mode 115 ms: 2 long frames, 98 ms = script 30 (...) + ...". */
export function line(action: string, b: Breakdown, counts: Counts | null): string {
  const parts = [`${action.padEnd(10)} ${ms0(b.ms)} ms:`];
  if (b.long > 0) {
    const top = b.top.length ? ` (${b.top.slice(0, 3).map(([k, v]) => `${k} ${ms0(v)}`).join(", ")})` : "";
    parts.push(`${b.long === 1 ? "1 long frame" : `${b.long} long frames`} ${ms0(b.inLong)} ms = script ${ms0(b.script)}${top}`
      + `${b.forced >= 1 ? ` [forced layout ${ms0(b.forced)}]` : ""} + rendering steps ${ms0(b.rendering)} + style, layout and paint ${ms0(b.layout)}`
      + ` + other ${ms0(b.other)}; blocking ${ms0(b.blocking)};`);
  } else parts.push("no long frame;");
  parts.push(`${ms0(b.frames)} frames, longest ${ms0(b.longest)} ms`);
  // The app's steps as a timeline: a mark at the time it came, a measure as its time (and when it began).
  if (b.marks.length) parts.push(`; app: ${b.marks.slice(0, 12).map(([k, n, t, at]) => t > 0
    ? `${k}${n >= 1.5 ? ` x${Math.round(n)}` : ""} ${ms0(t)} ms @${ms0(at)}` : `${k} @${ms0(at)}`).join(", ")}`);
  if (b.requests) parts.push(`; ${b.requests} requests ${ms0(b.kb)} KB`);
  if (counts) parts.push(`; ${counts.elements.toLocaleString("en")} elements, ${counts.pages} pages${counts.heapMB !== null ? `, heap ${counts.heapMB} MB` : ""}`);
  return parts.join(" ").replace(/ ;/g, ";");
}

type LoafEntry = PerformanceEntry & { renderStart: number; styleAndLayoutStart: number; blockingDuration: number;
  scripts: { invoker: string; invokerType: string; sourceFunctionName: string; sourceURL: string; sourceCharPosition: number;
    duration: number; forcedStyleAndLayoutDuration: number; pauseDuration: number }[] };

/** What the document holds: read after a probe, outside its time. */
export function countNow(): Counts {
  const memory = (performance as Performance & { memory?: { usedJSHeapSize: number } }).memory;
  return {
    elements: document.getElementsByTagName("*").length,
    pages: document.querySelectorAll(".page").length,
    svgs: document.getElementsByTagName("svg").length,
    canvases: document.getElementsByTagName("canvas").length,
    imgs: document.getElementsByTagName("img").length,
    heapMB: memory ? Math.round(memory.usedJSHeapSize / 2 ** 20) : null,
  };
}

/** Watches while a run measures.  `begin` before a probe, `end` after it. */
export class Tracer {
  readonly loaf: boolean;
  private observers: PerformanceObserver[] = [];
  private frames: Frame[] = [];
  private marks: Mark[] = [];
  private requests: Request[] = [];
  private ticks: number[] = [];
  private ticking = 0;

  constructor() {
    this.loaf = typeof PerformanceObserver !== "undefined" && (PerformanceObserver.supportedEntryTypes ?? []).includes("long-animation-frame");
  }

  start(): void {
    timing.on = true;
    if (typeof PerformanceObserver === "undefined") return;
    const watch = (type: string, take: (list: PerformanceEntryList) => void) => {
      if (!(PerformanceObserver.supportedEntryTypes ?? []).includes(type)) return;
      const o = new PerformanceObserver((list) => take(list.getEntries()));
      o.observe({ type, buffered: false });
      this.observers.push(o);
    };
    watch("long-animation-frame", (list) => this.takeFrames(list));
    watch("mark", (list) => this.takeMarks(list));
    watch("measure", (list) => this.takeMarks(list));
    watch("resource", (list) => this.takeRequests(list));
  }

  stop(): void {
    timing.on = false;
    for (const o of this.observers) o.disconnect();
    this.observers = [];
    this.stopTicking();
  }

  private takeFrames(list: PerformanceEntryList): void {
    for (const e of list as LoafEntry[]) {
      this.frames.push({
        start: e.startTime, ms: e.duration, render: e.renderStart, layout: e.styleAndLayoutStart, blocking: e.blockingDuration,
        scripts: [...(e.scripts ?? [])].sort((a, b) => b.duration - a.duration).slice(0, 12).map((s) => ({
          invoker: s.invoker, type: s.invokerType, fn: s.sourceFunctionName, url: s.sourceURL, pos: s.sourceCharPosition,
          ms: r1(s.duration), forced: r1(s.forcedStyleAndLayoutDuration), pause: r1(s.pauseDuration),
        })),
      });
    }
  }
  private takeMarks(list: PerformanceEntryList): void {
    for (const e of list) this.marks.push({ name: e.name, start: e.startTime, ms: e.duration });
  }
  private takeRequests(list: PerformanceEntryList): void {
    for (const e of list as PerformanceResourceTiming[]) {
      let path = e.name;
      try { path = new URL(e.name).pathname; } catch { /* as it is */ }
      this.requests.push({ path, start: e.startTime, ms: e.duration, bytes: e.transferSize || e.encodedBodySize || 0 });
    }
  }

  private stopTicking(): void { if (this.ticking) cancelAnimationFrame(this.ticking); this.ticking = 0; }

  /** Before a probe: frames are counted from here. */
  begin(): void {
    this.stopTicking();
    this.ticks = [];
    const tick = (t: number) => { this.ticks.push(t); this.ticking = requestAnimationFrame(tick); };
    this.ticking = requestAnimationFrame(tick);
  }

  /** After a probe timed from `from` to `to`: what happened in it.  Waits a
   *  frame and a task for the browser to report the last frame. */
  async end(from: number, to: number): Promise<Window> {
    this.stopTicking();
    await new Promise((done) => requestAnimationFrame(() => setTimeout(done, 0)));
    for (const o of this.observers) {
      const left = o.takeRecords();
      if (!left.length) continue;
      const type = left[0].entryType;
      if (type === "long-animation-frame") this.takeFrames(left);
      else if (type === "resource") this.takeRequests(left);
      else this.takeMarks(left);
    }
    const inside = <T extends { start: number }>(all: T[], ends: (x: T) => number) => all.filter((x) => ends(x) > from && x.start < to);
    const w: Window = {
      from,
      frames: inside(this.frames, (f) => f.start + f.ms),
      marks: inside(this.marks, (m) => m.start + Math.max(m.ms, 0.001)),
      requests: inside(this.requests, (q) => q.start + q.ms),
      ticks: this.ticks.filter((t) => t >= from - 20 && t <= to + 1),
      counts: null,
    };
    // Nothing older is asked for again.
    const keep = <T extends { start: number }>(all: T[]) => all.filter((x) => x.start >= to - 1000);
    this.frames = keep(this.frames); this.marks = keep(this.marks); this.requests = keep(this.requests);
    return w;
  }
}
