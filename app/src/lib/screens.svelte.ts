// The screens that are not the library, each a file of its own.
//
// The app's start read and compiled the code of every screen before the first
// row of the library: 942 kB, 80 to 150 ms on the owner's tablet (2026-12-22).
// Now it reads the library's, and the others' right after its first frame (off
// the page's thread), so that one opened by a press is there.  Opened on
// another screen, the app waits for that one before it draws (`main.ts`).
import type { Component } from "svelte";

const LOADS = {
  piece: () => import("../routes/Piece.svelte"),
  setlists: () => import("../routes/Setlists.svelte"),
  settings: () => import("../routes/Settings.svelte"),
  new: () => import("../routes/NewPiece.svelte"),
  upload: () => import("../routes/Upload.svelte"),
  review: () => import("../routes/Review.svelte"),
};
type Name = keyof typeof LOADS;
type Props<N extends Name> = Awaited<ReturnType<(typeof LOADS)[N]>>["default"] extends Component<infer P> ? Component<P> : never;

let here = $state.raw<Partial<Record<Name, unknown>>>({});
let failed = $state(false);
const asked = new Map<Name, Promise<void>>();

function load(name: Name): Promise<void> {
  let one = asked.get(name);
  if (!one) {
    one = LOADS[name]().then((made) => { here = { ...here, [name]: made.default }; failed = false; },
      // (in a browser, a tab left open over a new release: its files are gone)
      (error) => { asked.delete(name); failed = true; console.warn("A screen could not be loaded:", error); });
    asked.set(name, one);
  }
  return one;
}

/** The screen, or null while it is read (it is asked for by this). */
export function screen<N extends Name>(name: N): Props<N> | null {
  const one = here[name];
  if (!one) void load(name);
  return (one ?? null) as Props<N> | null;
}
export const screenFailed = (): boolean => failed;

/** The one an address opens, read before the app is drawn. */
export function firstScreen(part: string | undefined): Promise<void> {
  const name = part === "play" ? "piece" : part;
  return name && name in LOADS ? load(name as Name) : Promise.resolve();
}

/** All of them, once the first is drawn: a piece first, the likeliest. */
export async function otherScreens(): Promise<void> {
  for (const name of Object.keys(LOADS) as Name[]) await load(name);
}
