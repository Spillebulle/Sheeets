// Addresses for the one screen a piece has, with its mode in them.  Pure.

export type Mode = "play" | "edit" | "check";
export type PieceRoute =
  // doubt "" | "12" | "b12.0" (Edit: opened at that doubt's bar; Check: on it);
  // version "" or an older one (Play only).
  | { kind: "piece"; pieceId: string; mode: Mode; doubt: string; version: string }
  | { kind: "setlist"; setlistId: string; entry: number; mode: Mode };

const isMode = (s: string | undefined): s is Mode => s === "play" || s === "edit" || s === "check";

export function pieceRoute(parts: string[]): PieceRoute | null {
  const [first, id, a, b, c] = parts;
  if (first === "piece" && id) {
    if (!isMode(a)) return null;
    if (parts.length === 3) return { kind: "piece", pieceId: id, mode: a, doubt: "", version: "" };
    if (a === "play") {
      return parts.length === 5 && b === "v" && c
        ? { kind: "piece", pieceId: id, mode: a, doubt: "", version: c } : null;
    }
    return parts.length === 4 && b ? { kind: "piece", pieceId: id, mode: a, doubt: b, version: "" } : null;
  }
  if (first === "play" && id && parts.length <= 4) {
    const entry = a === undefined ? 0 : /^\d+$/.test(a) ? Number(a) : NaN;
    if (Number.isNaN(entry)) return null;
    if (b !== undefined && !isMode(b)) return null;
    return { kind: "setlist", setlistId: id, entry, mode: (b as Mode | undefined) ?? "play" };
  }
  return null;
}

export function addressOf(r: PieceRoute): string {
  if (r.kind === "setlist") {
    return `play/${r.setlistId}/${r.entry}${r.mode === "play" ? "" : `/${r.mode}`}`;
  }
  const base = `piece/${r.pieceId}/${r.mode}`;
  if (r.version) return `${base}/v/${r.version}`;
  return r.doubt ? `${base}/${r.doubt}` : base;
}

/** A set list's address in a mode: Edit and Check name the entry on the
 *  stand; Play stays as the set list was opened (`address`, as it was
 *  typed), or, opened straight into another mode, its entry in Play. */
export function setlistAddress(opened: { address: string; route: Extract<PieceRoute, { kind: "setlist" }> }, entry: number, to: Mode): string {
  if (to !== "play") return addressOf({ ...opened.route, entry, mode: to });
  return opened.route.mode === "play" ? opened.address : addressOf({ ...opened.route, mode: "play" });
}

/** Leaving an older version for the current one: null where the address
 *  before it (`before`, the last one left) was this piece's screen or a set
 *  list's, so going back in the browser's history returns there, in the mode
 *  it was in; otherwise the piece in Play, to put in place of the address. */
export function backToCurrent(before: string, pieceId: string): string | null {
  const here = before.startsWith(`piece/${pieceId}/`) || before.startsWith("play/");
  return here && !/\/v\//.test(before) ? null : `piece/${pieceId}/play`;
}

/** Where an old address now lives, or null for one that is not old. */
export function redirectOf(parts: string[]): string | null {
  const [first, id, doubt] = parts;
  if (first === "proof" && !id) return "review";
  if (!id) return null;
  if (first === "view" || first === "piece" && parts.length === 2) return `piece/${id}/play`;
  if (first === "edit") return doubt ? `piece/${id}/edit/${doubt}` : `piece/${id}/edit`;
  if (first === "review" || first === "proof") return `piece/${id}/check`;
  return null;
}
