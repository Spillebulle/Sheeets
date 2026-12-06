// A version's row fetched in the background, again and again until it comes
// or is no longer wanted: after a choice that moves bars, Check holds its
// list until the row is here, so a fetch that failed once must not be the
// end of it (Task 14 review I1: a blip after the take left the list frozen).

/** Waits before each try after the first, in ms; the last is repeated. */
export const ROW_RETRY_MS = [1000, 2000, 4000, 8000, 16000, 30000];

/** `get` until it answers, while `wanted()`; null once no longer wanted. */
export async function rowUntil<T>(get: () => Promise<T>, wanted: () => boolean,
  waits: number[] = ROW_RETRY_MS, sleep = (ms: number) => new Promise<void>((done) => setTimeout(done, ms))): Promise<T | null> {
  for (let attempt = 0; ; attempt++) {
    if (!wanted()) return null;
    try { return await get(); } catch { /* tried again */ }
    await sleep(waits[Math.min(attempt, waits.length - 1)]);
  }
}
