// How high a rest stands, as the engraver has it (Verovio 6.4.1:
// `CalcAlignmentPitchPosFunctor`, `Rest::GetOptimalLayerLocation`,
// `MRest::GetOptimalLayerLocation`): in the middle, among the notes of its
// beam, or clear of a second voice.  Pure.  Heights in half spaces over the
// staff's bottom line, as in `beams.ts`; for a rest of a whole or longer, of
// the line it hangs from.

/** What another voice has while the rest lasts: the height of its note (the one nearest the rest's side of the staff), null for a rest. */
export type Other = { loc: number | null; together: boolean };
export type Around = {
  lines: number; type: string; whole: boolean;
  /** The heights of the notes before and after it under one beam; null where it is under none. */
  beam: [number | null, number | null] | null;
  /** Whether it is the upper of two voices; null where there is one, or more than two. */
  top: boolean | null; others: Other[];
  /** The notes before and after it in its own voice. */
  own: [number | null, number | null];
};

const TYPES = ["breve", "whole", "half", "quarter", "eighth", "16th", "32nd", "64th"];
/** How far from the other voice's note, and from its own: upper voice, lower voice; the note between lines, on one. */
const APART = {
  other: [[[5, 3, 3, 5, 5, 7, 7, 9], [4, 2, 4, 6, 4, 6, 6, 8]], [[-5, -5, -5, -5, -5, -5, -7, -7], [-6, -6, -6, -6, -4, -4, -6, -6]]],
  own: [[[1, -1, 1, 1, 1, 3, 3, 5], [2, 0, 0, 2, 2, 2, 2, 4]], [[-3, -3, -1, -1, -1, -1, -3, -3], [-2, -2, -2, -2, -2, -2, -4, -4]]],
};

export function restLoc(r: Around): number {
  const type = Math.max(0, TYPES.indexOf(r.type)), middle = r.lines - 1;
  if (r.whole) {
    const plain = (middle % 2 ? middle - 1 : middle) + (r.lines > 1 ? 2 : 0);
    if (r.top === null || !r.others.length) return plain;
    let far = (r.top ? Math.max : Math.min)(...r.others.map((o) => o.loc ?? 4)) + (r.top ? 4 : -3);
    if (far % 2) far += r.top ? 1 : -1;
    return r.top ? Math.max(6, far) : Math.min(4, far);
  }
  let loc = middle;
  if (type < 3 && loc % 2) loc--;
  if (type === 1 && r.lines > 1) loc += 2;
  if (type === 0 && r.lines < 2) loc -= 2;
  if (r.beam) {
    let [left, right] = r.beam;
    if (left === null) loc = left = right ?? loc;
    else if (right === null) loc = right = left;
    const between = Math.trunc((left + right!) / 2);
    if (Math.abs(between - loc) > 3) loc = between;
    if (loc - (type === 4 ? 2 : 0) >= 10) loc--;
    else if (loc + (type === 6 ? 2 : 0) <= -4) loc++;
    if (loc % 2) loc += loc > 4 ? -1 : 1;
  }
  if (r.top === null || !r.others.length) return loc;
  const top = r.top, side = top ? 0 : 1, far = top ? Math.max : Math.min;
  let other: number | null = null;
  for (const o of r.others) {
    let at = o.loc;
    if (at === null) continue;
    if (!o.together && (top ? at > 12 : at < -4)) {
      if (other !== null) continue;
      at = top ? 12 : -4;
    }
    other = other === null ? at : far(other, at);
  }
  const alone = other === null, wants = [loc];
  if (other !== null) wants.push(other + APART.other[side][other % 2 ? 0 : 1][type]);
  const [before, after] = r.own;
  if (before !== null || after !== null) {
    let own = before === null ? after! : after === null ? before : Math.trunc((before + after) / 2);
    own = top ? Math.min(own, 10) : Math.max(own, -2);
    wants.push(own + APART.own[side][own % 2 ? 0 : 1][type]);
  }
  let margin = top ? 6 : 2;
  if (type === 3 && alone) margin = top ? 8 : 0;
  else if (type >= 4) margin = top ? 6 + Math.trunc((type - 3) / 2) * 2 : 2 - Math.trunc((type - 4) / 2) * 2;
  wants.push(margin);
  return far(...wants);
}
