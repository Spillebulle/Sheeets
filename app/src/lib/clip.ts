// What was copied, kept on this device: so it can be pasted in another piece,
// or tomorrow.  A long passage that the device has no room for is kept for as
// long as the app is open.
export type Passage = { length: string; whole: boolean; loose?: boolean; bars: { length: string }[]; staves: unknown[] };
export type Clip = { passage: Passage; from: string; said: string };

const KEY = "sheeets.clip";
let held: Clip | null = null;

export function keepClip(clip: Clip, storage: Pick<Storage, "setItem" | "removeItem"> = localStorage): void {
  held = clip;
  try { storage.setItem(KEY, JSON.stringify(clip)); } catch { try { storage.removeItem(KEY); } catch { /* none */ } }
}
export function clipNow(storage: Pick<Storage, "getItem"> = localStorage): Clip | null {
  // Another window may have copied since.
  try {
    const found = JSON.parse(storage.getItem(KEY) ?? "null") as Clip | null;
    if (found?.passage?.staves && Array.isArray(found.passage.bars)) held = found;
  } catch { /* what is held */ }
  return held;
}
