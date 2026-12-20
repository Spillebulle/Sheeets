// Addresses for the one screen a piece has, with its mode in them.  Pure.

export type Mode = "play" | "edit" | "check";
export type PieceRoute =
  // doubt "" | "12" | "b12.0" (Edit: opened at that doubt's bar; Check: on it);
  // version "" or an older one (Play only).  history: opened with its History
  // shown (`piece/<id>/play/history`, the library's way to an older version).
  | { kind: "piece"; pieceId: string; mode: Mode; doubt: string; version: string; history?: boolean }
  // version: an older version of the entry's piece, played over the set list's own screen (Play only).
  | { kind: "setlist"; setlistId: string; entry: number; mode: Mode; version?: string };

const isMode = (s: string | undefined): s is Mode => s === "play" || s === "edit" || s === "check";

export function pieceRoute(parts: string[]): PieceRoute | null {
  const [first, id, a, b, c] = parts;
  if (first === "piece" && id) {
    if (!isMode(a)) return null;
    if (parts.length === 3) return { kind: "piece", pieceId: id, mode: a, doubt: "", version: "" };
    if (a === "play") {
      if (parts.length === 4 && b === "history") return { kind: "piece", pieceId: id, mode: a, doubt: "", version: "", history: true };
      return parts.length === 5 && b === "v" && c
        ? { kind: "piece", pieceId: id, mode: a, doubt: "", version: c } : null;
    }
    return parts.length === 4 && b ? { kind: "piece", pieceId: id, mode: a, doubt: b, version: "" } : null;
  }
  if (first === "play" && id && parts.length <= 5) {
    const entry = a === undefined ? 0 : /^\d+$/.test(a) ? Number(a) : NaN;
    if (Number.isNaN(entry)) return null;
    if (parts.length === 5) return b === "v" && c ? { kind: "setlist", setlistId: id, entry, mode: "play", version: c } : null;
    if (b !== undefined && !isMode(b)) return null;
    return { kind: "setlist", setlistId: id, entry, mode: (b as Mode | undefined) ?? "play" };
  }
  return null;
}

export function addressOf(r: PieceRoute): string {
  if (r.kind === "setlist") {
    return `play/${r.setlistId}/${r.entry}${r.version ? `/v/${r.version}` : r.mode === "play" ? "" : `/${r.mode}`}`;
  }
  const base = `piece/${r.pieceId}/${r.mode}`;
  if (r.version) return `${base}/v/${r.version}`;
  if (r.history && r.mode === "play") return `${base}/history`;
  return r.doubt ? `${base}/${r.doubt}` : base;
}

/** A set list's address in a mode: Edit and Check name the entry on the
 *  stand; Play stays as the set list was opened (`address`, as it was
 *  typed), or, opened straight into another mode, its entry in Play. */
export function setlistAddress(opened: { address: string; route: Extract<PieceRoute, { kind: "setlist" }> }, entry: number, to: Mode): string {
  if (to !== "play") return addressOf({ ...opened.route, entry, mode: to, version: "" });
  return opened.route.mode === "play" && !opened.route.version ? opened.address : addressOf({ ...opened.route, mode: "play", version: "" });
}

/** Leaving an older version for the current one: null where the address
 *  before it (`before`, the last one left) was this screen's own (`screen`,
 *  "piece/<id>" or "play/<setlist>") and not another older version, so going
 *  back in the browser's history returns there, in the mode and on the entry
 *  it was on; otherwise `fallback`, this screen in Play, to put in its place. */
export function backToCurrent(before: string, screen: string, fallback: string): string | null {
  const here = before === screen || before.startsWith(`${screen}/`);
  return here && !/\/v\//.test(before) ? null : fallback;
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
