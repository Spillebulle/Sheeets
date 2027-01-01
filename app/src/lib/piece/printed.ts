// A piece of several printed parts (`Version.printed`, from the server's
// `whose_pages`): each part stands under the others and is a paper of its own,
// with its own pages of the original, so a bar's page is its part's.  A piece
// like any other has no such list, and every question here is then answered
// null: what was done before is done.
import type { Version } from "../types";

export type Printed = NonNullable<Version["printed"]>;

/** The page of the original a bar of the version is on, by its part (the first printed one where none is named). */
export function pageOfBar(printed: Printed | undefined, part: string | null, bar: number): number | null {
  const own = printed?.find((p) => part === null || p.parts.includes(part));
  return own?.pages.find(([, first, bars]) => first <= bar && bar < first + bars)?.[0] ?? null;
}

/** The parts of the same paper as this one: all a bar with no place of its own may be shown by. */
export function sameOf(printed: Printed | undefined, part: string): string[] | null {
  return printed?.length ? printed.find((p) => p.parts.includes(part))?.parts ?? [part] : null;
}

/** The bars read from these pages of the original, from the first up to (not with) the second. */
export function barsRead(printed: Printed, pages: readonly number[]): [number, number] | null {
  const on = printed.flatMap((p) => p.pages).filter(([page, , bars]) => bars > 0 && pages.includes(page));
  return on.length ? [Math.min(...on.map(([, first]) => first)), Math.max(...on.map(([, first, bars]) => first + bars))] : null;
}
