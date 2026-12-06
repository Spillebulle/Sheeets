// A piece that is in a set list more than once is one drawing (Task 15 fix
// round 1).  Edit's session and autosave are kept by piece (`editing.svelte.ts`),
// so the entries of a piece must share the drawing that session edits: with
// a drawing an entry, an edit on the second copy redrew the first copy's
// drawing while the stand and the desk showed the second's.  An entry's print
// is in force by set list and piece (`inForce`), never by entry, so two
// entries of a piece always have the same print; the print is still checked.
// Pure.

type Held<D> = { key: string; pieceId: string; versionId: string | null; drawing: D | null };

/** Another entry's drawing this entry can show: the same piece, version and print. */
export function drawingToShare<D>(list: readonly Held<D>[], e: { key: string; pieceId: string }, versionId: string, print: string,
  printOf: (key: string) => string | undefined): D | null {
  for (const o of list) {
    if (o.key !== e.key && o.drawing && o.pieceId === e.pieceId && o.versionId === versionId && printOf(o.key) === print) return o.drawing;
  }
  return null;
}

/** The drawings the entries hold, each counted once however many entries share it. */
export function drawingsOf<D>(list: readonly { drawing: D | null }[]): D[] {
  return [...new Set(list.flatMap((e) => (e.drawing ? [e.drawing] : [])))];
}

/** The entries of one piece, by index. */
export function entriesOf(list: readonly { pieceId: string }[], pieceId: string): number[] {
  return list.flatMap((e, i) => (e.pieceId === pieceId ? [i] : []));
}
