// The editor's own Python, run on this device: `boot.py` and the modules it
// brings, in Pyodide, drawing with Verovio.  The interface talks to it through
// `lib/desk.ts`, which sends one thing at a time and goes to the server for
// whatever this cannot do.
import { loadPyodide } from "pyodide";
import type createVerovio from "verovio/wasm";
import { VerovioToolkit } from "verovio/esm";
import { filesUnder, keepSnapshot, keptSnapshot, putFiles } from "./snapshot";

type Boot = {
  engraver(made: unknown): void;
  put(version: string, music: string, title: string, spans: string): void;
  laid(view: string, index: string): void;
  has(version: string): boolean;
  preview(asked: string): string;
  quick(asked: string): string;
  ready_for(asked: string): void;
  sound(asked: string): string;
  copied(asked: string): string;
  saved(asked: string): boolean;
  drawn_by(): string;
  // (not in the code of a server older than 0.8.2)
  can?(): string;
  line?(asked: string): string;
  warm?(asked: string): void;
  drop?(version: string): void;
  settle?(asked: string): string;
  plain?(asked: string): string;
};

let boot: Boot | null = null;

// `drawing`: this one draws pages, and has Verovio; the other answers presses
// and has none (`lib/desk.ts`).
async function start(runtime: string, code: ArrayBuffer, drawing: boolean, key: string): Promise<void> {
  const [made, tools] = await Promise.all([python(runtime, code, !drawing, key), drawing ? verovio() : null]);
  boot = made;
  if (tools) boot.engraver(tools);
}

/** Whether a start is kept on this device for the next (asked as "kept"). */
let keeps: Promise<boolean> = Promise.resolve(false);

/** The editor's Python with its code read: from what this device kept of an
 *  earlier start (`snapshot.ts`), else from the beginning.  `keeping`: this
 *  worker keeps it for the next where there is none.  One of the two does.
 *  `key`: what it is kept under (`snapshotKey`). */
async function python(runtime: string, code: ArrayBuffer, keeping: boolean, key: string): Promise<Boot> {
  const from = performance.now(), kept = await keptSnapshot(key);
  if (kept) keeps = Promise.resolve(true);
  if (kept) {
    try {
      const ready = await loadPyodide({ indexURL: runtime, _loadSnapshot: kept.memory });
      // (what is read as a file, the shapes of the signs among it, is not in memory)
      putFiles(ready.FS, kept.files);
      const got = ready.pyimport("boot") as unknown as Boot;
      performance.measure("desk python kept", { start: from });
      return got;
    } catch (error) {
      console.warn("The editor's kept start does not fit, and it starts from the beginning:", error);
      keeps = Promise.resolve(false);
      await keepSnapshot(key, null);
    }
  }
  const ready = await loadPyodide({ indexURL: runtime, ...(keeping ? { _makeSnapshot: true } : {}) });
  ready.unpackArchive(new Uint8Array(code), "zip");
  if (keeping) {
    // Before anything of JavaScript's is handed over: a snapshot cannot hold it.
    try {
      const at = ready.runPython("import boot, gc, os\ngc.collect()\nos.path.dirname(boot.__file__)") as string;
      const memory = ready.makeMemorySnapshot();
      keeps = keepSnapshot(key, { memory, files: filesUnder(ready.FS, at) });
    } catch (error) { console.warn("The editor's start could not be kept:", error); }
  }
  const got = ready.pyimport("boot") as unknown as Boot;
  performance.measure("desk python", { start: from });
  return got;
}

/** Verovio as `boot.engraver` takes it.  The worker that draws starts with
 *  one; the one that answers presses is given one when Edit is entered, to
 *  draw the line pressed. */
let engraverAt = "";
async function verovio(): Promise<unknown> {
  const from = performance.now();
  // (its script with the WebAssembly beside it: `tools/desk-files.mjs`)
  const wasm = await import(/* @vite-ignore */ `${engraverAt}verovio.mjs`) as { default: typeof createVerovio };
  const engraver = await wasm.default();
  const made = new VerovioToolkit(engraver);
  engraver.cwrap("enableLog", null, ["number"])(1);       // errors only
  performance.measure("desk verovio", { start: from });
  return {
    setOptions: (text: string) => made.setOptions(JSON.parse(text)), resetOptions: () => made.resetOptions(),
    loadData: (text: string) => made.loadData(text), getPageCount: () => made.getPageCount(),
    renderToSVG: (page: number) => made.renderToSVG(page), getMEI: () => made.getMEI({}),
    getPageWithElement: (id: string) => made.getPageWithElement(id),
    redoLayout: (text: string) => made.redoLayout(JSON.parse(text)),
  };
}

self.onmessage = async (event: MessageEvent<{ id: number; call: string; args: unknown[] }>) => {
  const { id, call, args } = event.data;
  try {
    let answer: unknown = null;
    const from = performance.now();
    if (call === "start") {
      engraverAt = args[4] as string;
      await start(args[0] as string, args[1] as ArrayBuffer, args[2] as boolean, args[3] as string);
      answer = boot!.can?.() ?? null;
    } else if (call === "kept") answer = await keeps;
    else if (call === "engraver") boot!.engraver(await verovio());
    else {
      const work = boot![call as keyof Boot] as (...given: unknown[]) => unknown;
      answer = work(...args);
    }
    performance.measure(`desk ${call}`, { start: from });      // (for a trace: `app/tools/tablet.mjs trace`)
    self.postMessage({ id, answer });
  } catch (error) {
    self.postMessage({ id, failed: String((error as Error)?.message ?? error) });
  }
};
