// Where a stem ends and how a beam lies, as the engraver has it (Verovio
// 6.4.1: `Note::CalcStemLenInThirdUnits`, `CalcStemFunctor`, `BeamSegment`,
// `BeamDrawingInterface::IsHorizontal`, `View::DrawBeamSegment`), so that a
// bar drawn ahead (`instant.ts`) does not change when its own drawing comes.
// Pure: places in, places out.
//
// Units are the drawing's: 180 to a staff space.  `loc` is a place on the
// staff in half spaces over its bottom line.  Heights here go up, with the
// staff's bottom line at 0; the caller turns them round.

export const HALF = 90;
const BEAM = 90, LEVEL = 135, STEM = 18, HEAD = 226;

/** One note or chord under a beam (or a rest between them): its stem's place
 *  across, the heights of its notes, lowest first, and how many beams it has.  `group`:
 *  the tuplet it is in, if any. */
export type Beamed = { x: number; locs: number[]; level: number; rest: boolean; group?: unknown };
export type Beam = { up: boolean; /** Where the stem of each ends. */ ends: number[]; /** Each beam's four corners. */ bars: [number, number][][] };

/** A stem's length in thirds of a half space: shorter where the note stands outside the staff on the stem's side. */
function thirds(loc: number, up: boolean, lines: number, flagged: boolean): number {
  const out = up ? (lines - 1) * 2 - loc : loc;
  let less = out >= 5 ? 0 : out < 0 ? 6 : 5 - out;
  if (flagged) less = Math.min(up ? 4 : 3, less);
  return 21 - less;
}

/** Which way a chord's stem goes with nothing to say it. */
export function stemUp(locs: number[], lines: number): boolean {
  const centre = lines - 1;
  if (locs.length === 1) return locs[0] < centre;
  const high = locs.filter((l) => l > centre).reverse(), low = locs.filter((l) => l <= centre);
  for (let k = 0; k < Math.min(high.length, low.length); k++) {
    if (high[k] + low[k] !== 2 * centre) return high[k] + low[k] < 2 * centre;
  }
  return low.length > high.length && low[high.length] !== centre;
}

/** Where the stem of a note under no beam ends (`level`: its flags). */
export function stemEnd(locs: number[], up: boolean, level: number, lines: number): number {
  const near = up ? locs[locs.length - 1] : locs[0], way = up ? 1 : -1, centre = (lines - 1) * HALF;
  let end = near * HALF + way * thirds(near, up, lines, level > 0) * 30;
  if ((end - centre) * way < 0) end = centre;
  if (!level) return end;
  // Flags keep clear of the head (32nds and shorter, down) and of the first ledger line.
  if (!up && level > 2) end = Math.min(end, near * HALF - 675);
  if (up ? near <= -2 : near >= lines * 2) {
    const over = (end - way * (level === 1 ? 500 : 561) - centre + 540 * way) * way;
    if (over < 0) end += way * (90 - Math.trunc(over / 90) * 90) - (!up && over % 90 > -30 ? -45 : 0);
  }
  return end;
}

const sorted = (list: number[]): boolean => list.every((v, k) => !k || list[k - 1] <= v);

function horizontal(near: number[], levels: number[], up: boolean): boolean {
  const n = near.length;
  if (n < 2 || near[0] === near[n - 1]) return true;
  if (n >= 4) {
    const items = near.map((l, k) => `${l} ${levels[k]}`);
    if (items.some((i) => i !== items[0])) {
      for (let by = 2; by <= n / 2; by++) if (n % by === 0 && items.every((i, k) => i === items[k % by])) return true;
    }
  }
  if (Math.max(...levels) >= 3 && Math.max(...near) - Math.min(...near) <= 1) return true;
  const first = near[0], last = near[n - 1], firstStep = first !== near[1], lastStep = last !== near[n - 2];
  if (n > 2 && (firstStep || lastStep)) {
    if (near.slice(1, -1).some((l) => (up ? l >= first && l >= last : l <= first && l <= last))) return true;
    if (near.filter((l, k) => !k || l !== near[k - 1]).length === 2) {
      const rising = sorted(near), falling = sorted([...near].reverse());
      if (up ? (firstStep && rising) || (lastStep && falling) : (lastStep && rising) || (firstStep && falling)) return true;
    }
  }
  return false;
}

/** The length, in quarters of a space, of every stem before the beam is laid. */
function uniform(notes: Beamed[], near: number[], up: boolean, flat: boolean, lines: number): number {
  let shortest = 0, shortestLoc = 0, nearest = 0, nearestLoc = 0;
  notes.forEach((n, k) => {
    const loc = near[k];
    if (!k) { nearestLoc = shortestLoc = loc; nearest = shortest = n.level; return; }
    if (up ? loc > nearestLoc : loc < nearestLoc) { nearestLoc = loc; nearest = n.level; }
    if (n.level > shortest || (n.level === shortest && (up ? loc > shortestLoc : loc < shortestLoc))) { shortest = n.level; shortestLoc = loc; }
  });
  const by = shortest - nearest, apart = Math.abs(nearestLoc - shortestLoc);
  let wanted = 0;
  if (by > apart + 1 || (by === apart + 1 && (up ? nearestLoc > 4 : nearestLoc < 4))) { nearestLoc = shortestLoc; nearest = shortest; }
  else if (by === apart) wanted = Math.floor((nearest + shortest) / 2);
  let out = 14;
  notes.forEach((n, k) => {
    if (n.level < nearest || near[k] !== nearestLoc) return;
    const short = Math.floor((thirds(near[k], up, lines, false) * 2) / 3), space = near[k] % 2 !== 0;
    if ((wanted || n.level) === 1) out = short !== 14 ? short : space || !flat ? 14 : 13;
    else {
      const odd = (space && short === 14) || !flat;
      out = n.level === 2 ? (odd ? 14 : 13) : n.level === 3 ? (odd ? 18 : 16) : n.level === 4 ? (odd ? 22 : 20) : 14;
    }
  });
  return out;
}

/** The beam over these, first and last a note.  `way`: up or down where it is
 *  set (several voices, or as it was drawn); else the notes say.  `edge` is a
 *  staff's lines. */
export function beamOver(all: Beamed[], lines: number, way: boolean | null): Beam {
  const notes = all.filter((n) => !n.rest), centre = (lines - 1) * HALF * 2 - 360;
  let up = way ?? false;
  if (way === null) {
    let above = 0, below = 0, high = 0, low = 0;
    for (const n of notes) {
      const top = n.locs[n.locs.length - 1], bottom = n.locs[0];
      if (bottom <= -2) below += Math.floor(-bottom / 2);
      if (top >= lines * 2) above += Math.floor((top - (lines - 1) * 2) / 2);
      high = Math.max(high, top * HALF - centre);
      low = Math.max(low, centre - bottom * HALF);
    }
    up = above !== below ? below > above : low > high;
  }
  const s = up ? 1 : -1, near = notes.map((n) => (up ? n.locs[n.locs.length - 1] : n.locs[0])), levels = notes.map((n) => n.level);
  const flat = horizontal(near, levels, up), most = Math.max(...levels);
  const length = uniform(notes, near, up, flat, lines);
  // Heights times `s`, so that the beam is always over the notes.
  const middle = centre * s, y = near.map((l) => Math.max(l * HALF * s + length * 45, middle));
  const centred = near.map((l) => !(l * HALF * s + length * 45 <= middle) && length % 2 === 1);
  const last = notes.length - 1, xs = notes.map((n) => n.x), staffTop = (lines - 1) * 180;
  let slope = 0;
  const lean = () => { slope = (y[last] - y[0]) / (xs[last] - xs[0]); };
  const set = () => { const from = y[0]; xs.forEach((x, k) => { y[k] = from + slope * (x - xs[0]); }); };
  const adjust = () => {
    const at = y[0] * s, height = Math.abs(y[last] - y[0]);
    if (at <= staffTop && at >= 0) {
      const inside = (staffTop - at) % 180;
      if (up ? (inside === 90 && slope > 0 && height !== 90) || (inside === 45 && slope < 0)
        : (inside === 90 && slope > 0 && height !== 90) || (inside === 135 && slope < 0)) y[0] -= 45;
    }
    set();
  };
  if (flat) {
    y[0] = Math.max(...y);
    slope = 0;
    adjust();
  } else {
    lean();
    if (!slope) slope = ((near[last] - near[0]) * HALF * s) / (xs[last] - xs[0]);
    const far = Math.abs(near[last] - near[0]) * HALF, wide = xs[last] - xs[0];
    let step = 360, short = false;
    if (notes.length === 2) { step = 180; if (wide <= 540) { step = 45; short = true; } }
    else if (notes.length === 3) { if (wide <= 1080 || far <= 360) step = 180; }
    else if (far < 270) { step = 45; short = true; }
    else if (far <= 360) step = 180;
    else if (all.length > 2 && notes.length === 4 && y[1] === y[2] && (y[0] === y[1] || y[last] === y[2])) step = 180;
    if (short && most >= 3) { step = 180; short = false; }
    const now = Math.abs(y[0] - y[last]);
    let go = false;
    if (!(now && now < step)) {
      const [high, low] = slope > 0 ? [last, 0] : [0, last];
      if (!now) y[high] += step;
      if (short && !centred[high]) y[high] += step;
      y[low] = y[high] - step;
      lean();
      go = notes.length > 2;
    }
    adjust();
    if (go) {
      for (;;) {
        const [high, low] = slope > 0 ? [last, 0] : [0, last];
        const least = y[high] - near[high] * HALF * s - 90;
        const tight = notes.some((n, k) => {
          const len = Math.abs(y[k] - near[k] * HALF * s);
          return len < least || (n.level > 1 && Math.trunc(len - 81) < least);
        });
        if (!tight) break;
        const again = step >= 360;
        if (again) { step = 180; y[low] += 180; } else y[low] = y[high];
        lean();
        adjust();
        if (!again) break;
      }
    }
  }
  // At least a space between the beams and ledger lines.
  const total = BEAM + (most - 1) * LEVEL, edge = up ? 0 : -staffTop, margin = flat ? 90 : 0;
  for (const h of y) {
    if (h - total < edge + margin) {
      const by = (Math.trunc((h - total - edge) / 180) - 1) * 180;
      y.forEach((_, k) => { y[k] -= by; });
      break;
    }
  }

  const bars: [number, number][][] = [], from = [...xs];
  from[0] -= STEM / 2;
  from[last] += STEM / 2;
  const bar = (x1: number, y1: number, x2: number, y2: number) => bars.push([[x1, s * y1], [x2, s * y2], [x2, s * (y2 - BEAM)], [x1, s * (y1 - BEAM)]]);
  bar(from[0], y[0], from[last], y[last]);
  const parts: ("" | "on" | "left" | "right")[][] = [];
  const places = notes.map((n) => all.indexOf(n));
  // The further beams end where the file's do (`edits._write_beams`): before a rest or
  // another tuplet, where the note before that is joined to the one before it.
  const next = (k: number) => k < last && notes[k].level > 1 && notes[k + 1].level > 1 && places[k + 1] === places[k] + 1 && (notes[k].group ?? null) === (notes[k + 1].group ?? null);
  const cut = notes.map((n, k) => k > 0 && k < last && next(k - 1) && !next(k));
  for (let level = 2; level <= most; level++) {
    const down = (level - 1) * LEVEL, part: ("" | "on" | "left" | "right")[] = notes.map(() => "");
    parts.push(part);
    notes.forEach((n, k) => {
      if (n.level < level) return;
      const alone = notes[k - 1] === undefined || notes[k - 1].level < level || cut[k - 1];
      if (k === last) { if (alone) part[k] = "left"; return; }
      if (notes[k + 1].level >= level && !cut[k]) { part[k] = "on"; return; }
      if (!k) part[k] = places[k] && all[places[k] - 1].rest ? "left" : "right";
      else if (alone) {
        const under = parts[level - 3];
        part[k] = level === 2 || under[k - 1] === "on" || under[k] === "left" ? "left" : "right";
      }
    });
    part.forEach((p, k) => {
      const at = (x: number) => y[0] + slope * (x - from[0]) - down;
      if (p === "on") bar(from[k], y[k] - down, from[k + 1], y[k + 1] - down);
      else if (p === "right") bar(from[k], y[k] - down, from[k] + HEAD, at(from[k] + HEAD));
      else if (p === "left") bar(from[k] - HEAD, at(from[k] - HEAD), from[k], y[k] - down);
    });
  }
  let at = 0;
  return { up, ends: all.map((n) => (n.rest ? 0 : s * (y[at++] - STEM))), bars };
}

/** Where the dots of a note or chord stand (`CalcOptimalDotLocations`): beside
 *  each note, upwards from a line, and clear of what a second voice has on the
 *  same beat.  `up`: its stem goes up, or it is alone; `upper`: it is the upper voice. */
export function dotLocs(locs: number[], up: boolean, other: { locs: number[]; up: boolean } | null, upper: boolean): number[] {
  const place = (from: number[], rising: boolean): number[] => {
    const out: number[] = [];
    for (const loc of rising ? from : [...from].reverse()) {
      for (const by of [0, 1, -1, -2, 2]) {
        const to = loc + (rising ? by : -by);
        if (to % 2 && !out.includes(to)) { out.push(to); break; }
      }
    }
    return out;
  };
  const first = place(locs, up);
  if (!other) return first;
  const second = place(locs, !up), theirs = [place(other.locs, other.up), place(other.locs, !other.up)];
  const meet = (a: number[], b: number[]) => a.filter((l) => b.includes(l)).length;
  const [a, b, c, d] = [meet(first, theirs[0]), meet(first, theirs[1]), meet(second, theirs[0]), meet(second, theirs[1])], least = Math.min(a, b, c, d);
  if (a === least) return first;
  return b === least ? (c === least && !upper ? second : first) : second;
}
