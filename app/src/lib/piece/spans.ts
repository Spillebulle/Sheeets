// Which bars a page kept holds: said beside it in the store, so that it is
// known without the page being read.

/** The bars page `page` holds, from the starts it was drawn with. */
export function spanText(starts: number[] | undefined, total: number | undefined, page: number): string {
  const first = starts?.[page - 1];
  return first === undefined ? "" : `${first}-${starts![page] ?? total ?? ""}`;
}
/** The same from a page's text, not read whole: 0.4 MB, all but a little of it the drawing.  (Inside the drawing a quote is `\"`.) */
export function spanIn(text: string): string {
  const list = (name: string): number[] | null => {
    const at = text.indexOf(`"${name}":`);
    if (at < 0) return null;
    const from = text.indexOf("[", at), to = text.indexOf("]", from);
    try { return JSON.parse(text.slice(from, to + 1)); } catch { return null; }
  };
  const page = Number(/"page":\s*(\d+)/.exec(text)?.[1]), starts = list("starts"), origins = list("origins");
  return page && starts && origins ? spanText(starts, origins.length, page) : "";
}
