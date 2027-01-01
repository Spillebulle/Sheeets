// Which bar became which in the saves made on this device, without asking.
//
// The server lines two versions up by their music and says where the bars of
// one are in the other.  That takes it seconds on a piece with many versions,
// and with no network it does not come at all: until it did, every marking
// was gone from Play after a save (2027-01-01).  But a page drawn here says
// which bars of the version it was counted from its own are (`origins`), and
// a save gives it a version's name.  So a save is a link, from which the
// places in it are worked out from those already known.
//
// A bar is a number, null where there is no such bar any more, and undefined
// where it cannot be told from here: that is left to the server.

export type Maps = Record<string, (number | null | undefined)[]>;
/** The version `is` was saved with these bars of `of`; null: put in since. */
export type Link = { is: string; of: string; bars: (number | null)[] };
/** As kept: runs of [first of `is`, first of `of` or -1, how many]. */
export type KeptLink = { is: string; of: string; runs: [number, number, number][] };
type Where = (bar: number) => number | null | undefined;

export function packed({ is, of, bars }: Link): KeptLink {
  const runs: KeptLink["runs"] = [];
  bars.forEach((b, k) => {
    const last = runs.at(-1), at = b ?? -1;
    if (last && (last[1] < 0 ? at < 0 : at === last[1] + k - last[0])) last[2]++;
    else runs.push([k, at, 1]);
  });
  return { is, of, runs };
}
export function unpacked({ is, of, runs }: KeptLink): Link {
  return { is, of, bars: runs.flatMap(([, at, n]) => Array.from({ length: n }, (_, k) => (at < 0 ? null : at + k))) };
}

/** From a bar of `of` to the saved version's. */
function into(link: Link): Where {
  const at = new Map<number, number>();
  link.bars.forEach((b, k) => { if (b !== null && !at.has(b)) at.set(b, k); });
  return (bar) => at.get(bar) ?? null;
}

/** From a bar of one saved version to another's, both counted from the same.
 *  A bar put in since has no number there: it is the same bar where as many
 *  are put in at that very place in both. */
function across(from: Link, to: Link): Where {
  const on = into(to), run = (bars: Link["bars"], k: number): [number, number] => {
    let a = k, b = k;
    while (a > 0 && bars[a - 1] === null) a--;
    while (b < bars.length && bars[b] === null) b++;
    return [a, b];
  };
  return (bar) => {
    const was = from.bars[bar];
    if (was === undefined) return undefined;
    if (was !== null) return on(was);
    const [a, b] = run(from.bars, bar), before = a ? on(from.bars[a - 1]!) : -1, after = b < from.bars.length ? on(from.bars[b]!) : to.bars.length;
    if (before === null || before === undefined || after === null || after === undefined || after - before - 1 !== b - a) return undefined;
    for (let k = before + 1; k < after; k++) if (to.bars[k] !== null) return undefined;
    return before + 1 + bar - a;
  };
}

/** Where the bars of every version known of are in `link.is`.  `held`: what is
 *  known already; `links`: the other saves. */
export function worked(link: Link, links: Link[], held: (version: string) => Maps | undefined): Maps {
  const out: Maps = {};
  const add = (maps: Maps, where: Where) => {
    for (const [version, bars] of Object.entries(maps)) {
      if (version === link.is) continue;
      const mine = (out[version] ??= []);
      bars.forEach((b, k) => { if (mine[k] === undefined) mine[k] = b === null || b === undefined ? b : where(b); });
    }
  };
  const all = (n: number) => Array.from({ length: n }, (_, k) => k);
  const on = into(link), base = held(link.of);
  add({ [link.of]: all(Math.max(-1, ...link.bars.map((b) => b ?? -1)) + 1) }, on);
  if (base) add(base, on);
  for (const other of [...links].reverse()) {
    if (other.is === link.is || other.of !== link.of) continue;
    const where = across(other, link), had = held(other.is);
    add({ [other.is]: all(other.bars.length) }, where);
    if (had) add(had, where);
  }
  return out;
}
