// A menu on the keyboard's own screen, walked with the 4-D encoder: the
// owner's design (2026-12-20), "click Browse, scroll or do up/down to select
// category, left or right to go up or down a level". Turn, up and down move
// through the level; right or a press goes into an item (on the last level a
// press chooses it), left goes back up, and left at the top closes the menu.
// Pure: a tree goes in, a place in it comes out; the screen that opens it
// says what an item does.

export type Item = { id: string; name: string; children?: Item[] };

/** Where the menu is: an index for each level, the last the item marked. */
export type Place = number[];

/** The items of the level the place is on. */
export function level(tree: Item[], at: Place): Item[] {
  let items = tree;
  for (let k = 0; k < at.length - 1; k++) items = items[at[k]]?.children ?? [];
  return items;
}

/** The item marked. */
export const marked = (tree: Item[], at: Place): Item | null => level(tree, at)[at[at.length - 1]] ?? null;

/** The names of the levels above the marked item ("Strings"), top first. */
export function trail(tree: Item[], at: Place): string[] {
  const out: string[] = [];
  let items = tree;
  for (let k = 0; k < at.length - 1; k++) { const i = items[at[k]]; if (!i) break; out.push(i.name); items = i.children ?? []; }
  return out;
}

/** `by` items along the level, round its ends. */
export function move(tree: Item[], at: Place, by: number): Place {
  const n = level(tree, at).length;
  if (!n) return at;
  const k = at[at.length - 1];
  return [...at.slice(0, -1), (((k + by) % n) + n) % n];
}

/** Into the marked item: a level down where it has one (its
 *  first item), else it is chosen. */
export function enter(tree: Item[], at: Place): { at: Place; chosen: Item | null } {
  const i = marked(tree, at);
  if (!i) return { at, chosen: null };
  if (i.children?.length) return { at: [...at, 0], chosen: null };
  return { at, chosen: i };
}

/** Back up a level; null at the top (the menu closes). */
export const back = (at: Place): Place | null => (at.length > 1 ? at.slice(0, -1) : null);

/** The place of an item by its id, searched to any depth; null if absent. */
export function find(tree: Item[], id: string): Place | null {
  for (let k = 0; k < tree.length; k++) {
    if (tree[k].id === id) return [k];
    const inner = tree[k].children ? find(tree[k].children!, id) : null;
    if (inner) return [k, ...inner];
  }
  return null;
}

/** "3 of 12": where the marked item is in its level. */
export function count(tree: Item[], at: Place): string {
  return `${at[at.length - 1] + 1} of ${level(tree, at).length}`;
}
