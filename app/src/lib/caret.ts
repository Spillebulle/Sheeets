// No text caret is left standing in a page.
//
// A click beside or on text that is not being edited leaves the browser a caret there, unseen, and a
// stretch of text selected becomes one when what it was in is taken away.  Chromium works out where it
// stands again after every change to the page, through the whole of the music in it: 45-60 ms after each
// press in Edit on the owner's tablet, in the press itself and in the frame after, where without one a
// press is 8 ms (2026-12-22, NOTES.md "The caret nobody saw").  So it is let go: a caret means something
// only in a field.  A stretch of selected text is left alone, and nothing is touched while a pointer is
// down, since selecting by dragging begins as a caret.

const inField = (el: Element | null) => !!el?.closest("input, textarea, select, [contenteditable]");

/** Let go of a caret that is in no field; whether there was one. */
export function dropCaret(doc: Document = document): boolean {
  const chosen = doc.getSelection();
  if (!chosen || chosen.rangeCount === 0 || !chosen.isCollapsed || inField(doc.activeElement)) return false;
  const at = chosen.anchorNode;
  if (inField(at instanceof Element ? at : at?.parentElement ?? null)) return false;
  chosen.removeAllRanges();
  return true;
}

export function noStrayCaret(doc: Document = document): () => void {
  let down = 0;
  const press = () => { down += 1; };
  // (after the browser's own work on the release, which may put one there)
  const lift = () => { down = 0; setTimeout(() => { if (!down) dropCaret(doc); }, 0); };
  const moved = () => { if (!down) dropCaret(doc); };
  doc.addEventListener("pointerdown", press, true);
  doc.addEventListener("pointerup", lift, true);
  doc.addEventListener("pointercancel", lift, true);
  doc.addEventListener("selectionchange", moved);
  return () => {
    doc.removeEventListener("pointerdown", press, true);
    doc.removeEventListener("pointerup", lift, true);
    doc.removeEventListener("pointercancel", lift, true);
    doc.removeEventListener("selectionchange", moved);
  };
}
