// The editor's own Python, run on this device: `boot.py` and the modules it
// brings, in Pyodide, drawing with Verovio.  The interface talks to it through
// `lib/desk.ts`, which sends one thing at a time and goes to the server for
// whatever this cannot do.
import { loadPyodide } from "pyodide";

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
async function start(runtime: string, code: ArrayBuffer, drawing = true): Promise<void> {
  if (!drawing) {
    const python = await loadPyodide({ indexURL: runtime });
    python.unpackArchive(new Uint8Array(code), "zip");
    boot = python.pyimport("boot") as unknown as Boot;
    return;
  }
  const [python, tools] = await Promise.all([loadPyodide({ indexURL: runtime }), verovio()]);
  python.unpackArchive(new Uint8Array(code), "zip");
  boot = python.pyimport("boot") as unknown as Boot;
  boot.engraver(tools);
}

/** Verovio as `boot.engraver` takes it.  The worker that draws starts with
 *  one; the one that answers presses is given one when Edit is entered, to
 *  draw the line pressed. */
async function verovio(): Promise<unknown> {
  const [wasm, esm] = await Promise.all([import("verovio/wasm"), import("verovio/esm")]);
  const engraver = await wasm.default();
  const made = new esm.VerovioToolkit(engraver);
  engraver.cwrap("enableLog", null, ["number"])(1);       // errors only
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
    if (call === "start") {
      await start(args[0] as string, args[1] as ArrayBuffer, args[2] as boolean | undefined);
      answer = boot!.can?.() ?? null;
    } else if (call === "engraver") boot!.engraver(await verovio());
    else {
      const work = boot![call as keyof Boot] as (...given: unknown[]) => unknown;
      answer = work(...args);
    }
    self.postMessage({ id, answer });
  } catch (error) {
    self.postMessage({ id, failed: String((error as Error)?.message ?? error) });
  }
};
