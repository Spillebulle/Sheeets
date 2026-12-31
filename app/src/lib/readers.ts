// What the server says of the workers that read on a graphics card
// (`/api/health`, `card`): nothing to show while they have it, or where there
// is none.  A card that went away was once found only by a slow reading, a
// week late (2026-12-31).

export type Trouble = { badge: string; text: string };

export function cardTrouble(card: string | null | undefined): Trouble | null {
  if (card === "missing") return {
    badge: "No graphics card",
    text: "The reader cannot use its graphics card and is restarting to get it back. New pieces are read by the server's own reader until then, which is slower.",
  };
  if (card === "silent") return {
    badge: "Fast reader away",
    text: "The reader with the graphics card has not been heard from for ten minutes. New pieces are read by the server's own reader, which is slower.",
  };
  return null;
}
