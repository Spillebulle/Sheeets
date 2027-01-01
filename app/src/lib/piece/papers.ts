// Which pages are whose, in a piece of several printed parts that are laid out
// one after another like the original (`sheeets/papers.py`).  Every one of them
// counts its bars from its own first, so a bar is found by its part and its
// place in it, never by its place alone; `starts` begins again with each.  A
// piece like any other says none of this, and every answer here is then the one
// there was before.

import { storedBars, type Preview } from "../editor";

/** One printed part: its ids, its first staff counted over the whole piece, its
 *  bars, and each bar's number, its place in the stored version and its page of
 *  the original. */
export type Sheet = { parts: string[]; name?: string; title?: string; staff: number; first: number; bars: number;
  numbers: (string | null)[]; origins: (number | null)[]; scan_pages?: (number | null)[] };
/** What a drawing says of its pages.  `origins` are those of the page it came with. */
export type Laid = { starts?: number[]; origins?: (number | null)[]; whose?: number[]; sheets?: Sheet[] };

/** The printed part a page is of (0 in any other piece). */
export const paperOf = (l: Pick<Laid, "whose"> | null | undefined, page: number): number => l?.whose?.[page - 1] ?? 0;

/** The bars page `page` (from 1) holds: the first, and the first after it. */
export function barsOn(l: Laid, page: number): [number, number] | null {
  const starts = l.starts ?? [], first = starts[page - 1];
  if (first === undefined) return null;
  const k = paperOf(l, page), sheet = l.sheets?.[k];
  const more = page < starts.length && paperOf(l, page + 1) === k;
  const end = more ? starts[page] : sheet ? sheet.first + sheet.bars : l.origins?.length;
  return end === undefined ? null : [first, end];
}

/** The page (from 1) bar `bar` of a printed part is on. */
export function pageWith(l: Laid, bar: number, paper = 0): number {
  const starts = l.starts ?? [];
  let at = l.whose ? Math.max(l.whose.indexOf(paper), 0) : 0;
  for (let k = at; k < starts.length && paperOf(l, k + 1) === paperOf(l, at + 1) && starts[k] <= bar; k++) at = k;
  return at + 1;
}

/** The printed part that holds a part of the file, by its id or its place among them. */
export function paperWith(l: { sheets?: Sheet[]; parts?: string[] } | null | undefined, part: string | number | null | undefined): number {
  const id = typeof part === "number" ? l?.parts?.[part] : part;
  if (!l?.sheets || id === null || id === undefined) return 0;
  return Math.max(0, l.sheets.findIndex((s) => s.parts.includes(id)));
}

/** Where a version's sound is asked for; of several printed parts that one's alone. */
export const soundPath = (version: string, paper = 0): string => `/api/versions/${version}/sound${paper ? `?paper=${paper}` : ""}`;

/** What a part of the file is called where a doubt or a bar names it: in a piece
 *  of several printed parts as the original names them, else by its place. */
export function partSaid(l: { sheets?: Sheet[] } | null | undefined, part: string): string {
  const s = l?.sheets?.find((one) => one.parts.includes(part));
  if (!s?.name) return `part ${part.replace(/^P(?=\d)/, "")}`;
  const alike = l!.sheets!.some((one) => one !== s && one.name === s.name);
  return [s.name, alike ? s.title || `part ${l!.sheets!.indexOf(s) + 1}` : "", s.parts.length > 1 ? `staff ${s.parts.indexOf(part) + 1}` : ""].filter(Boolean).join(", ");
}

/** Where the bars of a printed part are in the stored version. */
export const originsOf = (l: Laid, paper: number): (number | null)[] => l.sheets?.[paper]?.origins ?? l.origins ?? [];

/** The same in a version, asked of a page drawn (`storedBars`): of the printed part it is of, or of another that it tells of. */
export function storedIn(p: Preview, version: string | null | undefined, paper = paperOf(p, p.page)): (number | null)[] {
  const s = p.sheets?.[paper];
  return storedBars(s ? { origins: s.origins, of: p.of, is: p.is } : p, version);
}

/** What a page says of its own part, of a drawing told anew (`Drawing.edited`). */
export function ownOf(l: Laid, page: number): { origins: (number | null)[]; numbers: (string | null)[]; measures: number; scan_pages?: (number | null)[] } | null {
  const s = l.sheets?.[paperOf(l, page)];
  return s ? { origins: s.origins, numbers: s.numbers, measures: s.first + s.bars, ...(s.scan_pages ? { scan_pages: s.scan_pages } : {}) } : null;
}
