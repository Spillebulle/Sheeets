// A page's text packed for the device's store and unpacked again.  Packed in
// a worker, started with the first page to pack; where there is none, here.
// Unpacked here: a first page is waited for, and a worker's start is longer
// than the unpacking (1.1 ms for 0.45 MB on the PC).
import { pack, unpack } from "../offline/shelf";

let worker: Worker | null | undefined;
let next = 1;
const waiting = new Map<number, { text: string; done: (packed: ArrayBuffer) => void; failed: (error: unknown) => void }>();

const here = (text: string) => pack(new TextEncoder().encode(text).buffer as ArrayBuffer);

/** The worker is let go, and what it had is packed here. */
function giveUp(): void {
  worker?.terminate();
  worker = null;
  const all = [...waiting.values()];
  waiting.clear();
  for (const one of all) here(one.text).then(one.done, one.failed);
}

function bench(): Worker | null {
  if (worker !== undefined) return worker;
  if (typeof Worker === "undefined") return (worker = null);
  try { worker = new Worker(new URL("./pack.worker.ts", import.meta.url), { type: "module" }); } catch { return (worker = null); }
  worker.onmessage = (event: MessageEvent<{ id: number; packed?: ArrayBuffer; failed?: string }>) => {
    const one = waiting.get(event.data.id);
    waiting.delete(event.data.id);
    if (event.data.packed) one?.done(event.data.packed); else one?.failed(new Error(event.data.failed));
  };
  worker.onerror = () => giveUp();
  return worker;
}

export function packed(text: string): Promise<ArrayBuffer> {
  const to = bench();
  if (!to) return here(text);
  return new Promise((done, failed) => {
    const id = next++;
    waiting.set(id, { text, done, failed });
    to.postMessage({ id, text });
  });
}

export async function unpacked(body: ArrayBuffer): Promise<string> {
  return new TextDecoder().decode(await unpack(body));
}
