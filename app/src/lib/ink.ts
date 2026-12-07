// Pen strokes as geometry: thinning the points a pointer sends, the path a
// stroke is drawn as, and how far a point is from one.  Pure functions; a
// stroke is a flat list [x, y, pressure, x, y, pressure, ...].

export type Pt = [number, number, number];

/** A stored stroke's outline, worked out once per stroke: a page's markings
 *  are mounted again each time it comes into a turn's reach, and recomputing
 *  every outline was about 4 ms of a turn on the tablet's stress part
 *  (`through`, 2026-12-08).  Keyed by the stroke's own points array, which an
 *  edit replaces, so a changed stroke is worked out again. */
const outlines = new WeakMap<number[], { width: number; drawn: { d: string; fill: boolean } }>();
export function storedStroke(points: number[], width: number): { d: string; fill: boolean } {
  const had = outlines.get(points);
  if (had && had.width === width) return had.drawn;
  const drawn = strokePath(unflat(points), width);
  outlines.set(points, { width, drawn });
  return drawn;
}

export function unflat(flat: number[]): Pt[] {
  const out: Pt[] = [];
  for (let i = 0; i + 2 < flat.length; i += 3) out.push([flat[i], flat[i + 1], flat[i + 2]]);
  return out;
}

export function flat(points: Pt[], digits = 4): number[] {
  const k = 10 ** digits;
  return points.flatMap(([x, y, p]) => [Math.round(x * k) / k, Math.round(y * k) / k, Math.round(p * 100) / 100]);
}

function segmentDistance(px: number, py: number, ax: number, ay: number, bx: number, by: number): number {
  const dx = bx - ax, dy = by - ay;
  const len = dx * dx + dy * dy;
  const t = len ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len)) : 0;
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

/** Fewer points for the same line (Ramer, Douglas, Peucker): a pen sends a
 *  point every few milliseconds and most of them lie on a straight run. */
export function simplify(points: Pt[], tolerance: number): Pt[] {
  if (points.length < 3) return points.slice();
  const keep = new Uint8Array(points.length);
  keep[0] = keep[points.length - 1] = 1;
  const stack: [number, number][] = [[0, points.length - 1]];
  while (stack.length) {
    const [a, b] = stack.pop()!;
    let worst = 0, at = -1;
    for (let i = a + 1; i < b; i++) {
      const d = segmentDistance(points[i][0], points[i][1], points[a][0], points[a][1], points[b][0], points[b][1]);
      if (d > worst) { worst = d; at = i; }
    }
    if (at >= 0 && worst > tolerance) { keep[at] = 1; stack.push([a, at], [at, b]); }
  }
  return points.filter((_, i) => keep[i]);
}

const n = (v: number) => (Math.round(v * 1000) / 1000).toString();

/** A curve through the points: each point is a control point and the curve
 *  passes through the middles between them, which rounds every corner a
 *  shaking hand makes without moving the ends. */
function through(points: [number, number][], move = true): string {
  if (!points.length) return "";
  let d = move ? `M${n(points[0][0])} ${n(points[0][1])}` : `L${n(points[0][0])} ${n(points[0][1])}`;
  if (points.length === 1) return d;
  for (let i = 1; i < points.length - 1; i++) {
    const mx = (points[i][0] + points[i + 1][0]) / 2, my = (points[i][1] + points[i + 1][1]) / 2;
    d += `Q${n(points[i][0])} ${n(points[i][1])} ${n(mx)} ${n(my)}`;
  }
  const last = points[points.length - 1];
  return d + `L${n(last[0])} ${n(last[1])}`;
}

/** Whether the pen told us how hard it was pressed: a mouse and most fingers
 *  send one value for the whole stroke. */
export function hasPressure(points: Pt[]): boolean {
  let low = 1, high = 0;
  for (const [, , p] of points) { if (p < low) low = p; if (p > high) high = p; }
  return high - low > 0.08;
}

/** Half the drawn width at a pressure: a light touch is half the
 *  chosen width and a firm one a little over it. */
export function halfWidth(width: number, pressure: number): number {
  return (width / 2) * (0.5 + 0.95 * Math.max(0, Math.min(1, pressure)));
}

/**
 * How a stroke is drawn.  With pressure it is an outline to fill, wider
 * where the pen pressed; without, a line of one width to stroke.  A single
 * point is a dot.
 */
export function strokePath(points: Pt[], width: number): { d: string; fill: boolean } {
  if (!points.length) return { d: "", fill: false };
  if (points.length === 1) {
    const [x, y, p] = points[0];
    const r = Math.max(halfWidth(width, p || 0.5), width / 2);
    return { d: `M${n(x - r)} ${n(y)}a${n(r)} ${n(r)} 0 1 0 ${n(2 * r)} 0a${n(r)} ${n(r)} 0 1 0 ${n(-2 * r)} 0Z`, fill: true };
  }
  if (!hasPressure(points)) return { d: through(points.map(([x, y]) => [x, y])), fill: false };
  const left: [number, number][] = [], right: [number, number][] = [];
  for (let i = 0; i < points.length; i++) {
    const a = points[Math.max(0, i - 1)], b = points[Math.min(points.length - 1, i + 1)];
    let tx = b[0] - a[0], ty = b[1] - a[1];
    const len = Math.hypot(tx, ty) || 1;
    tx /= len; ty /= len;
    const h = halfWidth(width, points[i][2]);
    left.push([points[i][0] - ty * h, points[i][1] + tx * h]);
    right.push([points[i][0] + ty * h, points[i][1] - tx * h]);
  }
  right.reverse();
  return { d: through(left) + through(right, false) + "Z", fill: true };
}

/** The distance from a point to a stroke's centre line. */
export function distance(points: Pt[], x: number, y: number): number {
  if (!points.length) return Infinity;
  if (points.length === 1) return Math.hypot(x - points[0][0], y - points[0][1]);
  let best = Infinity;
  for (let i = 1; i < points.length; i++) {
    const d = segmentDistance(x, y, points[i - 1][0], points[i - 1][1], points[i][0], points[i][1]);
    if (d < best) best = d;
  }
  return best;
}

export { segmentDistance };
