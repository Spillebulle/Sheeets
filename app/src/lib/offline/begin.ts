// What a start stands on: the database and the app's own files behind it
// (`guard.ts`), or the most of them that can be had.
//
// A start used to have one try.  Where anything in it failed the app ran
// without its copy, with no word of it: with no network it then said only
// that the server could not be reached (qa, 80 of 240 losses, 2027-01-01).
import { guarded, type Guarded } from "./guard";
import type { Safe } from "./safe";
import { memoryShelf, type Shelf } from "./shelf";

/** `no database`: this run's own memory in its place, with the library and what waits read from the files, and what is
 *  said written there.  `nothing`: what is said lasts as long as the app is open. */
export type Footing = "whole" | "no files" | "no database" | "nothing";

type Deps = { open(): Promise<Shelf>; safe: Safe | null;
  /** The database was lost and is being filled: this start takes longer. */
  mending?: () => void; rest?: number };

const pause = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** `use` makes the copy on what it is given; whatever fails in it is a reason to try the next. */
export async function begin<T>({ open, safe, mending, rest = 100 }: Deps, use: (shelf: Shelf, kept: Guarded | null) => Promise<T>): Promise<{ footing: Footing; made: T }> {
  const both = async () => {
    const shelf = await open();
    if (!safe) return use(shelf, null);
    const kept = await guarded(shelf, safe, mending);
    return use(kept.shelf, kept);
  };
  const ways: [Footing, () => Promise<T>][] = [
    ["whole", both],
    ["whole", async () => { await pause(rest); return both(); }],
    // The files are what fails, and the library is in the database.
    ["no files", async () => {
      const shelf = await open();
      if (safe && !(await shelf.keys("listed")).length) throw new Error("The database is empty.");
      return use(shelf, null);
    }],
    ["no database", async () => {
      if (!safe) throw new Error("There are no files of the app's own.");
      const kept = await guarded(memoryShelf(), safe, mending, undefined, false);
      return use(kept.shelf, kept);
    }],
    ["no files", async () => use(await open(), null)],
  ];
  for (const [footing, way] of ways) {
    try { return { footing, made: await way() }; }
    catch (e) { console.warn(`The copy on this device could not be begun (${footing}):`, e); }
  }
  return { footing: "nothing", made: await use(memoryShelf(), null) };
}

/** Said in Settings, and where there is no library to show. */
export const AMISS: Record<Footing, string> = {
  whole: "",
  "no files": "The app's second copy on this device could not be read, so only the first is in use.",
  "no database": "The app's storage on this device could not be opened. The library is read from its second copy, and what you change is kept there.",
  nothing: "The copy of the library on this device could not be opened. What you change with no network is lost when the app closes.",
};
