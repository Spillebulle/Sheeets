// When the offline copy may ask the server for its next thing: never while
// the owner is waiting for something.  Pure; `link.svelte.ts` gives it the
// app's signals.
//
// On the owner's tablet the copy's two lanes, starting 4 s after every start,
// held the one-process server for minutes, and a 90-page piece opened then
// took 15-30 s (2026-12-11).  So it goes one request at a time, and only when
// the app is in view, nothing the owner asked for is on its way, and nobody
// has touched the screen for a while: longer on a piece's screen, where the
// device itself is drawing the music.

export type Calm = {
  now(): number;
  /** The app is not in view. */
  hidden(): boolean;
  /** A piece's screen is open (or opening): the device draws there. */
  onPiece(): boolean;
  /** Requests a screen made that have not been answered. */
  asking(): number;
  /** When the owner last touched the screen or a screen's request ended. */
  busyAt(): number;
  /** Asked for in Settings: no quiet is waited for off a piece's screen. */
  eager?(): boolean;
};

/** Quiet off a piece's screen before the copy asks for anything. */
export const QUIET = 5_000;
/** Quiet on a piece's screen. */
export const QUIET_ON_PIECE = 30_000;
/** How often the signals are looked at while it waits. */
export const POLL = 1_000;
/** And while the app is not in view: nothing of it can be missed there, and
 *  a look a second kept a tablet put away awake. */
export const POLL_HIDDEN = 15_000;

/** How long to wait before the next request: 0 is now. */
export function waitFor(c: Calm): number {
  if (c.hidden()) return POLL_HIDDEN;
  if (c.asking() > 0) return POLL;
  const quiet = c.onPiece() ? QUIET_ON_PIECE : c.eager?.() ? 0 : QUIET;
  return Math.max(0, c.busyAt() + quiet - c.now());
}

/** Resolves when the next request may go, or `stop` says to give up. */
export async function calm(c: Calm, stop: () => boolean,
  sleep: (ms: number) => Promise<void> = (ms) => new Promise((r) => setTimeout(r, ms))): Promise<void> {
  for (;;) {
    if (stop()) return;
    const wait = waitFor(c);
    if (wait <= 0) return;
    await sleep(c.hidden() ? wait : Math.min(wait, POLL));
  }
}
